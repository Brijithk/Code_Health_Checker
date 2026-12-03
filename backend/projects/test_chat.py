"""Tests for code indexing, retrieval, chat permissions and citation validation.
All source code and secrets here are synthetic (secrets assembled at runtime)."""
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .chat import llm
from .chat.indexing import index_project
from .chat.retrieval import MAX_CHUNKS, MAX_CONTEXT_CHARS, Snippet, retrieve
from .chat.service import INSUFFICIENT_TEXT, SENTINEL, answer_question, validate_citations
from .models import CodeChunk, Project, ProjectMembership

User = get_user_model()
Role = ProjectMembership.Role
FAKE_PW = 'Zq8' + 'vL2' + 'mN9' + 'xT4'

BILLING = '''\
def calculate_invoice_total(items, tax_rate):
    """Sum line items and apply sales tax."""
    subtotal = sum(i.price * i.quantity for i in items)
    return subtotal * (1 + tax_rate)


def applyLoyaltyDiscount(total, years):
    return total * 0.95 if years > 2 else total
'''
USERS = '''\
def create_user(name):
    return {"name": name.strip().lower()}
'''
OTHER_PROJECT = '''\
def rotate_satellite_antenna(angle):
    return angle % 360
'''


def make_dir(files: dict[str, str], case: TestCase) -> Path:
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    return root


def make_project(case, name, files) -> Project:
    root = make_dir(files, case)
    project = Project.objects.create(name=name, local_path=str(root))
    index_project(project)
    return project


class IndexingTests(TestCase):
    def test_chunks_keep_paths_and_line_numbers(self):
        long_file = '\n'.join(f'x{i} = {i}' for i in range(1, 121)) + '\nneedle_marker = 1\n'
        project = make_project(self, 'P', {'pkg/long.py': long_file})
        chunks = list(CodeChunk.objects.filter(project=project, file_path='pkg/long.py'))
        self.assertGreater(len(chunks), 1)
        hit = [c for c in chunks if 'needle_marker' in c.content][0]
        lines = long_file.splitlines()
        self.assertEqual(lines[hit.line_end - 1], 'needle_marker = 1')
        self.assertEqual(hit.content.splitlines()[0], lines[hit.line_start - 1])

    def test_sensitive_files_and_secret_files_are_not_indexed(self):
        root = make_dir({
            'ok.py': 'def fine():\n    return 1\n',
            '.env': 'API_URL=http://localhost\n',
            'server.pem': 'not really a key\n',
            'settings.py': f'DB_PASSWORD = "{FAKE_PW}"\ndef helper():\n    return 2\n',
            'node_modules/lib/index.js': 'function hidden() {}\n',
        }, self)
        project = Project.objects.create(name='P', local_path=str(root))
        result = index_project(project)
        indexed = set(CodeChunk.objects.values_list('file_path', flat=True))
        self.assertEqual(indexed, {'ok.py'})
        skipped = dict(result.skipped)
        self.assertEqual(skipped['.env'], 'environment file')
        self.assertEqual(skipped['server.pem'], 'sensitive file type')
        self.assertEqual(skipped['settings.py'], 'likely contains a secret')
        # the secret value is nowhere in the database
        self.assertFalse(CodeChunk.objects.filter(content__contains=FAKE_PW).exists())

    def test_reindex_replaces_old_chunks(self):
        project = make_project(self, 'P', {'a.py': 'def old_function():\n    pass\n'})
        Path(project.local_path, 'a.py').write_text('def new_function():\n    pass\n')
        index_project(project)
        self.assertEqual(retrieve(project, 'old'), [])
        self.assertEqual(len(retrieve(project, 'new')), 1)

    def test_project_without_directory_raises(self):
        with self.assertRaises(ValueError):
            index_project(Project.objects.create(name='Empty'))


class RetrievalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        pass

    def setUp(self):
        self.a = make_project(self, 'A', {'billing.py': BILLING, 'users.py': USERS})
        self.b = make_project(self, 'B', {'space.py': OTHER_PROJECT})

    def test_finds_relevant_chunk_with_path_and_lines(self):
        snippets = retrieve(self.a, 'How is the invoice total calculated?')
        self.assertTrue(snippets)
        top = snippets[0]
        self.assertEqual(top.file_path, 'billing.py')
        self.assertEqual((top.line_start, top.id), (1, 'S1'))
        self.assertIn('calculate_invoice_total', top.content)

    def test_camel_case_identifiers_are_searchable(self):
        snippets = retrieve(self.a, 'loyalty discount')
        self.assertEqual(snippets[0].file_path, 'billing.py')

    def test_never_returns_another_projects_code(self):
        self.assertEqual(retrieve(self.a, 'rotate satellite antenna'), [])
        found = retrieve(self.b, 'rotate satellite antenna')
        self.assertEqual([s.file_path for s in found], ['space.py'])
        for project in (self.a, self.b):
            for s in retrieve(project, 'invoice user antenna'):
                self.assertTrue(
                    CodeChunk.objects.filter(project=project, file_path=s.file_path).exists()
                )

    def test_no_match_or_only_stopwords_returns_nothing(self):
        self.assertEqual(retrieve(self.a, 'zebra xylophone'), [])
        self.assertEqual(retrieve(self.a, 'what is the'), [])

    def test_fts_syntax_in_question_is_harmless(self):
        for q in ['"', 'invoice" OR "', 'NEAR(a b) *', "total' ; DROP TABLE x; --", '(invoice']:
            retrieve(self.a, q)  # must not raise

    def test_results_are_size_limited(self):
        big = {f'f{i}.py': ('shared_term = 1\n' * 40) for i in range(30)}
        project = make_project(self, 'Big', big)
        snippets = retrieve(project, 'shared term')
        self.assertLessEqual(len(snippets), MAX_CHUNKS)
        self.assertLessEqual(sum(len(s.content) for s in snippets), MAX_CONTEXT_CHARS)


class CitationValidationTests(TestCase):
    snippets = [
        Snippet('S1', 'a.py', 1, 10, 'code one'),
        Snippet('S2', 'b.py', 5, 20, 'code two'),
    ]

    def test_valid_citations_kept_and_deduplicated(self):
        text, cited, invalid = validate_citations('Uses X [S1], also Y [S2][S1].', self.snippets)
        self.assertEqual([s.id for s in cited], ['S1', 'S2'])
        self.assertEqual((text, invalid), ('Uses X [S1], also Y [S2][S1].', 0))

    def test_invented_labels_are_removed_and_counted(self):
        text, cited, invalid = validate_citations('Claim [S1, S7] and other [S9].', self.snippets)
        self.assertEqual([s.id for s in cited], ['S1'])
        self.assertEqual(invalid, 2)
        self.assertNotIn('S7', text)
        self.assertNotIn('S9', text)

    def test_ordinary_brackets_untouched(self):
        text, cited, _ = validate_citations('Reads items[0] and S1 [see below]', self.snippets)
        self.assertEqual(text, 'Reads items[0] and S1 [see below]')
        self.assertEqual(cited, [])


class AnswerFlowTests(TestCase):
    def setUp(self):
        self.project = make_project(self, 'A', {'billing.py': BILLING, 'users.py': USERS})

    def ask(self, question, reply):
        sent = {}

        def fake(system, user):
            sent['system'], sent['user'] = system, user
            return reply

        return answer_question(self.project, question, complete=fake), sent

    def test_supported_answer_has_verified_citation_with_stored_lines(self):
        result, sent = self.ask('How is invoice total calculated?', 'It sums items and adds tax [S1].')
        self.assertTrue(result.sufficient_evidence)
        c = result.citations[0]
        self.assertEqual((c['id'], c['file_path'], c['line_start']), ('S1', 'billing.py', 1))
        self.assertIn('calculate_invoice_total', c['snippet'])
        self.assertIn('S1', sent['user'])

    def test_only_retrieved_snippets_are_sent(self):
        _, sent = self.ask('invoice total', 'ok [S1]')
        self.assertIn('calculate_invoice_total', sent['user'])
        self.assertNotIn('create_user', sent['user'])  # users.py was not relevant

    def test_citation_to_unsupplied_snippet_means_insufficient_evidence(self):
        result, _ = self.ask('invoice total', 'It is computed somewhere [S9].')
        self.assertFalse(result.sufficient_evidence)
        self.assertEqual(result.answer, INSUFFICIENT_TEXT)
        self.assertEqual(result.citations, [])
        self.assertEqual(result.removed_invalid_citations, 1)

    def test_answer_without_citations_means_insufficient_evidence(self):
        result, _ = self.ask('invoice total', 'It multiplies by tax.')
        self.assertFalse(result.sufficient_evidence)
        self.assertEqual(result.answer, INSUFFICIENT_TEXT)

    def test_model_sentinel_means_insufficient_evidence(self):
        result, _ = self.ask('invoice total', SENTINEL)
        self.assertFalse(result.sufficient_evidence)
        self.assertEqual(result.answer, INSUFFICIENT_TEXT)

    def test_no_retrieved_code_skips_the_ai_entirely(self):
        def must_not_be_called(system, user):
            raise AssertionError('AI was called without evidence')

        result = answer_question(self.project, 'zebra xylophone', complete=must_not_be_called)
        self.assertFalse(result.sufficient_evidence)
        self.assertEqual(result.chunks_sent, 0)

    def test_prompt_marks_sources_as_untrusted_data(self):
        _, sent = self.ask('invoice total', 'x [S1]')
        self.assertIn('untrusted', sent['system'])
        self.assertIn(SENTINEL, sent['system'])


class ChatApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner', password='pw-12345678')
        cls.viewer = User.objects.create_user('viewer', password='pw-12345678')
        cls.maintainer = User.objects.create_user('maint', password='pw-12345678')
        cls.outsider = User.objects.create_user('outsider', password='pw-12345678')
        cls.project = Project.objects.create(name='A', ai_chat_enabled=True)
        for user, role in [(cls.owner, Role.OWNER), (cls.viewer, Role.VIEWER), (cls.maintainer, Role.MAINTAINER)]:
            ProjectMembership.objects.create(user=user, project=cls.project, role=role)
        cls.other = Project.objects.create(name='Other')
        ProjectMembership.objects.create(user=cls.outsider, project=cls.other, role=Role.OWNER)

    def setUp(self):
        root = make_dir({'billing.py': BILLING}, self)
        Project.objects.filter(pk=self.project.pk).update(local_path=str(root))
        self.project.refresh_from_db()

    def login(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def index_url(self, p=None):
        return reverse('project-index', args=[(p or self.project).pk])

    def chat_url(self, p=None):
        return reverse('project-chat', args=[(p or self.project).pk])

    def ask(self, question='How is the invoice total calculated?'):
        return self.client.post(self.chat_url(), {'question': question}, format='json')

    # --- authentication and membership ---

    def test_requires_authentication(self):
        for resp in (self.client.get(self.index_url()), self.client.post(self.index_url()), self.ask()):
            self.assertEqual(resp.status_code, 401)

    def test_non_members_get_404_for_index_and_chat(self):
        self.login(self.outsider)
        self.assertEqual(self.client.get(self.index_url()).status_code, 404)
        self.assertEqual(self.client.post(self.index_url()).status_code, 404)
        self.assertEqual(self.ask().status_code, 404)

    def test_non_member_cannot_trigger_indexing_or_see_other_chunks(self):
        self.login(self.owner)
        self.assertEqual(self.client.post(self.index_url()).status_code, 200)
        self.login(self.outsider)
        before = CodeChunk.objects.count()
        self.client.post(self.index_url())
        self.assertEqual(CodeChunk.objects.count(), before)

    # --- indexing roles ---

    def test_viewer_cannot_index_but_maintainer_and_owner_can(self):
        self.login(self.viewer)
        self.assertEqual(self.client.post(self.index_url()).status_code, 403)
        self.assertEqual(CodeChunk.objects.count(), 0)
        for user in (self.maintainer, self.owner):
            self.login(user)
            resp = self.client.post(self.index_url())
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data['files_indexed'], 1)

    def test_viewer_can_read_index_status(self):
        self.login(self.viewer)
        resp = self.client.get(self.index_url())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['chunk_count'], 0)
        self.assertTrue(resp.data['configured'])

    def test_index_without_configured_directory_is_400(self):
        self.login(self.outsider)
        resp = self.client.post(self.index_url(self.other))
        self.assertEqual(resp.status_code, 400)

    def test_local_path_is_never_exposed_by_the_api(self):
        self.login(self.owner)
        self.assertNotIn('local_path', self.client.get(reverse('project-detail', args=[self.project.pk])).data)
        self.assertNotIn('local_path', self.client.get(reverse('project-list')).data[0])
        self.assertNotIn(self.project.local_path, json.dumps(self.client.get(self.index_url()).data, default=str))

    # --- chat ---

    def test_chat_before_indexing_is_409(self):
        self.login(self.viewer)
        self.assertEqual(self.ask().status_code, 409)

    def test_viewer_can_chat_and_gets_validated_citations(self):
        index_project(self.project)
        self.login(self.viewer)
        with mock.patch.object(llm, 'complete', return_value='It sums items then adds tax [S1].'):
            resp = self.ask()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data['sufficient_evidence'])
        self.assertEqual(resp.data['citations'][0]['file_path'], 'billing.py')
        self.assertEqual(resp.data['retrieval']['method'], 'keyword search (SQLite FTS5, BM25)')

    def test_chat_cannot_reach_another_projects_code(self):
        other_root = make_dir({'space.py': OTHER_PROJECT}, self)
        Project.objects.filter(pk=self.other.pk).update(local_path=str(other_root))
        self.other.refresh_from_db()
        index_project(self.other)
        index_project(self.project)
        self.login(self.owner)
        seen = {}

        def fake(system, user):
            seen['user'] = user
            return 'Nope [S1]'

        with mock.patch.object(llm, 'complete', side_effect=fake):
            resp = self.client.post(self.chat_url(), {'question': 'rotate satellite antenna'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data['sufficient_evidence'])
        self.assertNotIn('user', seen)  # nothing relevant in THIS project: AI never called

    def test_insufficient_evidence_is_reported_by_the_api(self):
        index_project(self.project)
        self.login(self.owner)
        with mock.patch.object(llm, 'complete', return_value='Something uncited.'):
            resp = self.ask()
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data['sufficient_evidence'])
        self.assertEqual(resp.data['answer'], INSUFFICIENT_TEXT)

    def test_question_validation(self):
        index_project(self.project)
        self.login(self.owner)
        self.assertEqual(self.client.post(self.chat_url(), {'question': '   '}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.chat_url(), {'question': 'x' * 501}, format='json').status_code, 400)

    def test_unconfigured_ai_is_503_and_gateway_failure_is_502(self):
        index_project(self.project)
        self.login(self.owner)
        env = {k: v for k, v in os.environ.items() if not k.startswith('ANTHROPIC_')}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.ask().status_code, 503)
        with mock.patch.object(llm, 'complete', side_effect=llm.LLMError('AI service returned HTTP 500.')):
            self.assertEqual(self.ask().status_code, 502)


