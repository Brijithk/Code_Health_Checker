"""Test-presence check (Test coverage dimension).

Only checks that automated tests EXIST. It does not run them and does not
measure coverage, so it can prove the dimension fails but never that it passes.
"""
import re
from pathlib import PurePosixPath

from .constants import D
from .files import ProjectFiles
from .findings import FindingData, Severity, Status, not_assessed

JS_TEST = re.compile(r'\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$')
PY_TEST_NAME = re.compile(r'^(test_.+|.+_test)\.py$')
PY_TEST_CONTENT = re.compile(r'^\s*(?:async\s+)?def test|^\s*class Test|import unittest|from unittest', re.M)


def find_test_files(project: ProjectFiles) -> list[str]:
    found = []
    for rel in project.files:
        name = PurePosixPath(rel).name
        if JS_TEST.search(name):
            found.append(rel)
        elif PY_TEST_NAME.match(name):
            text = project.read_text(rel)
            # A file named test_x.py with no test functions is not a test.
            if text is not None and PY_TEST_CONTENT.search(text):
                found.append(rel)
    return found


def check_tests(project: ProjectFiles) -> list[FindingData]:
    tests = find_test_files(project)
    if not tests:
        return [
            FindingData(
                dimension=D.TEST_COVERAGE,
                status=Status.FAIL,
                severity=Severity.HIGH,
                title='No automated tests found',
                description=(
                    'No Python (test_*.py, *_test.py) or JavaScript/TypeScript '
                    '(*.test.*, *.spec.*) test files containing tests were found.'
                ),
                recommendation=(
                    'Add automated tests, starting with critical paths such as authentication, '
                    'permissions and core business logic, and run them in CI.'
                ),
            )
        ]
    sample = ', '.join(tests[:3]) + (' …' if len(tests) > 3 else '')
    return [
        FindingData(
            dimension=D.TEST_COVERAGE,
            status=Status.PASS,
            severity=Severity.INFO,
            title=f'Automated tests exist ({len(tests)} file(s))',
            description=f'Found: {sample}. Presence only: the tests were not run.',
            file_path=tests[0],
        ),
        # Existence is not coverage. Keeps the dimension from reading as Pass.
        not_assessed(
            D.TEST_COVERAGE,
            'test coverage percentage, whether tests pass, test quality, and CI enforcement',
            'this scanner version only detects that test files exist and never runs them.',
            'a coverage report (for example coverage.py output) and CI test results.',
        ),
    ]
