from rest_framework import serializers

from .github.url import InvalidRepositoryURL, parse_github_url
from .models import Finding, Project, Scan


class ProjectSerializer(serializers.ModelSerializer):
    # Annotated onto the queryset by selectors.accessible_projects().
    my_role = serializers.CharField(read_only=True)

    class Meta:
        model = Project
        fields = [
            'id',
            'name',
            'description',
            'repository_url',
            'default_branch',
            'created_at',
            'my_role',
            'ai_chat_enabled',
            'last_synced_at',
            'last_synced_sha',
            'last_sync_error',
        ]
        read_only_fields = fields


class ScanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Scan
        fields = [
            'id',
            'commit_sha',
            'rubric_version',
            'status',
            'overall_score',
            'coverage',
            'created_at',
        ]
        read_only_fields = fields


class FindingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Finding
        fields = [
            'id',
            'dimension',
            'status',
            'severity',
            'title',
            'description',
            'file_path',
            'line_number',
            'recommendation',
        ]
        read_only_fields = fields


class ChatRequestSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=500, trim_whitespace=True)


class RepositorySerializer(serializers.Serializer):
    """Blank disconnects the repository. Otherwise the URL is validated
    and stored in normalized form (https://github.com/owner/repo)."""

    repository_url = serializers.CharField(allow_blank=True, max_length=200, trim_whitespace=True)

    def validate_repository_url(self, value):
        if not value:
            return ''
        try:
            return parse_github_url(value).clone_url
        except InvalidRepositoryURL as e:
            raise serializers.ValidationError(str(e))


class ProjectSettingsSerializer(serializers.Serializer):
    ai_chat_enabled = serializers.BooleanField()
