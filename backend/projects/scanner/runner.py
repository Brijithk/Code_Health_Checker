from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction

from projects.models import Finding, Project, Scan

from .constants import D, RUBRIC_VERSION
from .files import walk_project
from .findings import FindingData, not_assessed
from .git_info import detect_commit_sha
from .has_tests import check_tests
from .scoring import Score, compute_score, dimension_statuses
from .secret_rules import check_secrets

SCANNER_NOTE = 'this scanner version (0.1) only implements hardcoded-secret and test-presence checks.'

# Dimensions with no implemented checks yet: (what, needed).
UNIMPLEMENTED = {
    D.SCALABILITY: (
        'statelessness, query patterns, pagination, background processing',
        'a scanner version with scalability rules, or architecture and load-test documentation.',
    ),
    D.PERFORMANCE: (
        'algorithmic hot spots, N+1 queries, payload and bundle size',
        'a scanner version with performance rules, or profiling and benchmark data.',
    ),
    D.ERROR_HANDLING: (
        'exception handling, timeouts, retries, resource cleanup',
        'a scanner version with error-handling rules.',
    ),
    D.PRIVACY: (
        'personal-data handling, retention, deletion and consent mechanisms',
        'a scanner version with privacy rules, plus data-flow and policy documents.',
    ),
    D.MAINTAINABILITY: (
        'code structure, complexity, duplication, documentation',
        'a scanner version with maintainability rules.',
    ),
    D.DEPENDENCY_HEALTH: (
        'dependency manifests, lockfiles, known vulnerabilities, licenses',
        'a scanner version that parses manifests, plus a vulnerability advisory data source.',
    ),
    D.OBSERVABILITY: (
        'logging, metrics, tracing, alerting',
        'a scanner version with observability rules, plus production monitoring configuration.',
    ),
}


@dataclass
class ScanReport:
    root: Path
    commit_sha: str
    findings: list[FindingData]
    score: Score
    files_seen: int = 0
    python_files_scanned: int = 0
    stats: dict = field(default_factory=dict)


def scan_directory(path: str | Path, commit_sha: str | None = None) -> ScanReport:
    """Run all implemented checks on a local directory. Does not touch the database."""
    root = Path(path).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f'{path} is not a directory')

    project = walk_project(root)
    findings: list[FindingData] = []

    secret_findings, py_scanned = check_secrets(project)
    findings += secret_findings
    # Secret scanning is one slice of Security. Everything else is unchecked,
    # so Security can never read as Pass from this scanner.
    findings.append(
        not_assessed(
            D.SECURITY,
            'authentication, authorization, injection, encryption, CI/CD security',
            SCANNER_NOTE,
            'a scanner version with these security rules, or a manual security review.',
        )
    )
    findings += check_tests(project)
    for dimension, (what, needed) in UNIMPLEMENTED.items():
        findings.append(not_assessed(dimension, what, SCANNER_NOTE, needed))

    score = compute_score(dimension_statuses(findings))
    return ScanReport(
        root=root,
        commit_sha=commit_sha if commit_sha is not None else detect_commit_sha(root),
        findings=findings,
        score=score,
        files_seen=len(project.files),
        python_files_scanned=py_scanned,
        stats={'skipped_large_files': project.skipped_large},
    )


def save_scan(project: Project, report: ScanReport) -> Scan:
    """Persist a report as a Scan with its Findings. Findings and the final
    status are written in one transaction, so a scan is never half-saved as
    complete."""
    scan = Scan.objects.create(
        project=project,
        commit_sha=report.commit_sha,
        rubric_version=RUBRIC_VERSION,
        status=Scan.Status.RUNNING,
    )
    try:
        with transaction.atomic():
            Finding.objects.bulk_create(
                Finding(scan=scan, **vars(f)) for f in report.findings
            )
            scan.overall_score = report.score.assessed_score
            scan.coverage = report.score.coverage
            scan.status = Scan.Status.COMPLETE
            scan.save(update_fields=['overall_score', 'coverage', 'status'])
    except Exception:
        scan.status = Scan.Status.FAILED
        scan.save(update_fields=['status'])
        raise
    return scan
