from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Finding, Project, ProjectMembership, Scan

User = get_user_model()
PASSWORD = 'test-password-123'


class AccessControlTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user('alice', password=PASSWORD)
        cls.bob = User.objects.create_user('bob', password=PASSWORD)
        cls.carol = User.objects.create_user('carol', password=PASSWORD)  # no projects

        cls.project_a = Project.objects.create(name='Alpha')
        cls.project_b = Project.objects.create(name='Bravo')
        ProjectMembership.objects.create(
            user=cls.alice, project=cls.project_a, role=ProjectMembership.Role.OWNER
        )
        ProjectMembership.objects.create(
            user=cls.bob, project=cls.project_b, role=ProjectMembership.Role.VIEWER
        )

        cls.scan_a = Scan.objects.create(
            project=cls.project_a, commit_sha='a' * 40, rubric_version='1'
        )
        cls.scan_b = Scan.objects.create(
            project=cls.project_b, commit_sha='b' * 40, rubric_version='1'
        )
        Finding.objects.create(
            scan=cls.scan_a,
            dimension=Finding.Dimension.SECURITY,
            status=Finding.Status.FAIL,
            severity=Finding.Severity.CRITICAL,
            title='Hardcoded secret',
        )
        Finding.objects.create(
            scan=cls.scan_b,
            dimension=Finding.Dimension.OBSERVABILITY,
            status=Finding.Status.NOT_ASSESSED,
            severity=Finding.Severity.HIGH,
            title='No production config available',
        )

    def login_as(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    # --- authentication ---

    def test_login_returns_token(self):
        response = self.client.post(
            reverse('login'), {'username': 'alice', 'password': PASSWORD}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['token'])

    def test_login_rejects_bad_password(self):
        response = self.client.post(
            reverse('login'), {'username': 'alice', 'password': 'wrong'}
        )
        self.assertEqual(response.status_code, 400)

    def test_endpoints_require_authentication(self):
        urls = [
            reverse('project-list'),
            reverse('project-detail', args=[self.project_a.pk]),
            reverse('scan-list', args=[self.project_a.pk]),
            reverse('finding-list', args=[self.project_a.pk, self.scan_a.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 401)

    # --- project list / detail ---

    def test_list_only_returns_member_projects(self):
        self.login_as(self.alice)
        response = self.client.get(reverse('project-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p['name'] for p in response.data], ['Alpha'])
        self.assertEqual(response.data[0]['my_role'], 'OWNER')

    def test_list_empty_for_user_without_membership(self):
        self.login_as(self.carol)
        response = self.client.get(reverse('project-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_member_can_view_project_detail(self):
        self.login_as(self.bob)
        response = self.client.get(reverse('project-detail', args=[self.project_b.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['name'], 'Bravo')
        self.assertEqual(response.data['my_role'], 'VIEWER')

    def test_non_member_gets_404_on_project_detail(self):
        self.login_as(self.alice)
        response = self.client.get(reverse('project-detail', args=[self.project_b.pk]))
        self.assertEqual(response.status_code, 404)

    def test_unknown_project_looks_the_same_as_forbidden(self):
        self.login_as(self.alice)
        forbidden = self.client.get(reverse('project-detail', args=[self.project_b.pk]))
        missing = self.client.get(reverse('project-detail', args=[99999]))
        self.assertEqual(forbidden.status_code, missing.status_code)
        self.assertEqual(forbidden.data, missing.data)

    # --- scans ---

    def test_member_can_list_scans(self):
        self.login_as(self.alice)
        response = self.client.get(reverse('scan-list', args=[self.project_a.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([s['commit_sha'] for s in response.data], ['a' * 40])

    def test_non_member_gets_404_on_scan_list(self):
        self.login_as(self.alice)
        response = self.client.get(reverse('scan-list', args=[self.project_b.pk]))
        self.assertEqual(response.status_code, 404)

    # --- findings ---

    def test_member_can_view_findings(self):
        self.login_as(self.alice)
        response = self.client.get(
            reverse('finding-list', args=[self.project_a.pk, self.scan_a.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([f['title'] for f in response.data], ['Hardcoded secret'])

    def test_non_member_gets_404_on_findings(self):
        self.login_as(self.alice)
        response = self.client.get(
            reverse('finding-list', args=[self.project_b.pk, self.scan_b.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_cannot_read_other_projects_scan_via_own_project_id(self):
        """Alice owns Alpha. Pairing Alpha's ID with Bravo's scan ID must 404."""
        self.login_as(self.alice)
        response = self.client.get(
            reverse('finding-list', args=[self.project_a.pk, self.scan_b.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_not_assessed_status_is_preserved(self):
        self.login_as(self.bob)
        response = self.client.get(
            reverse('finding-list', args=[self.project_b.pk, self.scan_b.pk])
        )
        self.assertEqual(response.data[0]['status'], 'not_assessed')

    # --- read-only API ---

    def test_write_methods_not_allowed(self):
        self.login_as(self.alice)
        response = self.client.post(reverse('project-list'), {'name': 'X'})
        self.assertEqual(response.status_code, 405)
