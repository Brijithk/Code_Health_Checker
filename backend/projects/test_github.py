"""Tests for GitHub integration (public repos only) and the AI-chat opt-in.
Git and the AI are mocked: no network, no real repositories, no credentials."""
import importlib.util
import logging
import os
import subprocess
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .chat import llm
from .github import fetch as fetch_mod
from .github.fetch import STORAGE_ERROR, Fetched, FetchError, fetch_repository
from .github.sync import UNEXPECTED_ERROR, SyncInProgress, change_repository, repo_dir, sync_project
from .github.url import GitHubRepo, InvalidRepositoryURL, parse_github_url
from .models import CodeChunk, Project, ProjectMembership, Scan

User = get_user_model()
Role = ProjectMembership.Role
SHA_1 = 'a1' * 20
SHA_2 = 'b2' * 20
REPO_URL = 'https://github.com/example-org/demo-repo'
LOGGER = 'projects.github'


class StorageMixin:
    """Points REPO_STORAGE_DIR at a temp folder for the test."""

    def use_temp_storage(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(REPO_STORAGE_DIR=Path(tmp.name))
        override.enable()
        self.addCleanup(override.disable)
        return Path(tmp.name)


def fake_fetch(files, sha=SHA_1, branch='main'):
    """Stand-in for fetch_repository: 'clones' synthetic files into a NEW unique
    folder under `parent`, like the real one."""

    def _fetch(repo, parent):
        dest = Path(parent) / f'clone-{uuid.uuid4().hex[:8]}'
        dest.mkdir(parents=True)
        for rel, content in files.items():
            path = dest / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        return Fetched(path=dest, commit_sha=sha, branch=branch)

    return _fetch


def git_runner(calls=None, sha=SHA_1, branch='main', clone_error=None, partial=False):
    """Stand-in for subprocess.run that fakes the three git calls fetch makes."""

    def fake_run(cmd, **kw):
        if calls is not None:
            calls.append((cmd, kw))
        if 'clone' in cmd:
            target = Path(cmd[-1])
            if clone_error:
                if partial:
                    target.mkdir(parents=True)
                    (target / 'half.py').write_text('x = 1\n')
                raise clone_error
            target.mkdir(parents=True)
            (target / 'app.py').write_text('def hello():\n    return 1\n')
            return subprocess.CompletedProcess(cmd, 0, '', '')
        if '--abbrev-ref' in cmd:
            return subprocess.CompletedProcess(cmd, 0, branch + '\n', '')
        return subprocess.CompletedProcess(cmd, 0, sha + '\n', '')

    return fake_run


def rename_blocked(*args, **kwargs):
    """What a file watcher holding a fresh folder open does on Windows."""
    raise PermissionError(5, 'Access is denied')


def rmtree_blocked(*args, **kwargs):
    raise PermissionError(5, 'Access is denied')


def log_text(records):
    """Everything a log handler would print, including tracebacks."""
    fmt = logging.Formatter()
    return '\n'.join(fmt.format(r) for r in records)


BILLING = 'def calculate_invoice_total(items):\n    return sum(items)\n'
TESTS = 'def test_total():\n    assert True\n'
PW = 'Zq8' + 'vL2' + 'mN9' + 'xT4'


# ---------------------------------------------------------------- URL validation
class UrlValidationTests(SimpleTestCase):
    def test_valid_urls_are_normalized(self):
        for url in [
            'https://github.com/owner/repo',
            'https://github.com/owner/repo.git',
            'https://github.com/owner/repo/',
            '  https://github.com/Owner-1/my.repo_name  ',
            'https://github.com/example-org/.github',
        ]:
            with self.subTest(url=url):
                repo = parse_github_url(url)
                self.assertTrue(repo.clone_url.startswith('https://github.com/'))
                self.assertFalse(repo.clone_url.endswith(('.git', '/')))
        self.assertEqual(parse_github_url('https://github.com/o/r.git').clone_url, 'https://github.com/o/r')

    def test_everything_else_is_rejected(self):
        bad = [
            '', 'owner/repo', 'http://github.com/o/r', 'https://gitlab.com/o/r',
            'https://github.com.evil.com/o/r', 'https://evil.com/github.com/o/r',
            'https://www.github.com/o/r', 'git@github.com:o/r.git', 'ssh://git@github.com/o/r',
            'file:///etc/passwd', 'ext::sh -c id', '/local/path', 'C:\\repos\\x',
            'https://user:pass@github.com/o/r', 'https://github.com:444/o/r',
            'https://github.com/o/r?x=1', 'https://github.com/o/r#frag',
            'https://github.com/o/r/tree/main', 'https://github.com/o', 'https://github.com//r',
            'https://github.com/-o/r', 'https://github.com/o/..', 'https://github.com/o/.',
            'https://github.com/o/r r', 'https://github.com/o/r\nhttps://evil.com', 'https://github.com/o/.git',
            'HTTPS://GITHUB.COM/o/r', '--upload-pack=x', 'https://github.com/o/--x',
        ]
        for url in bad:
            with self.subTest(url=url):
                with self.assertRaises(InvalidRepositoryURL):
                    parse_github_url(url)

    def test_non_string_is_rejected(self):
        with self.assertRaises(InvalidRepositoryURL):
            parse_github_url(None)


# ---------------------------------------------------------------- storage location
class StorageLocationTests(SimpleTestCase):
    def load_settings(self, env):
        spec = importlib.util.spec_from_file_location(
            'settings_probe', Path(settings.BASE_DIR) / 'backend' / 'settings.py'
        )
        module = importlib.util.module_from_spec(spec)
        clean = {k: v for k, v in os.environ.items() if k != 'CHC_REPO_DIR'}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            spec.loader.exec_module(module)
        return module

    def test_default_storage_is_outside_the_project_tree(self):
        storage = self.load_settings({}).REPO_STORAGE_DIR.resolve()
        self.assertFalse(storage.is_relative_to(Path(settings.BASE_DIR).resolve()))
        self.assertFalse(storage.is_relative_to(Path(settings.BASE_DIR).resolve().parent))

    def test_storage_can_be_overridden_by_env(self):
        module = self.load_settings({'CHC_REPO_DIR': str(Path(tempfile.gettempdir()) / 'custom-repos')})
        self.assertEqual(module.REPO_STORAGE_DIR, Path(tempfile.gettempdir()) / 'custom-repos')


# ---------------------------------------------------------------- fetch (git mocked)
class FetchTests(StorageMixin, TestCase):
    def setUp(self):
        self.parent = self.use_temp_storage() / '7'
        self.calls = []

    def fetch(self, **runner_kw):
        with mock.patch.object(subprocess, 'run', git_runner(self.calls, **runner_kw)):
            return fetch_repository(GitHubRepo('o', 'r'), self.parent)

    def test_command_is_hardened_and_credential_free(self):
        secrets = {'GITHUB_TOKEN': 'synthetic-gh', 'ANTHROPIC_AUTH_TOKEN': 'synthetic-ai', 'CHC_X': 'v'}
        with mock.patch.dict(os.environ, secrets):
            self.fetch()
        cmd, kw = self.calls[0]
        self.assertEqual(cmd[0], 'git')
        self.assertIn('credential.helper=', cmd)
        self.assertIn('protocol.https.allow=always', cmd)
        self.assertIn('--depth', cmd)
        self.assertIn('--no-recurse-submodules', cmd)
        self.assertEqual(cmd[cmd.index('--') + 1], 'https://github.com/o/r')  # URL after '--'
        env = kw['env']
        self.assertEqual(env['GIT_TERMINAL_PROMPT'], '0')
        for name in secrets:
            self.assertNotIn(name, env)
        self.assertNotIn('synthetic-gh', ' '.join(cmd))

    def test_success_clones_into_a_new_unique_folder_inside_parent(self):
        first = self.fetch(sha=SHA_2, branch='develop')
        second = self.fetch()
        self.assertEqual((first.commit_sha, first.branch), (SHA_2, 'develop'))
        self.assertEqual(first.path.parent, self.parent)
        self.assertNotEqual(first.path, second.path)  # never reuses or overwrites a folder
        self.assertTrue((first.path / 'app.py').exists())
        self.assertTrue((second.path / 'app.py').exists())

    def test_never_renames_or_replaces_directories(self):
        """Regression: renaming a fresh clone failed with WinError 5 when a file
        watcher held it open. Fetching must not depend on any rename."""
        with mock.patch.object(os, 'rename', rename_blocked), mock.patch.object(os, 'replace', rename_blocked):
            result = self.fetch()
        self.assertTrue((result.path / 'app.py').exists())

    def test_failed_fetch_leaves_previous_clone_untouched_and_removes_partial(self):
        previous = self.parent / 'previous'
        previous.mkdir(parents=True)
        (previous / 'old.py').write_text('old = 1\n')
        err = subprocess.CalledProcessError(128, 'git', stderr='fatal: repository not found')
        with self.assertRaises(FetchError):
            self.fetch(clone_error=err, partial=True)
        self.assertEqual((previous / 'old.py').read_text(), 'old = 1\n')
        self.assertEqual([p.name for p in self.parent.iterdir()], ['previous'])  # partial clone removed

    def test_errors_are_fixed_messages_that_never_echo_git_output(self):
        leak = 'fatal: could not read Username for https://x-access-token:SUPERSECRET@github.com'
        with self.assertRaises(FetchError) as ctx:
            self.fetch(clone_error=subprocess.CalledProcessError(128, 'git', stderr=leak))
        self.assertIn('public', ctx.exception.message)
        self.assertNotIn('SUPERSECRET', ctx.exception.message)

    def test_timeout_missing_git_and_oversize(self):
        cases = [
            (subprocess.TimeoutExpired('git', 1), 'timed out'),
            (FileNotFoundError(), 'not installed'),
            (subprocess.CalledProcessError(1, 'git', stderr='boom'), 'Could not fetch'),
        ]
        for exc, text in cases:
            with self.subTest(text=text):
                with self.assertRaises(FetchError) as ctx:
                    self.fetch(clone_error=exc)
                self.assertIn(text, ctx.exception.message)
        with mock.patch.object(fetch_mod, 'MAX_REPO_BYTES', 1):
            with self.assertRaises(FetchError) as ctx:
                self.fetch()
            self.assertIn('too large', ctx.exception.message)
        self.assertEqual(list(self.parent.iterdir()), [])  # nothing left behind

    def test_filesystem_errors_become_safe_messages_without_paths(self):
        secret_path = 'C:\\Users\\someone\\secret-dir'
        with mock.patch.object(Path, 'mkdir', side_effect=PermissionError(13, 'Access denied', secret_path)):
            with self.assertLogs(LOGGER, 'ERROR') as logs:
                with self.assertRaises(FetchError) as ctx:
                    self.fetch()
        self.assertEqual(ctx.exception.message, STORAGE_ERROR)
        self.assertNotIn('secret-dir', ctx.exception.message)
        self.assertTrue(logs.records[0].exc_info)  # detail is kept server-side

    def test_oserror_after_clone_is_safe_and_cleans_up(self):
        with mock.patch.object(fetch_mod, '_dir_size', side_effect=OSError('disk exploded at /secret')):
            with self.assertLogs(LOGGER, 'ERROR'):
                with self.assertRaises(FetchError) as ctx:
                    self.fetch()
        self.assertEqual(ctx.exception.message, STORAGE_ERROR)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_remove_tree_never_raises_when_deletion_is_blocked(self):
        target = self.parent / 'locked'
        target.mkdir(parents=True)
        with mock.patch.object(fetch_mod.shutil, 'rmtree', rmtree_blocked):
            with self.assertLogs(LOGGER, 'WARNING'):
                self.assertFalse(fetch_mod.remove_tree(target))
        self.assertTrue(fetch_mod.remove_tree(target))  # works once unblocked
        self.assertFalse(target.exists())


# ---------------------------------------------------------------- sync service
class SyncServiceTests(StorageMixin, TestCase):
    def setUp(self):
        self.storage = self.use_temp_storage()
        self.project = Project.objects.create(name='P', repository_url=REPO_URL)

    def sync(self, files, **kw):
        with mock.patch('projects.github.sync.fetch_repository', fake_fetch(files, **kw)):
            return sync_project(self.project)

    def clones(self):
        d = repo_dir(self.project)
        return sorted(p.name for p in d.iterdir()) if d.exists() else []

    def test_sync_fetches_scans_and_indexes_with_reused_components(self):
        result = self.sync({'billing.py': BILLING, 'test_billing.py': TESTS})
        self.project.refresh_from_db()
        self.assertEqual(Path(self.project.local_path).parent, repo_dir(self.project))
        self.assertTrue(CodeChunk.objects.filter(project=self.project, file_path='billing.py').exists())
        self.assertIsNotNone(self.project.indexed_at)
        scan = result.scan
        scan.refresh_from_db()
        self.assertEqual(scan.status, Scan.Status.COMPLETE)
        self.assertEqual(scan.project, self.project)
        self.assertEqual(scan.rubric_version, '1')
        self.assertTrue(scan.findings.exists())

    def test_sync_works_end_to_end_when_directory_renames_are_blocked(self):
        """Regression for the HTTP 500 on Windows (WinError 5 on rename)."""
        with mock.patch.object(subprocess, 'run', git_runner(sha=SHA_2)), \
                mock.patch.object(os, 'rename', rename_blocked), \
                mock.patch.object(os, 'replace', rename_blocked):
            result = sync_project(self.project)
        self.project.refresh_from_db()
        self.assertEqual(result.scan.commit_sha, SHA_2)
        self.assertEqual(self.project.last_synced_sha, SHA_2)
        self.assertTrue(CodeChunk.objects.filter(project=self.project, file_path='app.py').exists())
        self.assertEqual(self.project.last_sync_error, '')

    def test_commit_sha_is_tracked_on_scan_and_project(self):
        result = self.sync({'billing.py': BILLING}, sha=SHA_1, branch='trunk')
        self.project.refresh_from_db()
        self.assertEqual(result.scan.commit_sha, SHA_1)
        self.assertEqual(self.project.last_synced_sha, SHA_1)
        self.assertIsNotNone(self.project.last_synced_at)
        self.assertEqual(self.project.default_branch, 'trunk')
        self.assertEqual(self.project.last_sync_error, '')

    def test_resync_adds_a_scan_replaces_the_index_and_removes_the_old_clone(self):
        self.sync({'billing.py': BILLING}, sha=SHA_1)
        self.project.refresh_from_db()
        first_clone = Path(self.project.local_path)
        self.sync({'shipping.py': 'def ship_order():\n    return 1\n'}, sha=SHA_2)
        self.project.refresh_from_db()
        self.assertEqual(list(self.project.scans.order_by('id').values_list('commit_sha', flat=True)), [SHA_1, SHA_2])
        self.assertEqual(self.project.last_synced_sha, SHA_2)
        paths = set(CodeChunk.objects.filter(project=self.project).values_list('file_path', flat=True))
        self.assertIn('shipping.py', paths)
        self.assertFalse(first_clone.exists())
        self.assertEqual(self.clones(), [Path(self.project.local_path).name])

    def test_blocked_cleanup_does_not_fail_the_sync_and_is_retried_next_time(self):
        self.sync({'a.py': 'x = 1\n'}, sha=SHA_1)
        self.project.refresh_from_db()
        old = Path(self.project.local_path)
        with mock.patch.object(fetch_mod.shutil, 'rmtree', rmtree_blocked), \
                self.assertLogs(LOGGER, 'WARNING'):
            self.sync({'b.py': 'y = 2\n'}, sha=SHA_2)  # must not raise
        self.project.refresh_from_db()
        new = Path(self.project.local_path)
        self.assertEqual(self.project.last_synced_sha, SHA_2)
        self.assertEqual(self.project.last_sync_error, '')
        self.assertNotEqual(old, new)
        self.assertTrue(old.exists())  # blocked, left behind for now
        self.sync({'c.py': 'z = 3\n'}, sha=SHA_1)  # next sync sweeps leftovers
        self.project.refresh_from_db()
        self.assertEqual(self.clones(), [Path(self.project.local_path).name])
        self.assertFalse(old.exists() or new.exists())

    def test_secret_files_in_a_synced_repo_are_not_indexed(self):
        self.sync({'ok.py': 'def fine():\n    return 1\n', 'config.py': f'PASSWORD = "{PW}"\n'})
        self.assertFalse(CodeChunk.objects.filter(content__contains=PW).exists())
        self.assertFalse(CodeChunk.objects.filter(file_path='config.py').exists())

    def test_failed_fetch_keeps_previous_local_path_clone_scan_and_index(self):
        self.sync({'billing.py': BILLING}, sha=SHA_1)
        self.project.refresh_from_db()
        before = dict(
            scans=self.project.scans.count(), chunks=CodeChunk.objects.count(),
            sha=self.project.last_synced_sha, path=self.project.local_path,
            indexed_at=self.project.indexed_at, clones=self.clones(),
        )
        with mock.patch('projects.github.sync.fetch_repository', side_effect=FetchError('Could not fetch the repository.')):
            with self.assertRaises(FetchError):
                sync_project(self.project)
        self.project.refresh_from_db()
        self.assertEqual(self.project.scans.count(), before['scans'])
        self.assertEqual(CodeChunk.objects.count(), before['chunks'])
        self.assertEqual(self.project.last_synced_sha, before['sha'])
        self.assertEqual(self.project.local_path, before['path'])
        self.assertEqual(self.project.indexed_at, before['indexed_at'])
        self.assertEqual(self.clones(), before['clones'])
        self.assertTrue((Path(before['path']) / 'billing.py').exists())  # old code still on disk
        self.assertEqual(self.project.last_sync_error, 'Could not fetch the repository.')
        self.assertIsNone(self.project.sync_started_at)  # lock released

    def test_successful_sync_clears_previous_error(self):
        Project.objects.filter(pk=self.project.pk).update(last_sync_error='old failure')
        self.project.refresh_from_db()
        self.sync({'billing.py': BILLING})
        self.project.refresh_from_db()
        self.assertEqual(self.project.last_sync_error, '')

    def test_unexpected_failure_is_logged_with_traceback_and_stored_generically(self):
        with mock.patch('projects.github.sync.fetch_repository', fake_fetch({'a.py': 'x = 1\n'})), \
                mock.patch('projects.github.sync.index_project', side_effect=RuntimeError('internal /secret/path')):
            with self.assertLogs(LOGGER, 'ERROR') as logs:
                with self.assertRaises(RuntimeError):
                    sync_project(self.project)
        self.assertIn('RuntimeError: internal /secret/path', log_text(logs.records))  # full detail in the log
        self.project.refresh_from_db()
        self.assertEqual(self.project.last_sync_error, UNEXPECTED_ERROR)
        self.assertNotIn('secret', self.project.last_sync_error)
        self.assertIsNone(self.project.sync_started_at)
        self.assertIsNone(self.project.last_synced_at)  # never marked as synced

    def test_failure_after_fetch_restores_previous_local_path_and_drops_new_clone(self):
        self.sync({'billing.py': BILLING}, sha=SHA_1)
        self.project.refresh_from_db()
        previous = self.project.local_path
        with mock.patch('projects.github.sync.fetch_repository', fake_fetch({'new.py': 'n = 1\n'}, sha=SHA_2)), \
                mock.patch('projects.github.sync.index_project', side_effect=RuntimeError('boom')):
            with self.assertLogs(LOGGER, 'ERROR'):
                with self.assertRaises(RuntimeError):
                    sync_project(self.project)
        self.project.refresh_from_db()
        self.assertEqual(self.project.local_path, previous)  # consistent with the unchanged index
        self.assertEqual(self.clones(), [Path(previous).name])
        self.assertEqual(self.project.last_synced_sha, SHA_1)

    def test_logs_never_contain_credentials_from_the_environment(self):
        env = {'GITHUB_TOKEN': 'synthetic-gh-token-123', 'ANTHROPIC_AUTH_TOKEN': 'synthetic-ai-token-456'}
        with mock.patch.dict(os.environ, env), \
                mock.patch('projects.github.sync.fetch_repository', fake_fetch({'a.py': 'x = 1\n'})), \
                mock.patch('projects.github.sync.index_project', side_effect=RuntimeError('boom')):
            with self.assertLogs(LOGGER, 'INFO') as logs:
                with self.assertRaises(RuntimeError):
                    sync_project(self.project)
        text = log_text(logs.records)
        for value in env.values():
            self.assertNotIn(value, text)

    def test_concurrent_sync_is_rejected_but_stale_lock_is_ignored(self):
        Project.objects.filter(pk=self.project.pk).update(sync_started_at=timezone.now())
        with self.assertRaises(SyncInProgress):
            self.sync({'a.py': 'x = 1\n'})
        self.project.refresh_from_db()
        self.assertEqual(self.project.last_sync_error, '')  # a busy lock is not recorded as a failure
        self.assertIsNotNone(self.project.sync_started_at)  # and the other sync's lock is left alone
        Project.objects.filter(pk=self.project.pk).update(sync_started_at=timezone.now() - timedelta(minutes=30))
        self.sync({'a.py': 'x = 1\n'})  # no error

    def test_invalid_stored_url_is_rejected_at_sync_time(self):
        Project.objects.filter(pk=self.project.pk).update(repository_url='file:///etc')  # e.g. set via admin
        self.project.refresh_from_db()
        with mock.patch('projects.github.sync.fetch_repository') as fetch:
            with self.assertRaises(InvalidRepositoryURL):
                sync_project(self.project)
            fetch.assert_not_called()

    def test_changing_repository_discards_old_clone_and_index(self):
        self.sync({'billing.py': BILLING})
        self.project.refresh_from_db()
        self.assertTrue(repo_dir(self.project).exists())
        change_repository(self.project, REPO_URL)  # same URL: nothing happens
        self.assertTrue(CodeChunk.objects.exists())
        change_repository(self.project, 'https://github.com/example-org/other-repo')
        self.project.refresh_from_db()
        self.assertFalse(CodeChunk.objects.exists())
        self.assertFalse(repo_dir(self.project).exists())
        self.assertEqual((self.project.local_path, self.project.last_synced_sha, self.project.indexed_at), ('', '', None))

    def test_changing_repository_survives_a_blocked_folder_delete(self):
        self.sync({'billing.py': BILLING})
        self.project.refresh_from_db()
        with mock.patch.object(fetch_mod.shutil, 'rmtree', rmtree_blocked), self.assertLogs(LOGGER, 'WARNING'):
            change_repository(self.project, 'https://github.com/example-org/other-repo')  # must not raise
        self.project.refresh_from_db()
        self.assertEqual(self.project.repository_url, 'https://github.com/example-org/other-repo')
        self.assertEqual(self.project.local_path, '')
        self.assertFalse(CodeChunk.objects.exists())

    def test_deleting_a_project_removes_its_clone(self):
        self.sync({'billing.py': BILLING})
        path = repo_dir(self.project)
        self.assertTrue(path.exists())
        self.project.delete()
        self.assertFalse(path.exists())
        self.assertFalse(CodeChunk.objects.exists())

    def test_deleting_a_project_survives_a_blocked_folder_delete(self):
        self.sync({'billing.py': BILLING})
        pk = self.project.pk
        with mock.patch.object(fetch_mod.shutil, 'rmtree', rmtree_blocked), self.assertLogs(LOGGER, 'WARNING'):
            self.project.delete()  # must not raise
        self.assertFalse(Project.objects.filter(pk=pk).exists())


# ---------------------------------------------------------------- API permissions
class GitHubApiTests(StorageMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', password='pw-12345678')
        cls.maint = User.objects.create_user('maint', password='pw-12345678')
        cls.viewer = User.objects.create_user('viewer', password='pw-12345678')
        cls.outsider = User.objects.create_user('outsider', password='pw-12345678')
        cls.project = Project.objects.create(name='A', repository_url=REPO_URL)
        for user, role in [(cls.owner, Role.OWNER), (cls.maint, Role.MAINTAINER), (cls.viewer, Role.VIEWER)]:
            ProjectMembership.objects.create(user=user, project=cls.project, role=role)

    def setUp(self):
        cache.clear()  # throttle counters
        self.use_temp_storage()

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def url(self, name):
        return reverse(name, args=[self.project.pk])

    def sync_post(self, files=None):
        with mock.patch('projects.github.sync.fetch_repository', fake_fetch(files or {'billing.py': BILLING})):
            return self.client.post(self.url('project-sync'))

    # --- repository URL: Owner only
    def test_owner_sets_normalized_url(self):
        self.login(self.owner)
        resp = self.client.patch(self.url('project-repository'),
                                 {'repository_url': 'https://github.com/example-org/new-repo.git'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['repository_url'], 'https://github.com/example-org/new-repo')
        self.project.refresh_from_db()
        self.assertEqual(self.project.repository_url, 'https://github.com/example-org/new-repo')

    def test_invalid_url_is_400_and_not_saved(self):
        self.login(self.owner)
        for bad in ['http://github.com/o/r', 'https://evil.com/o/r', 'file:///etc/passwd', 'git@github.com:o/r.git']:
            resp = self.client.patch(self.url('project-repository'), {'repository_url': bad}, format='json')
            self.assertEqual(resp.status_code, 400, bad)
        self.project.refresh_from_db()
        self.assertEqual(self.project.repository_url, REPO_URL)

    def test_owner_can_disconnect_with_blank_url(self):
        self.login(self.owner)
        resp = self.client.patch(self.url('project-repository'), {'repository_url': ''}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['repository_url'], '')

    def test_only_owner_can_set_url(self):
        body = {'repository_url': 'https://github.com/example-org/x'}
        for user in (self.maint, self.viewer):
            self.login(user)
            self.assertEqual(self.client.patch(self.url('project-repository'), body, format='json').status_code, 403)
        self.login(self.outsider)
        self.assertEqual(self.client.patch(self.url('project-repository'), body, format='json').status_code, 404)
        self.client.credentials()
        self.assertEqual(self.client.patch(self.url('project-repository'), body, format='json').status_code, 401)
        self.project.refresh_from_db()
        self.assertEqual(self.project.repository_url, REPO_URL)

    # --- sync: Owner and Maintainer only
    def test_owner_and_maintainer_can_sync(self):
        for user in (self.owner, self.maint):
            self.login(user)
            resp = self.sync_post()
            self.assertEqual(resp.status_code, 200, user.username)
            self.assertEqual(resp.data['commit_sha'], SHA_1)
            self.assertTrue(Scan.objects.filter(pk=resp.data['scan_id'], project=self.project).exists())

    def test_viewer_cannot_sync_and_non_member_gets_404(self):
        self.login(self.viewer)
        self.assertEqual(self.sync_post().status_code, 403)
        self.login(self.outsider)
        self.assertEqual(self.sync_post().status_code, 404)
        self.client.credentials()
        self.assertEqual(self.sync_post().status_code, 401)
        self.assertEqual(Scan.objects.count(), 0)
        self.assertEqual(CodeChunk.objects.count(), 0)

    def test_sync_without_repository_is_400(self):
        Project.objects.filter(pk=self.project.pk).update(repository_url='')
        self.login(self.owner)
        self.assertEqual(self.client.post(self.url('project-sync')).status_code, 400)

    def test_failed_sync_is_502_with_safe_message_and_visible_error(self):
        self.login(self.owner)
        self.sync_post()
        with mock.patch('projects.github.sync.fetch_repository',
                        side_effect=FetchError('Repository not found, or it is private. Only public GitHub repositories are supported.')):
            resp = self.client.post(self.url('project-sync'))
        self.assertEqual(resp.status_code, 502)
        self.assertIn('public', resp.data['detail'])
        detail = self.client.get(self.url('project-detail')).data
        self.assertIn('private', detail['last_sync_error'])
        self.assertEqual(detail['last_synced_sha'], SHA_1)  # previous success preserved
        self.assertEqual(self.project.scans.count(), 1)

    def test_unexpected_error_is_generic_500_and_logged_with_traceback(self):
        self.login(self.owner)
        with mock.patch('projects.github.sync.fetch_repository', fake_fetch({'a.py': 'x = 1\n'})), \
                mock.patch('projects.github.sync.index_project', side_effect=RuntimeError('internal /secret/path')):
            with self.assertLogs(LOGGER, 'ERROR') as logs:
                resp = self.client.post(self.url('project-sync'))
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.data['detail'], UNEXPECTED_ERROR)
        self.assertNotIn('secret', resp.content.decode())
        self.assertIn('RuntimeError: internal /secret/path', log_text(logs.records))

    def test_error_before_the_fetch_is_generic_not_a_stale_message(self):
        Project.objects.filter(pk=self.project.pk).update(last_sync_error='stale message from earlier')
        self.login(self.owner)
        with mock.patch('projects.github.sync._acquire_lock', side_effect=RuntimeError('db exploded')):
            with self.assertLogs(LOGGER, 'ERROR'):
                resp = self.client.post(self.url('project-sync'))
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.data['detail'], UNEXPECTED_ERROR)
        self.assertNotIn('stale', resp.content.decode())
        self.project.refresh_from_db()
        self.assertIsNone(self.project.sync_started_at)  # never took (or left) the lock

    def test_concurrent_sync_is_409(self):
        Project.objects.filter(pk=self.project.pk).update(sync_started_at=timezone.now())
        self.login(self.owner)
        self.assertEqual(self.sync_post().status_code, 409)

    def test_project_detail_exposes_sync_state_but_not_server_paths(self):
        self.login(self.owner)
        self.sync_post()
        data = self.client.get(self.url('project-detail')).data
        self.assertEqual(data['last_synced_sha'], SHA_1)
        self.assertNotIn('local_path', data)
        self.assertNotIn('sync_started_at', data)

    # --- AI chat opt-in
    def settings_patch(self, enabled):
        return self.client.patch(self.url('project-settings'), {'ai_chat_enabled': enabled}, format='json')

    def test_ai_chat_is_off_by_default(self):
        self.assertFalse(Project.objects.get(pk=self.project.pk).ai_chat_enabled)
        self.login(self.viewer)
        self.assertFalse(self.client.get(self.url('project-detail')).data['ai_chat_enabled'])

    def test_only_owner_can_change_ai_setting(self):
        for user in (self.maint, self.viewer):
            self.login(user)
            self.assertEqual(self.settings_patch(True).status_code, 403)
        self.login(self.outsider)
        self.assertEqual(self.settings_patch(True).status_code, 404)
        self.client.credentials()
        self.assertEqual(self.settings_patch(True).status_code, 401)
        self.assertFalse(Project.objects.get(pk=self.project.pk).ai_chat_enabled)
        self.login(self.owner)
        self.assertEqual(self.settings_patch(True).status_code, 200)
        self.assertTrue(Project.objects.get(pk=self.project.pk).ai_chat_enabled)

    def test_setting_requires_a_boolean(self):
        self.login(self.owner)
        self.assertEqual(self.client.patch(self.url('project-settings'), {}, format='json').status_code, 400)

    def test_chat_is_blocked_by_backend_until_enabled_and_never_calls_ai(self):
        self.login(self.owner)
        self.sync_post()  # indexed, but chat not enabled
        for user in (self.owner, self.maint, self.viewer):
            self.login(user)
            with mock.patch.object(llm, 'complete') as ai:
                resp = self.client.post(self.url('project-chat'), {'question': 'invoice total'}, format='json')
                self.assertEqual(resp.status_code, 403, user.username)
                ai.assert_not_called()

    def test_chat_works_after_owner_enables_and_stops_after_disable(self):
        self.login(self.owner)
        self.sync_post()
        self.settings_patch(True)
        self.login(self.viewer)
        with mock.patch.object(llm, 'complete', return_value='It sums the items [S1].'):
            resp = self.client.post(self.url('project-chat'), {'question': 'invoice total'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['citations'][0]['file_path'], 'billing.py')
        self.login(self.owner)
        self.settings_patch(False)
        with mock.patch.object(llm, 'complete') as ai:
            resp = self.client.post(self.url('project-chat'), {'question': 'invoice total'}, format='json')
            self.assertEqual(resp.status_code, 403)
            ai.assert_not_called()

    def test_non_member_chat_is_404_not_403(self):
        self.login(self.outsider)
        self.assertEqual(self.client.post(self.url('project-chat'), {'question': 'x y'}, format='json').status_code, 404)
