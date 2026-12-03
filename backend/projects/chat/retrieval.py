"""Keyword retrieval over one project's chunks (SQLite FTS5, BM25 ranking).

This is lexical keyword matching. It finds chunks that share words with the
question; it does not understand meaning, so a question phrased with none of
the code's vocabulary can miss relevant code.
"""
from dataclasses import dataclass

from django.db import connection

from projects.models import Project
from projects.scanner.secret_rules import contains_secret

from .text import query_terms

MAX_CHUNKS = 6
MAX_CONTEXT_CHARS = 12_000


@dataclass
class Snippet:
    id: str  # "S1", "S2", ... the label the AI must cite
    file_path: str
    line_start: int
    line_end: int
    content: str


def retrieve(project: Project, question: str) -> list[Snippet]:
    terms = query_terms(question)
    if not terms:
        return []
    match = ' OR '.join(f'"{t}"' for t in terms)  # terms are [a-z0-9] only: safe to quote
    with connection.cursor() as cur:
        cur.execute(
            # The project filter is part of the query itself, so another
            # project's chunks can never be returned.
            'SELECT c.file_path, c.line_start, c.line_end, c.content '
            'FROM projects_codechunk_fts JOIN projects_codechunk c '
            '  ON c.id = projects_codechunk_fts.rowid '
            'WHERE projects_codechunk_fts MATCH %s AND c.project_id = %s '
            'ORDER BY bm25(projects_codechunk_fts, 1.0, 2.0) LIMIT %s',
            [match, project.pk, MAX_CHUNKS * 3],
        )
        rows = cur.fetchall()

    snippets, used = [], 0
    for path, start, end, content in rows:
        if contains_secret(content):  # defence in depth; indexing already skips these
            continue
        if used + len(content) > MAX_CONTEXT_CHARS or len(snippets) >= MAX_CHUNKS:
            break
        used += len(content)
        snippets.append(Snippet(f'S{len(snippets) + 1}', path, start, end, content))
    return snippets
