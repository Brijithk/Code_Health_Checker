from django.contrib import admin

from .models import Finding, Project, ProjectMembership, Scan

admin.site.register(Project)
admin.site.register(ProjectMembership)
admin.site.register(Scan)
admin.site.register(Finding)
