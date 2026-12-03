import os
import re
import subprocess
from pathlib import Path

SHA_RE = re.compile(r'^[0-9a-f]{40}$')


def is_valid_sha(value: str) -> bool:
    return bool(SHA_RE.match(value))


def detect_commit_sha(root: Path) -> str:
    """HEAD SHA if `root` is itself the top of a git repository, else ''.

    Requiring root == repo top-level stops a project nested inside some
    other repository from being labelled with that unrelated repo's commit.
    Read-only git plumbing only; fails quietly (git missing, not a repo...).
    """
    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ['git', '-C', str(root), *args],
                capture_output=True, text=True, timeout=10, check=True,
                env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'},
            )
            return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    top = git('rev-parse', '--show-toplevel')
    if not top or not os.path.samefile(top, root):
        return ''
    sha = git('rev-parse', 'HEAD') or ''
    return sha if is_valid_sha(sha) else ''
