"""Shared text helpers for indexing and querying (must tokenize the same way)."""
import re

_CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')
_WORD = re.compile(r'[A-Za-z0-9]+')

STOPWORDS = frozenset(
    'a an the is are was were be been do does did how what why when where which who whom '
    'this that these those it its in on at of to for from by with and or not can could '
    'should would will i you we they me my our your please tell show explain about any '
    'there here has have had as if then than into out up'.split()
)


def split_identifiers(text: str) -> str:
    """getUserName -> 'get User Name' so camelCase words are searchable.
    (snake_case is already split by the FTS tokenizer.)"""
    return _CAMEL.sub(' ', text)


def query_terms(question: str, limit: int = 12) -> list[str]:
    seen: list[str] = []
    for word in _WORD.findall(split_identifiers(question)):
        w = word.lower()
        if len(w) >= 2 and w not in STOPWORDS and w not in seen:
            seen.append(w)
    return seen[:limit]
