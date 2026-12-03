// Shapes mirror backend/projects/serializers.py exactly.

export type Role = 'OWNER' | 'MAINTAINER' | 'VIEWER'

export interface Project {
  id: number
  name: string
  description: string
  repository_url: string
  default_branch: string
  created_at: string
  my_role: Role
  ai_chat_enabled: boolean
  last_synced_at: string | null
  last_synced_sha: string
  last_sync_error: string
}

export type ScanStatus = 'queued' | 'running' | 'complete' | 'failed'

export interface Scan {
  id: number
  commit_sha: string
  rubric_version: string
  status: ScanStatus
  /** null until the scan completes. null means "not computed", not zero. */
  overall_score: number | null
  coverage: number | null
  created_at: string
}

export type Dimension =
  | 'security'
  | 'test_coverage'
  | 'scalability'
  | 'performance'
  | 'error_handling'
  | 'privacy'
  | 'maintainability'
  | 'dependency_health'
  | 'observability'

// The four statuses from CODE_HEALTH_RUBRIC.md.
export type FindingStatus = 'pass' | 'needs_attention' | 'fail' | 'not_assessed'

export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

export interface Finding {
  id: number
  dimension: Dimension
  status: FindingStatus
  severity: Severity
  title: string
  description: string
  file_path: string
  line_number: number | null
  recommendation: string
}

export interface IndexStatus {
  indexed_at: string | null
  chunk_count: number
  configured: boolean
}

export interface IndexResult {
  files_indexed: number
  chunks: number
  skipped: { file_path: string; reason: string }[]
  skipped_count: number
}

export interface Citation {
  id: string
  file_path: string
  line_start: number
  line_end: number
  snippet: string
}

export interface ChatAnswer {
  answer: string
  sufficient_evidence: boolean
  citations: Citation[]
  removed_invalid_citations: number
  retrieval: { method: string; chunks_sent: number }
}

export interface SyncResult {
  commit_sha: string
  branch: string
  scan_id: number
  files_indexed: number
  chunks: number
  skipped_count: number
}
