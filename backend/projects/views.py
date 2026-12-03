from rest_framework import status
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from .chat.indexing import index_project
from .chat.llm import LLMError, LLMNotConfigured
from .chat.service import NOT_INDEXED_TEXT, answer_question
from .github.fetch import FetchError
from .github.sync import UNEXPECTED_ERROR, SyncInProgress, change_repository, sync_project
from .github.url import InvalidRepositoryURL
from .models import ProjectMembership
from .selectors import accessible_projects, get_project_or_404, get_scan_or_404, require_role
from .serializers import (
    ChatRequestSerializer, FindingSerializer, ProjectSerializer, ProjectSettingsSerializer,
    RepositorySerializer, ScanSerializer,
)


class LoginView(ObtainAuthToken):
    """POST username + password, receive an auth token."""

    throttle_scope = 'login'


class ProjectListView(ListAPIView):
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return accessible_projects(self.request.user)


class ProjectDetailView(RetrieveAPIView):
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return accessible_projects(self.request.user)


class ScanListView(ListAPIView):
    serializer_class = ScanSerializer

    def get_queryset(self):
        project = get_project_or_404(self.request.user, self.kwargs['project_id'])
        return project.scans.all()


class FindingListView(ListAPIView):
    serializer_class = FindingSerializer

    def get_queryset(self):
        project = get_project_or_404(self.request.user, self.kwargs['project_id'])
        scan = get_scan_or_404(project, self.kwargs['scan_id'])
        return scan.findings.all()


class IndexView(APIView):
    """GET: index status (any member). POST: (re)build the index (Maintainer+)."""

    throttle_scope = 'index'

    def get(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        return Response({
            'indexed_at': project.indexed_at,
            'chunk_count': project.chunks.count(),
            'configured': bool(project.local_path),
        })

    def post(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        require_role(project, ProjectMembership.Role.MAINTAINER)
        try:
            result = index_project(project)
        except ValueError as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'files_indexed': result.files_indexed,
            'chunks': result.chunks,
            'skipped': [{'file_path': p, 'reason': r} for p, r in result.skipped[:100]],
            'skipped_count': len(result.skipped),
        })


class ChatView(APIView):
    """Ask a question about this project's indexed code (any member)."""

    throttle_scope = 'chat'

    def post(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        if not project.ai_chat_enabled:
            # Enforced here, not just in the UI: nothing is retrieved or sent.
            return Response(
                {'detail': 'AI chat is disabled for this project. An owner must enable it.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not project.chunks.exists():
            return Response({'detail': NOT_INDEXED_TEXT}, status=status.HTTP_409_CONFLICT)
        try:
            answer = answer_question(project, serializer.validated_data['question'])
        except LLMNotConfigured:
            return Response(
                {'detail': 'AI chat is not configured on the server.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except LLMError as e:
            return Response({'detail': str(e)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(answer.as_dict())


class RepositoryView(APIView):
    """PATCH: set, change or clear the GitHub repository URL (Owner only)."""

    def patch(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        require_role(project, ProjectMembership.Role.OWNER)
        serializer = RepositorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        change_repository(project, serializer.validated_data['repository_url'])
        return Response(ProjectSerializer(project).data)


class ProjectSettingsView(APIView):
    """PATCH: enable or disable AI chat (Owner only)."""

    def patch(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        require_role(project, ProjectMembership.Role.OWNER)
        serializer = ProjectSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project.ai_chat_enabled = serializer.validated_data['ai_chat_enabled']
        project.save(update_fields=['ai_chat_enabled'])
        return Response(ProjectSerializer(project).data)


class SyncView(APIView):
    """POST: fetch the public GitHub repository, scan it and index it
    (Maintainer or Owner). Runs synchronously."""

    throttle_scope = 'sync'

    def post(self, request, project_id):
        project = get_project_or_404(request.user, project_id)
        require_role(project, ProjectMembership.Role.MAINTAINER)
        if not project.repository_url:
            return Response({'detail': 'No GitHub repository is set for this project.'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            result = sync_project(project)
        except InvalidRepositoryURL as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except SyncInProgress as e:
            return Response({'detail': str(e)}, status=status.HTTP_409_CONFLICT)
        except FetchError as e:
            return Response({'detail': e.message}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception:
            # sync_project already logged the traceback server-side. Never expose internals.
            return Response({'detail': UNEXPECTED_ERROR},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({
            'commit_sha': result.commit_sha,
            'branch': result.branch,
            'scan_id': result.scan.pk,
            'files_indexed': result.index.files_indexed,
            'chunks': result.index.chunks,
            'skipped_count': len(result.index.skipped),
        })
