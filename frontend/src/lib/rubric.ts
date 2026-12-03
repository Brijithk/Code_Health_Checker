import type { Dimension, FindingStatus, Role, Severity } from '../api/types'

// Order, names and tiers follow CODE_HEALTH_RUBRIC.md.
export const DIMENSIONS: { key: Dimension; label: string; tier: 'Critical' | 'High' | 'Medium'; weight: number }[] = [
  { key: 'security', label: 'Security', tier: 'Critical', weight: 3 },
  { key: 'test_coverage', label: 'Test coverage', tier: 'High', weight: 2 },
  { key: 'scalability', label: 'Scalability', tier: 'Critical', weight: 3 },
  { key: 'performance', label: 'Performance', tier: 'High', weight: 2 },
  { key: 'error_handling', label: 'Error handling and reliability', tier: 'High', weight: 2 },
  { key: 'privacy', label: 'Privacy and compliance readiness', tier: 'Critical', weight: 3 },
  { key: 'maintainability', label: 'Maintainability', tier: 'Medium', weight: 1 },
  { key: 'dependency_health', label: 'Dependency health', tier: 'High', weight: 2 },
  { key: 'observability', label: 'Observability', tier: 'High', weight: 2 },
]

// Worst first. not_assessed sits ABOVE pass on purpose: unknown risk is
// never better than a verified pass.
export const STATUS_ORDER: FindingStatus[] = ['fail', 'needs_attention', 'not_assessed', 'pass']

export const STATUS_LABEL: Record<FindingStatus, string> = {
  pass: 'Pass',
  needs_attention: 'Needs Attention',
  fail: 'Fail',
  not_assessed: 'Not Assessed',
}

export const SEVERITY_LABEL: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  info: 'Info',
}

export const ROLE_LABEL: Record<Role, string> = {
  OWNER: 'Owner',
  MAINTAINER: 'Maintainer',
  VIEWER: 'Viewer',
}

/** Worst status among the given ones, or null if there are none. */
export function worstStatus(statuses: FindingStatus[]): FindingStatus | null {
  for (const s of STATUS_ORDER) if (statuses.includes(s)) return s
  return null
}
