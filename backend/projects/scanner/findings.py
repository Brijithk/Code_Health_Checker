from dataclasses import dataclass

from projects.models import Finding

from .constants import LABELS, TIERS

Status = Finding.Status
Severity = Finding.Severity

_TIER_SEVERITY = {
    'Critical': Severity.CRITICAL,
    'High': Severity.HIGH,
    'Medium': Severity.MEDIUM,
}


@dataclass
class FindingData:
    """A finding before it is saved. Mirrors the Finding model fields."""

    dimension: str
    status: str
    severity: str
    title: str
    description: str = ''
    file_path: str = ''
    line_number: int | None = None
    recommendation: str = ''


def not_assessed(dimension: str, what: str, why: str, needed: str) -> FindingData:
    """Not Assessed finding. The rubric requires what, why and what is needed."""
    return FindingData(
        dimension=dimension,
        status=Status.NOT_ASSESSED,
        severity=_TIER_SEVERITY[TIERS[dimension]],
        title=f'{LABELS[dimension]}: not assessed',
        description=f'Not checked: {what}\nWhy: {why}',
        recommendation=f'To assess: {needed}',
    )
