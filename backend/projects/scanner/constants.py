"""Rubric constants. Source of truth: CODE_HEALTH_RUBRIC.md."""
from projects.models import Finding

RUBRIC_VERSION = '1'
SCANNER_VERSION = '0.1'

D = Finding.Dimension

# (dimension, label, tier, weight). Weights sum to 20.
DIMENSIONS = [
    (D.SECURITY, 'Security', 'Critical', 3),
    (D.TEST_COVERAGE, 'Test coverage', 'High', 2),
    (D.SCALABILITY, 'Scalability', 'Critical', 3),
    (D.PERFORMANCE, 'Performance', 'High', 2),
    (D.ERROR_HANDLING, 'Error handling and reliability', 'High', 2),
    (D.PRIVACY, 'Privacy and compliance readiness', 'Critical', 3),
    (D.MAINTAINABILITY, 'Maintainability', 'Medium', 1),
    (D.DEPENDENCY_HEALTH, 'Dependency health', 'High', 2),
    (D.OBSERVABILITY, 'Observability', 'High', 2),
]

LABELS = {key: label for key, label, _, _ in DIMENSIONS}
TIERS = {key: tier for key, _, tier, _ in DIMENSIONS}
WEIGHTS = {key: weight for key, _, _, weight in DIMENSIONS}
TOTAL_WEIGHT = sum(WEIGHTS.values())
assert TOTAL_WEIGHT == 20

CRITICAL_DIMENSIONS = {key for key, tier in TIERS.items() if tier == 'Critical'}
