/** Scores/coverage are 0..1 in the rubric. null means not computed. */
export function formatRatio(value: number | null): string {
  return value === null ? 'Not computed' : `${Math.round(value * 100)}%`
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function shortSha(sha: string): string {
  return sha.slice(0, 7)
}
