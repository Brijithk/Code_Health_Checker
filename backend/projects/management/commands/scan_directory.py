from django.core.management.base import BaseCommand, CommandError

from projects.models import Project
from projects.scanner import save_scan, scan_directory
from projects.scanner.constants import DIMENSIONS, LABELS
from projects.scanner.findings import Status
from projects.scanner.git_info import is_valid_sha

STATUS_TEXT = {
    Status.PASS: 'Pass',
    Status.NEEDS_ATTENTION: 'Needs Attention',
    Status.FAIL: 'FAIL',
    Status.NOT_ASSESSED: 'Not Assessed',
}


class Command(BaseCommand):
    help = (
        'Scan a local project directory for hardcoded secrets and test presence, '
        'and save the result as a Scan on an existing project.'
    )

    def add_arguments(self, parser):
        parser.add_argument('path', help='Local directory to scan (read-only).')
        parser.add_argument('--project', type=int, help='ID of the Project to attach the scan to.')
        parser.add_argument('--commit-sha', help='Full 40-char commit SHA. Default: auto-detect from git.')
        parser.add_argument('--dry-run', action='store_true', help='Print results without saving.')

    def handle(self, *args, **opts):
        project = None
        if not opts['dry_run']:
            if opts['project'] is None:
                raise CommandError('--project is required unless --dry-run is used.')
            try:
                project = Project.objects.get(pk=opts['project'])
            except Project.DoesNotExist:
                raise CommandError(f'Project {opts["project"]} does not exist.')

        sha = opts['commit_sha']
        if sha is not None and not is_valid_sha(sha):
            raise CommandError('--commit-sha must be 40 lowercase hex characters.')

        try:
            report = scan_directory(opts['path'], commit_sha=sha)
        except NotADirectoryError as e:
            raise CommandError(str(e))

        self._print(report)
        if project is None:
            self.stdout.write(self.style.WARNING('\nDry run: nothing was saved.'))
            return
        scan = save_scan(project, report)
        self.stdout.write(self.style.SUCCESS(
            f'\nSaved Scan #{scan.pk} for project "{project.name}" ({len(report.findings)} findings).'
        ))

    def _print(self, report):
        w = self.stdout.write
        w(f'Scanned: {report.root}')
        w(f'Commit:  {report.commit_sha or "(not available)"}')
        w(f'Files:   {report.files_seen} seen, {report.python_files_scanned} Python files scanned\n')

        w('Dimensions')
        for key, _, tier, weight in DIMENSIONS:
            status = report.score.dimension_status[key]
            w(f'  {STATUS_TEXT[status]:<16} {LABELS[key]} ({tier}, weight {weight})')

        score = report.score.assessed_score
        w(f'\nAssessed score: {"n/a (nothing could be assessed)" if score is None else f"{score:.0%}"}')
        w(f'Coverage:       {report.score.coverage:.0%} of rubric weight assessed')
        w(f'Rating:         {report.score.rating}')
        w('Note: Not Assessed dimensions are unknown risk, not a pass.')

        issues = [f for f in report.findings if f.status in (Status.FAIL, Status.NEEDS_ATTENTION)]
        if issues:
            w('\nIssues')
            for f in issues:
                loc = f'{f.file_path}:{f.line_number}' if f.file_path and f.line_number else f.file_path
                w(f'  [{STATUS_TEXT[f.status]}] {f.title}' + (f'  ({loc})' if loc else ''))
