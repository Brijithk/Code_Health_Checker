"""Fetch a PUBLIC GitHub repository with a shallow clone.

This MVP supports public repositories only and uses no credentials of any
kind. Git runs with a scrubbed environment (no inherited tokens), no user or
system credential helpers and no prompts, so a private repository simply
fails instead of silently authenticating as whoever runs the server.

Future private-repository support should add per-project authorization
(for example a GitHub App installation token) as an explicit parameter of
`fetch_repository`, never a shared server-wide token. This is the only place
that would need to change.

Every fetch clones into a NEW, uniquely named folder and never renames or
overwrites an existing one. Renaming a freshly cloned folder is unreliable on
Windows, where file watchers and antivirus can hold new folders open
(WinError 5/32). The previous clone is therefore never touched by a fetch, and
a failed fetch cannot damage it.

Cloned code is never executed. Hooks/templates are disabled, submodules and
LFS are skipped, and symlinks are checked out as plain files.
"""
import logging
import os
import re
import shutil
import stat
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from projects.scanner.git_info import is_valid_sha

from .url import GitHubRepo

logger = logging.getLogger('projects.github')

CLONE_TIMEOUT_SECONDS = 120
MAX_REPO_BYTES = 200 * 1024 * 1024
STORAGE_ERROR = 'Could not store the fetched repository on the server. Please try again.'

_SAFE_BRANCH = re.compile(r'^[A-Za-z0-9._/-]{1,100}$')
# Only these inherited variables reach git (PATH/Windows basics, proxy and TLS
# settings that corporate networks need). Tokens and API keys are not passed.
_PASSTHROUGH_ENV = (
    'PATH', 'SYSTEMROOT', 'SystemDrive', 'TEMP', 'TMP', 'TMPDIR', 'LANG',
    'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'ALL_PROXY',
    'http_proxy', 'https_proxy', 'no_proxy', 'all_proxy',
    'SSL_CERT_FILE', 'SSL_CERT_DIR', 'GIT_SSL_CAINFO',
)

_GIT_CONFIG = [
    '-c', 'credential.helper=',          # never use stored credentials
    '-c', 'protocol.allow=never',        # then allow https only
    '-c', 'protocol.https.allow=always',
    '-c', 'core.symlinks=false',
    '-c', 'core.fsmonitor=false',
    '-c', 'submodule.recurse=false',
]


class FetchError(Exception):
    """Carries a fixed, user-safe message. Never raw git output or paths."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class Fetched:
    path: Path
    commit_sha: str
    branch: str  # '' if it could not be determined


def _clean_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in _PASSTHROUGH_ENV if k in os.environ}
    env.update({
        'GIT_TERMINAL_PROMPT': '0',
        'GIT_ASKPASS': '',
        'SSH_ASKPASS': '',
        'GIT_LFS_SKIP_SMUDGE': '1',
        'GIT_CONFIG_GLOBAL': os.devnull,  # ignore the operator's personal git config
    })
    return env


def _git(args: list[str]) -> str:
    try:
        done = subprocess.run(
            ['git', *_GIT_CONFIG, *args],
            capture_output=True, text=True, check=True,
            timeout=CLONE_TIMEOUT_SECONDS, env=_clean_env(),
        )
    except FileNotFoundError:
        raise FetchError('Git is not installed on the server.') from None
    except subprocess.TimeoutExpired:
        raise FetchError('Fetching the repository timed out.') from None
    except subprocess.CalledProcessError as e:
        stderr = (e.stderr or '').lower()
        if any(s in stderr for s in ('not found', 'authentication', 'could not read', 'terminal prompts')):
            raise FetchError(
                'Repository not found, or it is private. Only public GitHub repositories are supported.'
            ) from None
        raise FetchError('Could not fetch the repository.') from None
    return done.stdout.strip()


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob('*') if f.is_file() and not f.is_symlink())


def remove_tree(path: Path) -> bool:
    """Best-effort recursive delete. NEVER raises: on Windows a folder can be
    held open by another process, and failing to clean up must not fail a sync.
    Returns False (and logs) if something is left behind; the next sync's
    sweep retries."""
    def onexc(func, p, exc):
        os.chmod(p, stat.S_IWRITE)  # git marks object files read-only
        func(p)

    try:
        if path.exists():
            shutil.rmtree(path, onexc=onexc)
        return True
    except OSError:
        logger.warning('Could not remove %s (in use?). It will be retried on the next sync.', path)
        return False


def sweep_stale_clones(parent: Path, keep: Path | None) -> None:
    """Delete everything in a project's clone folder except `keep` (the clone
    in use). Retries cleanups that were blocked earlier. Best-effort."""
    try:
        children = list(parent.iterdir())
    except OSError:
        return
    for child in children:
        if keep is not None and child.resolve() == keep.resolve():
            continue
        if child.is_symlink():
            continue  # never follow links out of the storage folder
        if child.is_dir():
            remove_tree(child)


def fetch_repository(repo: GitHubRepo, parent: Path) -> Fetched:
    """Shallow-clone `repo` into a new unique folder inside `parent`.

    Nothing existing in `parent` is modified, so a failure leaves any previous
    clone exactly as it was. Raises FetchError with a safe message on failure.
    """
    dest = parent / f'{time.strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:6]}'
    try:
        parent.mkdir(parents=True, exist_ok=True)
        _git([
            'clone', '--depth', '1', '--single-branch', '--no-tags',
            '--no-recurse-submodules', '--template=', '--', repo.clone_url, str(dest),
        ])
        if _dir_size(dest) > MAX_REPO_BYTES:
            raise FetchError(f'Repository is too large (limit {MAX_REPO_BYTES // 1024 // 1024} MB).')
        sha = _git(['-C', str(dest), 'rev-parse', 'HEAD'])
        if not is_valid_sha(sha):
            raise FetchError('Could not determine the fetched commit.')
        branch = _git(['-C', str(dest), 'rev-parse', '--abbrev-ref', 'HEAD'])
        branch = branch if _SAFE_BRANCH.match(branch) and branch != 'HEAD' else ''
        return Fetched(path=dest, commit_sha=sha, branch=branch)
    except FetchError:
        remove_tree(dest)
        raise
    except OSError:
        # Disk full, permissions, locked files... Log the detail server-side only.
        logger.exception('Filesystem error while fetching into %s', parent)
        remove_tree(dest)
        raise FetchError(STORAGE_ERROR) from None
    except BaseException:
        remove_tree(dest)
        raise
