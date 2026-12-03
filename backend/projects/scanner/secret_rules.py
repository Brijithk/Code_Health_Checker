"""Hardcoded-secret detection for Python files (Security dimension).

Heuristic and regex based, so it has both false positives and false
negatives. A clean result means "none of these patterns matched", never
"the code is secure". The matched secret value is NEVER stored or printed:
only a redacted copy of the line is kept.
"""
import re

from .constants import D
from .files import ProjectFiles
from .findings import FindingData, Severity, Status, not_assessed

MAX_SECRET_FINDINGS = 200
MAX_LINE_CHARS = 200
REDACTED = '[REDACTED]'

# Known token formats. (rule name, pattern, severity)
TOKEN_RULES = [
    ('AWS access key ID', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b'), Severity.CRITICAL),
    ('GitHub token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{36,}\b'), Severity.CRITICAL),
    ('Slack token', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'), Severity.CRITICAL),
    (
        'Private key block',
        re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY(?: BLOCK)?-----'),
        Severity.CRITICAL,
    ),
]

# name = "literal", name: "literal", "name": "literal", f(name="literal")
GENERIC_RULE = re.compile(
    r"""(?ix)
    (?P<name>[\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|token|private[_-]?key)[\w.-]*)
    ["']?\s*[:=]\s*
    (?P<q>["'])(?P<value>[^"'\n]{8,})(?P=q)
    """
)

PLACEHOLDER_WORDS = (
    'changeme', 'change-me', 'change_me', 'example', 'your', 'xxx', 'placeholder',
    'dummy', 'sample', 'test', 'fake', 'todo', 'replace', 'redacted', 'none', 'null',
)
ENV_NAME = re.compile(r'^[A-Z][A-Z0-9_]*$')


def _looks_like_real_value(value: str) -> bool:
    low = value.lower()
    if any(w in low for w in PLACEHOLDER_WORDS):
        return False
    if any(c.isspace() for c in value):  # prose, not a credential
        return False
    if any(c in value for c in '{}$%<>'):  # template / format string
        return False
    if ENV_NAME.match(value):  # e.g. "DJANGO_SECRET_KEY": a variable name
        return False
    if len(set(value)) <= 2:  # "********", "aaaaaaaa"
        return False
    if re.match(r'^https?://', low) and '@' not in value:  # plain URL
        return False
    return True


def _find_matches(line: str) -> list[tuple[str, str, int, int]]:
    """(rule, severity, start, end) of each secret in the line, non-overlapping."""
    found = []
    for rule, pattern, severity in TOKEN_RULES:
        for m in pattern.finditer(line):
            found.append((rule, severity, m.start(), m.end()))
    for m in GENERIC_RULE.finditer(line):
        if _looks_like_real_value(m.group('value')):
            found.append(
                (f'Hardcoded credential in "{m.group("name")}"', Severity.HIGH,
                 m.start('value'), m.end('value'))
            )
    found.sort(key=lambda f: (f[2], -f[3]))
    kept, last_end = [], -1
    for f in found:
        if f[2] >= last_end:
            kept.append(f)
            last_end = f[3]
    return kept


def _redact(line: str, spans: list[tuple[int, int]]) -> str:
    for start, end in sorted(spans, reverse=True):
        line = line[:start] + REDACTED + line[end:]
    line = line.strip()
    return line if len(line) <= MAX_LINE_CHARS else line[:MAX_LINE_CHARS] + '…'


def check_secrets(project: ProjectFiles) -> tuple[list[FindingData], int]:
    """Returns (security findings about secrets, number of Python files scanned)."""
    py_files = project.with_suffix('.py')
    if not py_files:
        return [
            not_assessed(
                D.SECURITY,
                'hardcoded secrets in Python files',
                'no Python files were found in this directory, and only Python is supported.',
                'a scanner version that supports this project\'s languages.',
            )
        ], 0

    findings: list[FindingData] = []
    scanned = unreadable = extra = 0
    for rel in py_files:
        text = project.read_text(rel)
        if text is None:
            unreadable += 1
            continue
        scanned += 1
        for lineno, line in enumerate(text.splitlines(), start=1):
            if '# nosec' in line:
                continue
            matches = _find_matches(line)
            if not matches:
                continue
            if len(findings) >= MAX_SECRET_FINDINGS:
                extra += len(matches)
                continue
            redacted = _redact(line, [(s, e) for _, _, s, e in matches])
            for rule, severity, _, _ in matches:
                findings.append(
                    FindingData(
                        dimension=D.SECURITY,
                        status=Status.FAIL,
                        severity=severity,
                        title=f'Possible hardcoded secret: {rule}',
                        description=f'Line (secret value redacted): {redacted}',
                        file_path=rel,
                        line_number=lineno,
                        recommendation=(
                            'Remove the value from source code and rotate it, since it may '
                            'already be exposed in version-control history. Load it from an '
                            'environment variable or a secrets manager instead. If this is a '
                            'false positive, add "# nosec" to the line.'
                        ),
                    )
                )
    if extra:
        findings.append(
            FindingData(
                dimension=D.SECURITY,
                status=Status.FAIL,
                severity=Severity.HIGH,
                title=f'{extra} more possible secrets not listed',
                description=f'Only the first {MAX_SECRET_FINDINGS} matches are listed.',
                recommendation='Fix the listed matches and re-run the scan.',
            )
        )

    if not findings:
        note = f' {unreadable} file(s) could not be read.' if unreadable else ''
        if scanned == 0:  # every Python file was unreadable: we did not actually look
            return [
                not_assessed(
                    D.SECURITY,
                    'hardcoded secrets in Python files',
                    f'all {unreadable} Python file(s) were unreadable.',
                    'read access to the project files.',
                )
            ], 0
        findings.append(
            FindingData(
                dimension=D.SECURITY,
                status=Status.PASS,
                severity=Severity.INFO,
                title='No hardcoded secrets detected',
                description=(
                    f'{scanned} Python file(s) checked against {len(TOKEN_RULES) + 1} secret '
                    f'patterns. This covers hardcoded secrets only, and pattern matching can '
                    f'miss secrets.{note}'
                ),
            )
        )
    return findings, scanned



def contains_secret(text: str) -> bool:
    """True if any line looks like it holds a secret. Used by the chat indexer
    to keep such files out of the search index (and so away from the AI)."""
    return any(
        '# nosec' not in line and _find_matches(line) for line in text.splitlines()
    )
