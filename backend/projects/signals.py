from django.db.models.signals import post_delete, pre_delete
from django.dispatch import receiver

from .chat.indexing import purge_index
from .github.fetch import remove_tree
from .github.sync import repo_dir
from .models import Project


@receiver(pre_delete, sender=Project)
def purge_search_index(sender, instance, **kwargs):
    """Keep the FTS table in sync when a project is deleted."""
    purge_index(instance)


@receiver(post_delete, sender=Project)
def remove_cloned_repository(sender, instance, **kwargs):
    """Delete the server-managed clone (path derived from the ID, never user input)."""
    remove_tree(repo_dir(instance))
