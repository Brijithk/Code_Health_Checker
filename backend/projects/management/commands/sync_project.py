from django.core.management.base import BaseCommand, CommandError

from projects.github.fetch import FetchError
from projects.github.sync import SyncInProgress, sync_project
from projects.github.url import InvalidRepositoryURL
from projects.models import Project


class Command(BaseCommand):
    help = "Fetch a project's public GitHub repository, scan it and index it for chat."

    def add_arguments(self, parser):
        parser.add_argument('project', type=int, help='Project ID (its repository_url must be set).')

    def handle(self, *args, **opts):
        try:
            project = Project.objects.get(pk=opts['project'])
        except Project.DoesNotExist:
            raise CommandError(f'Project {opts["project"]} does not exist.')
        if not project.repository_url:
            raise CommandError('This project has no repository_url.')
        try:
            r = sync_project(project)
        except (InvalidRepositoryURL, SyncInProgress) as e:
            raise CommandError(str(e))
        except FetchError as e:
            raise CommandError(e.message)
        self.stdout.write(self.style.SUCCESS(
            f'Synced {project.repository_url} @ {r.commit_sha[:7]} (branch {r.branch or "unknown"})'
        ))
        self.stdout.write(
            f'Scan #{r.scan.pk} saved; indexed {r.index.files_indexed} files, {r.index.chunks} chunks.'
        )
