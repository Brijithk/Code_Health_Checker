"""Orchestrates: fetch from GitHub -> scan -> index for chat.

Scanning and indexing are done by the existing `scan_directory`/`save_scan`
and `index_project`; nothing is reimplemented here.
"""
import logging
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from projects.chat.indexing import IndexResult, index_project, purge_index
from projects.models import Project, Scan
from projects.scanner import save_scan, scan_directory

from .fetch import FetchError, fetch_repository, remove_tree, sweep_stale_clones
from .url import parse_github_url

logger = logging.getLogger('projects.github')

LOCK_STALE_AFTER = timedelta(minutes=10)
UNEXPECTED_ERROR = 'Sync failed unexpectedly after fetching the repository. Please try again.'


class SyncInProgress(Exception):
    pass


@dataclass
class SyncResult:
    commit_sha: str
    branch: str
    scan: Scan
    index: IndexResult


def repo_dir(project: Project) -> Path:
    """The project's clone folder (server-chosen, derived only from the ID).
    Each sync clones into a new subfolder here; `local_path` points at the
    current one."""
    return Path(settings.REPO_STORAGE_DIR) / str(project.pk)


def _acquire_lock(project: Project) -> None:
    now = timezone.now()
    won = Project.objects.filter(pk=project.pk).filter(
        Q(sync_started_at__isnull=True) | Q(sync_started_at__lt=now - LOCK_STALE_AFTER)
    ).update(sync_started_at=now)
    if not won:
        raise SyncInProgress('A sync is already running for this project.')


def _release_lock(project: Project) -> None:
    Project.objects.filter(pk=project.pk).update(sync_started_at=None)


def _record_error(project: Project, message: str) -> None:
    Project.objects.filter(pk=project.pk).update(last_sync_error=message[:300])
    project.last_sync_error = message[:300]


def sync_project(project: Project) -> SyncResult:
    """Fetch the project's public GitHub repository, scan it and index it.

    Raises InvalidRepositoryURL, SyncInProgress or FetchError. On any failure
    the previous clone, `local_path`, scans and index stay exactly as they were.
    Unexpected exceptions are logged with a full traceback (server-side only)
    and re-raised; the stored/API message stays generic.
    """
    repo = parse_github_url(project.repository_url)  # re-validated every time
    previous_path = project.local_path
    new_path: Path | None = None
    locked = False
    try:
        _acquire_lock(project)
        locked = True
        fetched = fetch_repository(repo, repo_dir(project))
        new_path = fetched.path
        project.local_path = str(new_path)
        project.save(update_fields=['local_path'])
        report = scan_directory(new_path, commit_sha=fetched.commit_sha)
        scan = save_scan(project, report)
        index = index_project(project)
        project.last_synced_at = timezone.now()
        project.last_synced_sha = fetched.commit_sha
        project.last_sync_error = ''
        if fetched.branch:
            project.default_branch = fetched.branch
        project.save(update_fields=[
            'last_synced_at', 'last_synced_sha', 'last_sync_error', 'default_branch',
        ])
        # Success: the new clone is in use. Remove the old one(s); blocked
        # deletions are logged and retried by the next sync's sweep.
        sweep_stale_clones(repo_dir(project), keep=new_path)
        return SyncResult(fetched.commit_sha, project.default_branch, scan, index)
    except SyncInProgress:
        raise  # another sync owns the lock; not a failure of this project
    except FetchError as e:
        logger.info('Fetch failed for project %s: %s', project.pk, e.message)
        _record_error(project, e.message)
        raise
    except Exception:
        logger.exception('Unexpected error syncing project %s', project.pk)
        _record_error(project, UNEXPECTED_ERROR)
        _roll_back_to_previous(project, previous_path, new_path)
        raise
    finally:
        if locked:
            _release_lock(project)


def _roll_back_to_previous(project: Project, previous_path: str, new_path: Path | None) -> None:
    """After a failure past the fetch, keep `local_path` consistent with the
    (unchanged) index: point back at the previous clone, drop the new one."""
    if new_path is None:
        return
    try:
        project.local_path = previous_path
        project.save(update_fields=['local_path'])
    except Exception:
        logger.exception('Could not restore the previous local_path for project %s', project.pk)
    remove_tree(new_path)


def change_repository(project: Project, new_url: str) -> None:
    """Set (or clear) the repository URL. A different repository invalidates
    the old clone and index, so chat can never answer from the previous repo."""
    if new_url == project.repository_url:
        return
    purge_index(project)
    remove_tree(repo_dir(project))  # best-effort: a locked folder must not block this
    project.repository_url = new_url
    project.local_path = ''
    project.indexed_at = None
    project.last_synced_at = None
    project.last_synced_sha = ''
    project.last_sync_error = ''
    project.save()
