from django.conf import settings
from django.db import models


class Project(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    repository_url = models.URLField(blank=True)
    default_branch = models.CharField(max_length=200, default='main')
    created_at = models.DateTimeField(auto_now_add=True)
    # Server-side directory with the project's source code, used by the code
    # chat indexer. Set only by operators (admin or `index_project` command),
    # never through the API, and never returned by it.
    local_path = models.CharField(max_length=1000, blank=True)
    indexed_at = models.DateTimeField(null=True, blank=True)
    # AI chat sends code snippets to an external AI provider, so it is opt-in.
    # Only an Owner can change it; the backend blocks chat while False.
    ai_chat_enabled = models.BooleanField(default=False)
    # GitHub sync state (see projects/github/sync.py). Updated only on success,
    # except last_sync_error, which records the latest failure.
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_synced_sha = models.CharField(max_length=40, blank=True)
    last_sync_error = models.CharField(max_length=300, blank=True)
    # Non-null while a sync is running (simple lock; stale after a timeout).
    sync_started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['name', 'id']

    def __str__(self):
        return self.name


class ProjectMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = 'OWNER', 'Owner'
        MAINTAINER = 'MAINTAINER', 'Maintainer'
        VIEWER = 'VIEWER', 'Viewer'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='project_memberships',
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='memberships'
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.VIEWER
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'project'], name='unique_user_project_membership'
            )
        ]

    def __str__(self):
        return f'{self.user} - {self.project} ({self.role})'


class Scan(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued', 'Queued'
        RUNNING = 'running', 'Running'
        COMPLETE = 'complete', 'Complete'
        FAILED = 'failed', 'Failed'

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='scans'
    )
    # Full 40-character SHA of the scanned commit (see ARCHITECTURE.md section 8).
    commit_sha = models.CharField(max_length=40)
    rubric_version = models.CharField(max_length=20)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED
    )
    # Both null until a scan completes. A null score means "not computed",
    # never "perfect". See CODE_HEALTH_RUBRIC.md scoring.
    overall_score = models.FloatField(null=True, blank=True)
    coverage = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'Scan {self.pk} of {self.project} @ {self.commit_sha[:7]}'


class Finding(models.Model):
    class Dimension(models.TextChoices):
        SECURITY = 'security', 'Security'
        TEST_COVERAGE = 'test_coverage', 'Test coverage'
        SCALABILITY = 'scalability', 'Scalability'
        PERFORMANCE = 'performance', 'Performance'
        ERROR_HANDLING = 'error_handling', 'Error handling and reliability'
        PRIVACY = 'privacy', 'Privacy and compliance readiness'
        MAINTAINABILITY = 'maintainability', 'Maintainability'
        DEPENDENCY_HEALTH = 'dependency_health', 'Dependency health'
        OBSERVABILITY = 'observability', 'Observability'

    # Values mirror the four statuses in CODE_HEALTH_RUBRIC.md.
    # There is deliberately no default: a status must be set explicitly,
    # so nothing silently becomes Pass.
    class Status(models.TextChoices):
        PASS = 'pass', 'Pass'
        NEEDS_ATTENTION = 'needs_attention', 'Needs Attention'
        FAIL = 'fail', 'Fail'
        NOT_ASSESSED = 'not_assessed', 'Not Assessed'

    class Severity(models.TextChoices):
        CRITICAL = 'critical', 'Critical'
        HIGH = 'high', 'High'
        MEDIUM = 'medium', 'Medium'
        LOW = 'low', 'Low'
        INFO = 'info', 'Info'

    scan = models.ForeignKey(
        Scan, on_delete=models.CASCADE, related_name='findings'
    )
    dimension = models.CharField(max_length=30, choices=Dimension.choices)
    status = models.CharField(max_length=20, choices=Status.choices)
    severity = models.CharField(max_length=20, choices=Severity.choices)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    file_path = models.CharField(max_length=1000, blank=True)
    line_number = models.PositiveIntegerField(null=True, blank=True)
    recommendation = models.TextField(blank=True)

    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['scan', 'dimension'])]

    def __str__(self):
        return f'{self.dimension}: {self.title}'


class CodeChunk(models.Model):
    """A slice of one source file, kept with its path and line numbers.

    Searched through the SQLite FTS5 table `projects_codechunk_fts`
    (rowid == CodeChunk.id). Always filtered by project.
    """

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name='chunks'
    )
    file_path = models.CharField(max_length=1000)  # relative to the project root
    line_start = models.PositiveIntegerField()
    line_end = models.PositiveIntegerField()
    content = models.TextField()

    class Meta:
        ordering = ['file_path', 'line_start']
        indexes = [models.Index(fields=['project', 'file_path'])]

    def __str__(self):
        return f'{self.file_path}:{self.line_start}-{self.line_end}'
