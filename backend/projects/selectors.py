"""Access-controlled lookups. All views get projects through here.

Keeping the membership check in one place means a view cannot forget it.
A project the user is not a member of is indistinguishable from one that
does not exist (404), so project IDs are not leaked.
"""
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied

from .models import Project, ProjectMembership, Scan

ROLE_RANK = {
    ProjectMembership.Role.VIEWER: 1,
    ProjectMembership.Role.MAINTAINER: 2,
    ProjectMembership.Role.OWNER: 3,
}


def accessible_projects(user):
    """Projects the user is a member of, annotated with the user's role."""
    return Project.objects.filter(memberships__user=user).annotate(
        my_role=F('memberships__role')
    )


def get_project_or_404(user, project_id):
    try:
        return get_object_or_404(accessible_projects(user), pk=project_id)
    except (ValueError, TypeError):
        raise Http404


def get_scan_or_404(project, scan_id):
    """Scan must belong to the already-authorized project."""
    return get_object_or_404(Scan, project=project, pk=scan_id)


def require_role(project, minimum):
    """Call on a project from accessible_projects(). Non-members already got a
    404 there; members with too low a role get 403."""
    if ROLE_RANK[project.my_role] < ROLE_RANK[minimum]:
        raise PermissionDenied('Your role does not allow this action.')
