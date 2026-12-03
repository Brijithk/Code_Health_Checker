"""Scoring exactly as defined in CODE_HEALTH_RUBRIC.md.

- Dimension status = worst status among its findings, ranked
  fail > needs_attention > not_assessed > pass. Not Assessed therefore
  always outranks Pass: unknown risk is never better than a verified pass.
- Points: Pass 1.0, Needs Attention 0.5, Fail 0.0.
- Not Assessed is excluded from the score and reported via coverage.
"""
from dataclasses import dataclass

from .constants import CRITICAL_DIMENSIONS, TOTAL_WEIGHT, WEIGHTS
from .findings import FindingData, Status

WORST_FIRST = [Status.FAIL, Status.NEEDS_ATTENTION, Status.NOT_ASSESSED, Status.PASS]
POINTS = {Status.PASS: 1.0, Status.NEEDS_ATTENTION: 0.5, Status.FAIL: 0.0}


@dataclass
class Score:
    dimension_status: dict[str, str]
    assessed_score: float | None  # None when nothing could be assessed
    coverage: float
    rating: str


def dimension_statuses(findings: list[FindingData]) -> dict[str, str]:
    result = {}
    for dim in WEIGHTS:
        present = {f.status for f in findings if f.dimension == dim}
        # A dimension with no findings at all was not looked at.
        result[dim] = next((s for s in WORST_FIRST if s in present), Status.NOT_ASSESSED)
    return result


def compute_score(statuses: dict[str, str]) -> Score:
    assessed = {d: s for d, s in statuses.items() if s != Status.NOT_ASSESSED}
    assessed_weight = sum(WEIGHTS[d] for d in assessed)
    coverage = assessed_weight / TOTAL_WEIGHT
    score = (
        sum(WEIGHTS[d] * POINTS[s] for d, s in assessed.items()) / assessed_weight
        if assessed_weight
        else None
    )
    return Score(statuses, score, coverage, overall_rating(statuses, score, coverage))


def overall_rating(statuses: dict[str, str], score: float | None, coverage: float) -> str:
    if any(s == Status.FAIL and d in CRITICAL_DIMENSIONS for d, s in statuses.items()):
        return 'Unhealthy'
    if score is not None and score < 0.5:
        return 'Unhealthy'
    if score is None:
        return 'Incomplete'
    values = set(statuses.values())
    if Status.FAIL not in values and Status.NEEDS_ATTENTION not in values and score >= 0.85:
        return 'Incomplete' if coverage < 1 else 'Healthy'
    return 'At Risk'
