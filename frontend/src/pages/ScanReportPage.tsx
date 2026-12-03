import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Finding, FindingStatus } from '../api/types'
import { Breadcrumbs } from '../components/Layout'
import { Pill, StatusBadge } from '../components/StatusBadge'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { formatDate, formatRatio, shortSha } from '../lib/format'
import { DIMENSIONS, SEVERITY_LABEL, STATUS_LABEL, STATUS_ORDER, worstStatus } from '../lib/rubric'
import { useAsync } from '../lib/useAsync'

const CRITICAL_DIMENSIONS = DIMENSIONS.filter((d) => d.tier === 'Critical').map((d) => d.key)

export function ScanReportPage() {
  const { projectId = '', scanId = '' } = useParams()
  const project = useAsync(() => api.project(projectId), [projectId])
  // The backend has no single-scan endpoint; the scan list carries score,
  // coverage and status, so the scan is looked up there.
  const scans = useAsync(() => api.scans(projectId), [projectId])
  const findings = useAsync(() => api.findings(projectId, scanId), [projectId, scanId])

  if (project.loading || scans.loading || findings.loading) return <Spinner label="Loading report…" />

  const err = project.error ?? findings.error ?? scans.error
  if (err) {
    return (
      <>
        <Breadcrumbs items={[{ to: '/', label: 'Projects' }, { label: 'Scan report' }]} />
        <ErrorState
          error={err}
          onRetry={() => {
            project.reload()
            scans.reload()
            findings.reload()
          }}
        />
        <p className="mt-4 text-center text-sm">
          <Link to="/" className="text-indigo-700 hover:underline">
            Back to projects
          </Link>
        </p>
      </>
    )
  }

  const scan = scans.data!.find((s) => String(s.id) === scanId)
  const all = findings.data!
  const counts = Object.fromEntries(STATUS_ORDER.map((s) => [s, 0])) as Record<FindingStatus, number>
  for (const f of all) counts[f.status]++

  // Critical dimensions that are Not Assessed (or have no data) must be flagged.
  const unknownCritical = DIMENSIONS.filter((d) => CRITICAL_DIMENSIONS.includes(d.key)).filter((d) => {
    const fs = all.filter((f) => f.dimension === d.key)
    return fs.length === 0 || fs.some((f) => f.status === 'not_assessed')
  })

  return (
    <>
      <Breadcrumbs
        items={[
          { to: '/', label: 'Projects' },
          { to: `/projects/${projectId}`, label: project.data!.name },
          { label: `Scan #${scanId}` },
        ]}
      />
      <h1 className="text-2xl font-semibold">Scan report</h1>

      {scan ? (
        <>
          <p className="mt-1 text-sm text-slate-500">
            Commit <span className="font-mono" title={scan.commit_sha}>{shortSha(scan.commit_sha)}</span> · scanned{' '}
            {formatDate(scan.created_at)} · rubric v{scan.rubric_version}
          </p>
          <div className="mt-6 grid gap-4 sm:grid-cols-3">
            <Stat label="Overall score" value={formatRatio(scan.overall_score)} hint="Of the dimensions that could be assessed" />
            <Stat label="Coverage" value={formatRatio(scan.coverage)} hint="Share of rubric weight actually assessed" />
            <Stat label="Scan status" value={scan.status} capitalize />
          </div>
          {scan.coverage !== null && scan.coverage < 1 && (
            <p className="mt-3 rounded-md border border-slate-300 bg-slate-100 px-3 py-2 text-sm text-slate-700">
              Coverage is below 100%. A high score here does not mean the whole project is healthy.
            </p>
          )}
        </>
      ) : (
        <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Scan summary (score, coverage, status) is unavailable for this scan. Findings are shown below.
        </p>
      )}

      {unknownCritical.length > 0 && (
        <div role="alert" className="mt-4 rounded-md border border-slate-400 border-dashed bg-slate-100 px-4 py-3 text-sm text-slate-800">
          <strong>Unknown risk in critical areas:</strong> {unknownCritical.map((d) => d.label).join(', ')}{' '}
          {unknownCritical.length === 1 ? 'was' : 'were'} not fully assessed. This is not a pass.
        </div>
      )}

      <div className="mt-6 flex flex-wrap gap-2" aria-label="Findings by status">
        {STATUS_ORDER.map((s) => (
          <span key={s} className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm">
            <StatusBadge status={s} />
            <span className="font-semibold">{counts[s]}</span>
          </span>
        ))}
      </div>

      {all.length === 0 && (
        <div className="mt-6">
          <EmptyState title="No findings recorded for this scan">
            An empty report is not evidence of health. It means nothing was recorded.
          </EmptyState>
        </div>
      )}

      <div className="mt-6 space-y-4">
        {DIMENSIONS.map((d) => {
          const fs = all.filter((f) => f.dimension === d.key)
          const worst = worstStatus(fs.map((f) => f.status))
          return (
            <section key={d.key} className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
              <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-5 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-semibold">{d.label}</h2>
                  <Pill tone={d.tier === 'Critical' ? 'red' : d.tier === 'High' ? 'amber' : 'slate'}>
                    {d.tier} · weight {d.weight}
                  </Pill>
                </div>
                {worst ? (
                  <StatusBadge status={worst} />
                ) : (
                  <span className="rounded-full border border-dashed border-slate-400 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-600">
                    ? No data
                  </span>
                )}
              </header>
              {fs.length === 0 ? (
                <p className="px-5 py-4 text-sm text-slate-500">No findings recorded for this dimension. This is not a pass.</p>
              ) : (
                <ul className="divide-y divide-slate-100">
                  {fs.map((f) => (
                    <FindingRow key={f.id} f={f} />
                  ))}
                </ul>
              )}
            </section>
          )
        })}
      </div>
    </>
  )
}

function Stat({ label, value, hint, capitalize }: { label: string; value: string; hint?: string; capitalize?: boolean }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-semibold ${capitalize ? 'capitalize' : ''}`}>{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

function FindingRow({ f }: { f: Finding }) {
  const notAssessed = f.status === 'not_assessed'
  return (
    <li className={`px-5 py-4 ${notAssessed ? 'bg-slate-50' : ''}`}>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={f.status} />
        <Pill tone={f.severity === 'critical' ? 'red' : f.severity === 'high' ? 'amber' : 'slate'}>
          Severity: {SEVERITY_LABEL[f.severity]}
        </Pill>
        <h3 className="font-medium text-slate-900">{f.title}</h3>
      </div>
      {f.description && <p className="mt-2 whitespace-pre-line text-sm text-slate-700">{f.description}</p>}
      {f.file_path && (
        <p className="mt-2 break-all font-mono text-xs text-slate-600">
          {f.file_path}
          {f.line_number !== null && `:${f.line_number}`}
        </p>
      )}
      {f.recommendation && (
        <div className="mt-2 rounded-md bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
          <span className="font-semibold">{notAssessed ? 'To assess: ' : 'Recommendation: '}</span>
          {f.recommendation}
        </div>
      )}
      {notAssessed && !f.recommendation && (
        <p className="mt-2 text-xs text-slate-500">{STATUS_LABEL.not_assessed}: this area could not be checked.</p>
      )}
    </li>
  )
}
