from django.db import migrations

# Keyword index for code chunks. rowid is set to CodeChunk.id by the indexer.
# `porter unicode61` = word tokens with English stemming. This is lexical
# keyword matching (BM25 ranking), not semantic search.
CREATE = """
CREATE VIRTUAL TABLE projects_codechunk_fts USING fts5(
    content, file_path, tokenize = 'porter unicode61'
)
"""


class Migration(migrations.Migration):
    dependencies = [('projects', '0002_code_chunks')]
    operations = [
        migrations.RunSQL(CREATE, reverse_sql='DROP TABLE projects_codechunk_fts'),
    ]
