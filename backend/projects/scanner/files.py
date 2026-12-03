"""Safe, read-only directory walking.

The scanner never executes, imports or installs anything from the target.
Symlinks are not followed, so a link inside the project cannot make the
scan read files outside it.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {
    '.git', 'node_modules', '.venv', 'venv', 'env', '__pycache__', 'dist',
    'build', '.tox', '.mypy_cache', '.pytest_cache', '.idea', '.vscode',
    'site-packages',
}
MAX_FILE_BYTES = 1_000_000


@dataclass
class ProjectFiles:
    root: Path
    files: list[str] = field(default_factory=list)  # posix paths relative to root
    skipped_large: int = 0

    def with_suffix(self, suffix: str) -> list[str]:
        return [f for f in self.files if f.endswith(suffix)]

    def read_text(self, rel_path: str) -> str | None:
        """File contents, or None if unreadable. Never raises."""
        try:
            return (self.root / rel_path).read_text(encoding='utf-8', errors='replace')
        except OSError:
            return None


def walk_project(root: Path) -> ProjectFiles:
    result = ProjectFiles(root=root)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        # Prune in place: ignored dirs, symlinked dirs, and virtualenvs
        # (identified by pyvenv.cfg, whatever they are named).
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS
            and not (current / d).is_symlink()
            and not (current / d / 'pyvenv.cfg').exists()
        )
        for name in sorted(filenames):
            path = current / name
            if path.is_symlink():
                continue
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    result.skipped_large += 1
                    continue
            except OSError:
                continue
            result.files.append(path.relative_to(root).as_posix())
    return result
