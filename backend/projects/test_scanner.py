"""Scanner tests. All secrets here are synthetic, and are assembled at runtime
so the literal values never appear in the repository."""
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from .models import Finding, Project, Scan
from .scanner import save_scan, scan_directory
from .scanner.constants import DIMENSIONS, WEIGHTS
from .scanner.scoring import compute_score, overall_rating

S = Finding.Status
FAKE_AWS = 'AKIA' + 'A' * 16
FAKE_GH = 'ghp_' + 'b1' * 18
FAKE_PW = 'Zq8' + 'vL2' + 'mN9' + 'xT4'
FAKE_KEY_HEADER = '-----BEGIN ' + 'RSA PRIVATE KEY-----'


class TempProjectMixin:
    def make_project(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, content in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        return root

    @staticmethod
    def by_dim(report, dim):
        return [f for f in report.findings if f.dimension == dim]


class SecretDetectionTests(TempProjectMixin, SimpleTestCase):
    def secrets(self, report):
        return [f for f in report.findings if f.status == S.FAIL and f.dimension == 'security']

    def test_detects_known_token_formats_with_path_and_line(self):
        root = self.make_project({
            'app/config.py': f'import os\n\nAWS = "{FAKE_AWS}"\nGH = "{FAKE_GH}"\n{FAKE_KEY_HEADER}\n',
        })
        found = self.secrets(scan_directory(root, commit_sha=''))
        by_line = {f.line_number: f for f in found}
        self.assertEqual(set(by_line), {3, 4, 5})
        for f in found:
            self.assertEqual(f.file_path, 'app/config.py')
            self.assertEqual(f.severity, Finding.Severity.CRITICAL)
            self.assertIn('rotate', f.recommendation)

    def test_detects_generic_credential_assignments(self):
        root = self.make_project({
            'a.py': f'DB_PASSWORD = "{FAKE_PW}"\nconnect(api_key=\'{FAKE_PW}\')\ncfg = {{"auth_token": "{FAKE_PW}"}}\n',
        })
        found = self.secrets(scan_directory(root, commit_sha=''))
        self.assertEqual(sorted(f.line_number for f in found), [1, 2, 3])
        self.assertTrue(all(f.severity == Finding.Severity.HIGH for f in found))

    def test_secret_values_are_never_stored(self):
        root = self.make_project({'a.py': f'PASSWORD = "{FAKE_PW}"\nK = "{FAKE_AWS}"\n'})
        report = scan_directory(root, commit_sha='')
        blob = ' '.join(f'{f.title} {f.description} {f.recommendation}' for f in report.findings)
        for secret in (FAKE_PW, FAKE_AWS):
            self.assertNotIn(secret, blob)
        self.assertIn('[REDACTED]', blob)

    def test_ignores_placeholders_env_lookups_and_short_values(self):
        root = self.make_project({
            'a.py': (
                'import os\n'
                'API_KEY = os.environ["API_KEY"]\n'
                'PASSWORD = ""\n'
                'token = "short"\n'
                'password = "changeme-please"\n'
                'SECRET_KEY_ENV = "DJANGO_SECRET_KEY"\n'
                'msg = "password must contain letters"\n'
                'TOKEN_URL = "https://example.org/oauth/token"\n'
                'password = "********"\n'
            ),
        })
        self.assertEqual(self.secrets(scan_directory(root, commit_sha='')), [])

    def test_nosec_comment_suppresses_a_line(self):
        root = self.make_project({'a.py': f'PASSWORD = "{FAKE_PW}"  # nosec\n'})
        self.assertEqual(self.secrets(scan_directory(root, commit_sha='')), [])

    def test_skips_dependency_dirs_virtualenvs_and_non_python_files(self):
        root = self.make_project({
            'node_modules/x/a.py': f'PASSWORD = "{FAKE_PW}"\n',
            '.git/hooks/a.py': f'PASSWORD = "{FAKE_PW}"\n',
            'myenv/pyvenv.cfg': '',
            'myenv/lib/a.py': f'PASSWORD = "{FAKE_PW}"\n',
            'notes.txt': f'PASSWORD = "{FAKE_PW}"\n',
            'ok.py': 'x = 1\n',
        })
        report = scan_directory(root, commit_sha='')
        self.assertEqual(self.secrets(report), [])
        self.assertEqual(report.python_files_scanned, 1)

    def test_clean_python_code_is_pass_for_secrets_but_security_is_not_pass(self):
        root = self.make_project({'ok.py': 'x = 1\n'})
        report = scan_directory(root, commit_sha='')
        sec = self.by_dim(report, 'security')
        self.assertIn(S.PASS, [f.status for f in sec])  # secrets check itself
        self.assertEqual(report.score.dimension_status['security'], S.NOT_ASSESSED)

    def test_no_python_files_means_not_assessed_never_pass(self):
        root = self.make_project({'index.js': 'console.log(1)\n'})
        report = scan_directory(root, commit_sha='')
        self.assertNotIn(S.PASS, [f.status for f in self.by_dim(report, 'security')])
        self.assertEqual(report.python_files_scanned, 0)

    def test_does_not_follow_symlinks_outside_the_project(self):
        outside = self.make_project({'secret.py': f'PASSWORD = "{FAKE_PW}"\n'})
        root = self.make_project({'ok.py': 'x = 1\n'})
        try:
            (root / 'link.py').symlink_to(outside / 'secret.py')
            (root / 'linkdir').symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks not available on this system')
        self.assertEqual(self.secrets(scan_directory(root, commit_sha='')), [])


class TestPresenceTests(TempProjectMixin, SimpleTestCase):
    def test_no_tests_is_fail(self):
        root = self.make_project({'app.py': 'x = 1\n'})
        report = scan_directory(root, commit_sha='')
        self.assertEqual(report.score.dimension_status['test_coverage'], S.FAIL)

    def test_empty_test_named_file_does_not_count(self):
        root = self.make_project({'tests/test_nothing.py': '# todo\n', 'conftest.py': ''})
        report = scan_directory(root, commit_sha='')
        self.assertEqual(report.score.dimension_status['test_coverage'], S.FAIL)

    def test_existing_tests_are_not_a_pass_because_coverage_is_unmeasured(self):
        root = self.make_project({'tests/test_a.py': 'def test_a():\n    assert True\n'})
        report = scan_directory(root, commit_sha='')
        statuses = [f.status for f in self.by_dim(report, 'test_coverage')]
        self.assertIn(S.PASS, statuses)  # presence found
        self.assertIn(S.NOT_ASSESSED, statuses)  # coverage unknown
        self.assertEqual(report.score.dimension_status['test_coverage'], S.NOT_ASSESSED)

    def test_javascript_test_files_are_detected(self):
        root = self.make_project({'src/a.spec.ts': 'it("x", () => {})\n'})
        report = scan_directory(root, commit_sha='')
        self.assertNotEqual(report.score.dimension_status['test_coverage'], S.FAIL)


class RubricComplianceTests(TempProjectMixin, SimpleTestCase):
    def test_every_dimension_has_a_finding_and_unimplemented_are_not_assessed(self):
        report = scan_directory(self.make_project({'ok.py': 'x = 1\n'}), commit_sha='')
        implemented = {'security', 'test_coverage'}
        for key, *_ in DIMENSIONS:
            self.assertTrue(self.by_dim(report, key), key)
            if key not in implemented:
                self.assertEqual(report.score.dimension_status[key], S.NOT_ASSESSED, key)
                for f in self.by_dim(report, key):
                    self.assertIn('Not checked:', f.description)
                    self.assertIn('Why:', f.description)
                    self.assertTrue(f.recommendation.startswith('To assess:'))

    def test_clean_project_is_never_rated_healthy(self):
        report = scan_directory(self.make_project({'tests/test_a.py': 'def test_a(): pass\n'}), commit_sha='')
        self.assertEqual(report.score.coverage, 0.0)
        self.assertIsNone(report.score.assessed_score)  # not 1.0, not 0.0
        self.assertEqual(report.score.rating, 'Incomplete')

    def test_failures_are_scored_and_coverage_reflects_weights(self):
        root = self.make_project({'a.py': f'PASSWORD = "{FAKE_PW}"\n'})  # security FAIL, tests FAIL
        score = scan_directory(root, commit_sha='').score
        self.assertEqual(score.coverage, (3 + 2) / 20)
        self.assertEqual(score.assessed_score, 0.0)
        self.assertEqual(score.rating, 'Unhealthy')

    def test_missing_directory_raises(self):
        with self.assertRaises(NotADirectoryError):
            scan_directory('/definitely/not/here')


class ScoringTests(SimpleTestCase):
    def statuses(self, **overrides):
        base = {key: S.NOT_ASSESSED for key in WEIGHTS}
        base.update(overrides)
        return base

    def test_not_assessed_is_excluded_not_counted_as_pass(self):
        # Only Maintainability (weight 1) assessed, and it passes.
        score = compute_score(self.statuses(maintainability=S.PASS))
        self.assertEqual(score.assessed_score, 1.0)
        self.assertEqual(score.coverage, 1 / 20)
        self.assertEqual(score.rating, 'Incomplete')  # never Healthy while coverage < 100%

    def test_weighted_points(self):
        # security FAIL (3 x 0) + test_coverage PASS (2 x 1) = 2 / 5
        score = compute_score(self.statuses(security=S.FAIL, test_coverage=S.PASS))
        self.assertAlmostEqual(score.assessed_score, 0.4)

    def test_needs_attention_is_half_points(self):
        score = compute_score(self.statuses(performance=S.NEEDS_ATTENTION))
        self.assertEqual(score.assessed_score, 0.5)
        self.assertEqual(score.rating, 'At Risk')

    def test_healthy_requires_full_coverage(self):
        all_pass = {key: S.PASS for key in WEIGHTS}
        self.assertEqual(overall_rating(all_pass, 1.0, 1.0), 'Healthy')
        self.assertEqual(overall_rating(all_pass, 1.0, 0.9), 'Incomplete')

    def test_critical_fail_is_unhealthy_regardless_of_score(self):
        statuses = {key: S.PASS for key in WEIGHTS} | {'security': S.FAIL}
        self.assertEqual(overall_rating(statuses, 0.85, 1.0), 'Unhealthy')


class SaveAndCommandTests(TempProjectMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.project = Project.objects.create(name='Scanner target')

    def test_save_scan_persists_scan_and_findings(self):
        root = self.make_project({'a.py': f'PASSWORD = "{FAKE_PW}"\n'})
        sha = 'c' * 40
        scan = save_scan(self.project, scan_directory(root, commit_sha=sha))
        scan.refresh_from_db()
        self.assertEqual(scan.status, Scan.Status.COMPLETE)
        self.assertEqual(scan.commit_sha, sha)
        self.assertEqual(scan.rubric_version, '1')
        self.assertEqual(scan.overall_score, 0.0)
        self.assertEqual(scan.coverage, 0.25)
        saved = scan.findings.get(status=S.FAIL, dimension='security')
        self.assertEqual((saved.file_path, saved.line_number), ('a.py', 1))
        self.assertNotIn(FAKE_PW, saved.description)

    def test_unscored_scan_stores_null_not_zero(self):
        root = self.make_project({'tests/test_a.py': 'def test_a(): pass\n'})
        scan = save_scan(self.project, scan_directory(root, commit_sha=''))
        self.assertIsNone(scan.overall_score)
        self.assertEqual(scan.coverage, 0.0)

    def test_non_git_directory_has_no_commit_sha(self):
        root = self.make_project({'a.py': 'x = 1\n'})
        self.assertEqual(scan_directory(root).commit_sha, '')

    def run_command(self, *args):
        out = StringIO()
        call_command('scan_directory', *args, stdout=out)
        return out.getvalue()

    def test_command_saves_scan_and_prints_summary(self):
        root = self.make_project({'a.py': f'K = "{FAKE_AWS}"\n'})
        output = self.run_command(str(root), '--project', str(self.project.pk), '--commit-sha', 'd' * 40)
        self.assertIn('Saved Scan #', output)
        self.assertIn('Not Assessed', output)
        self.assertIn('a.py:1', output)
        self.assertNotIn(FAKE_AWS, output)
        self.assertEqual(Scan.objects.get().commit_sha, 'd' * 40)

    def test_dry_run_saves_nothing(self):
        root = self.make_project({'a.py': 'x = 1\n'})
        output = self.run_command(str(root), '--dry-run')
        self.assertIn('Dry run', output)
        self.assertEqual(Scan.objects.count(), 0)

    def test_command_validates_inputs(self):
        root = self.make_project({'a.py': 'x = 1\n'})
        with self.assertRaises(CommandError):
            self.run_command(str(root))  # --project missing
        with self.assertRaises(CommandError):
            self.run_command(str(root), '--project', '99999')
        with self.assertRaises(CommandError):
            self.run_command(str(root), '--project', str(self.project.pk), '--commit-sha', 'nope')
        with self.assertRaises(CommandError):
            self.run_command(str(root / 'missing'), '--project', str(self.project.pk))
        self.assertEqual(Scan.objects.count(), 0)
