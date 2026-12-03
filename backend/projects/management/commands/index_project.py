from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from projects.chat.indexing import index_project
from projects.models import Project


class Command(BaseCommand):
    help = (
        "Set a project's local code directory and (re)build its code-chat search index. "
        'Operator-only: the directory is never settable through the API.'
    )

    def add_arguments(self, parser):
        parser.add_argument('project', type=int, help='Project ID.')
        parser.add_argument('path', nargs='?', help='Local code directory (default: keep the saved one).')

    def handle(self, *args, **opts):
        try:
            project = Project.objects.get(pk=opts['project'])
        except Project.DoesNotExist:
            raise CommandError(f'Project {opts["project"]} does not exist.')
        if opts['path']:
            path = Path(opts['path']).resolve()
            if not path.is_dir():
                raise CommandError(f'{opts["path"]} is not a directory.')
            project.local_path = str(path)
            project.save(update_fields=['local_path'])
        try:
            result = index_project(project)
        except ValueError as e:
            raise CommandError(str(e))
        self.stdout.write(f'Project "{project.name}": {project.local_path}')
        self.stdout.write(f'Indexed {result.files_indexed} files into {result.chunks} chunks.')
        for path, reason in result.skipped:
            self.stdout.write(self.style.WARNING(f'  skipped {path}: {reason}'))
        self.stdout.write('Search method: keyword (SQLite FTS5), not semantic.')