class LLMClientTests(TestCase):
    ENV = {
        'ANTHROPIC_BASE_URL': 'https://gateway.invalid/',
        'ANTHROPIC_MODEL': 'synthetic-model',
        'ANTHROPIC_AUTH_TOKEN': 'synthetic-token-value',
    }

    def fake_response(self, payload):
        resp = mock.MagicMock()
        resp.__enter__.return_value = mock.MagicMock()
        patcher = mock.patch('json.load', return_value=payload)
        return resp, patcher

    def test_request_uses_env_config_and_never_leaks_token_in_errors(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured['url'] = request.full_url
            captured['auth'] = request.get_header('Authorization')
            captured['body'] = json.loads(request.data)
            raise llm.urllib.error.HTTPError(request.full_url, 401, 'no', {}, None)

        with mock.patch.dict(os.environ, self.ENV), \
                mock.patch.object(llm.urllib.request, 'urlopen', fake_urlopen):
            with self.assertRaises(llm.LLMError) as ctx:
                llm.complete('sys', 'user')
        self.assertEqual(captured['url'], 'https://gateway.invalid/v1/messages')
        self.assertEqual(captured['auth'], 'Bearer synthetic-token-value')
        self.assertEqual(captured['body']['model'], 'synthetic-model')
        self.assertNotIn('synthetic-token-value', str(ctx.exception))

    def test_missing_configuration_raises_not_configured(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('ANTHROPIC_')}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(llm.LLMNotConfigured):
                llm.complete('sys', 'user')
