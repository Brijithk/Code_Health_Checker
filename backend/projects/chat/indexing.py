"""Build the per-project keyword index from the project's local directory.

Read-only: files are read as text and never executed. Sensitive files and
files that look like they contain secrets are skipped entirely, so their
content is never indexed and can never be sent to the AI provider.
"""
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from django.db import connection, transaction
from django.utils import timezone

from projects.models import CodeChunk, Project
from projects.scanner.files import walk_project
from projects.scanner.secret_rules import contains_secret

from .text import split_identifiers

CHUNK_LINES = 50
CHUNK_OVERLAP = 5
MAX_LINE_CHARS = 500

INDEXED_EXTENSIONS = {
    '.py', '.js', '.jsx', '.ts', '.tsx', '.java', '.go', '.rb', '.php', '.cs', '.rs',
    '.c', '.h', '.cpp', '.sql', '.html', '.css', '.md', '.txt', '.toml', '.yml', '.yaml',
    '.cfg', '.ini',
}
SENSITIVE_SUFFIXES = {'.pem', '.key', '.p12', '.pfx', '.jks', '.keystore', '.crt', '.cer'}
SENSITIVE_NAMES = {
    '.npmrc', '.pypirc', '.netrc', '.htpasswd', 'credentials', 'credentials.json',
    'secrets.json', 'secrets.yml', 'secrets.yaml', 'id_rsa', 'id_dsa', 'id_ecdsa', 'id_ed25519',
}


@dataclass
class IndexResult:
    files_indexed: int = 0
    chunks: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (path, reason); never values


def sensitive_reason(rel_path: str) -> str | None:
    p = PurePosixPath(rel_path)
    name = p.name.lower()
    if name == '.env' or name.startswith('.env.') or name.endswith('.env'):
        return 'environment file'
    if p.suffix.lower() in SENSITIVE_SUFFIXES or name in SENSITIVE_NAMES:
        return 'sensitive file type'
    return None


def chunk_lines(text: str) -> list[tuple[int, int, str]]:
    """(line_start, line_end, content), 1-based inclusive, overlapping windows."""
    lines = [ln[:MAX_LINE_CHARS] for ln in text.splitlines()]
    chunks, start = [], 0
    while start < len(lines):
        end = min(start + CHUNK_LINES, len(lines))
        body = '\n'.join(lines[start:end])
        if body.strip():
            chunks.append((start + 1, end, body))
        if end == len(lines):
            break
        start = end - CHUNK_OVERLAP
    return chunks


def purge_index(project: Project) -> None:
    """Remove a project's chunks from both the table and the FTS index."""
    with connection.cursor() as cur:
        cur.execute(
            'DELETE FROM projects_codechunk_fts WHERE rowid IN '
            '(SELECT id FROM projects_codechunk WHERE project_id = %s)',
            [project.pk],
        )
    CodeChunk.objects.filter(project=project).delete()


def index_project(project: Project) -> IndexResult:
    if not project.local_path:
        raise ValueError('This project has no local code directory configured.')
    root = Path(project.local_path)
    if not root.is_dir():
        raise ValueError('The configured code directory does not exist on the server.')

    result = IndexResult()
    chunks: list[CodeChunk] = []
    for rel in walk_project(root.resolve()).files:
        if PurePosixPath(rel).suffix.lower() not in INDEXED_EXTENSIONS and sensitive_reason(rel) is None:
            continue  # not a source/text file we index (silently ignored)
        reason = sensitive_reason(rel)
        if reason:
            result.skipped.append((rel, reason))
            continue
        try:
            text = (root / rel).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            result.skipped.append((rel, 'unreadable or not UTF-8 text'))
            continue
        if '\x00' in text:
            result.skipped.append((rel, 'binary content'))
            continue
        if contains_secret(text):
            result.skipped.append((rel, 'likely contains a secret'))
            continue
        file_chunks = chunk_lines(text)
        if not file_chunks:
            continue
        result.files_indexed += 1
        chunks += [
            CodeChunk(project=project, file_path=rel, line_start=s, line_end=e, content=c)
            for s, e, c in file_chunks
        ]

    with transaction.atomic():
        purge_index(project)
        CodeChunk.objects.bulk_create(chunks, batch_size=500)
        rows = CodeChunk.objects.filter(project=project).values_list('id', 'file_path', 'content')
        with connection.cursor() as cur:
            cur.executemany(
                'INSERT INTO projects_codechunk_fts(rowid, content, file_path) VALUES (%s, %s, %s)',
                [(i, content + '\n' + split_identifiers(content), path) for i, path, content in rows],
            )
        project.indexed_at = timezone.now()
        project.save(update_fields=['indexed_at'])
    result.chunks = len(chunks)
    return result
