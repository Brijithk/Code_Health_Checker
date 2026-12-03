import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { ChatPanel } from '../components/ChatPanel'
import { RepositoryPanel } from '../components/RepositoryPanel'
import { Breadcrumbs } from '../components/Layout'
import { Pill } from '../components/StatusBadge'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { formatDate, formatRatio, shortSha } from '../lib/format'
import { ROLE_LABEL } from '../lib/rubric'
import { useAsync } from '../lib/useAsync'

export function ProjectPage() {
  const { projectId = '' } = useParams()
  const project = useAsync(() => api.project(projectId), [projectId])
  const scans = useAsync(() => api.scans(projectId), [projectId])
  const [syncTick, setSyncTick] = useState(0)

  // Refresh everything that depends on the repository after a sync or setting change.
  const refreshAll = () => {
    project.reload()
    scans.reload()
    setSyncTick((t) => t + 1)
  }

  // If the project itself is inaccessible (404), show nothing else from it.
  if (project.loading && !project.data) return <Spinner label="Loading project…" />
  if (project.error && !project.data) {
    return (
      <>
        <Breadcrumbs items={[{ to: '/', label: 'Projects' }, { label: 'Project' }]} />
        <ErrorState error={project.error} onRetry={project.reload} />
        <p className="mt-4 text-center text-sm">
          <Link to="/" className="text-indigo-700 hover:underline">
            Back to projects
          </Link>
        </p>
      </>
    )
  }
  const p = project.data!

  return (
    <>
      <Breadcrumbs items={[{ to: '/', label: 'Projects' }, { label: p.name }]} />
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{p.name}</h1>
        <Pill tone="indigo">{ROLE_LABEL[p.my_role]}</Pill>
      </div>
      <p className="mt-2 max-w-3xl text-sm text-slate-600">{p.description || 'No description.'}</p>

      <dl className="mt-6 grid gap-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm sm:grid-cols-3">
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Repository</dt>
          <dd className="mt-1 break-all text-sm">
            {p.repository_url ? (
              <span className="text-slate-800">{p.repository_url}</span>
            ) : (
              <span className="text-slate-400">Not connected</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Default branch</dt>
          <dd className="mt-1 text-sm text-slate-800">{p.default_branch}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Created</dt>
          <dd className="mt-1 text-sm text-slate-800">{formatDate(p.created_at)}</dd>
        </div>
      </dl>

      <RepositoryPanel key={p.repository_url} project={p} onChanged={refreshAll} />

      <h2 className="mt-8 text-lg font-semibold">Scans</h2>
      <div className="mt-3">
        {scans.loading && <Spinner label="Loading scans…" />}
        {scans.error && <ErrorState error={scans.error} onRetry={scans.reload} />}
        {scans.data && scans.data.length === 0 && (
          <EmptyState title="No scans yet">Scan results will appear here once a scan has been run.</EmptyState>
        )}
        {scans.data && scans.data.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white shadow-sm">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Commit</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Score</th>
                  <th className="px-4 py-3">Coverage</th>
                  <th className="px-4 py-3">Scanned</th>
                  <th className="px-4 py-3">
                    <span className="sr-only">Report</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {scans.data.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs" title={s.commit_sha}>
                      {shortSha(s.commit_sha)}
                    </td>
                    <td className="px-4 py-3 capitalize">{s.status}</td>
                    <td className="px-4 py-3">{formatRatio(s.overall_score)}</td>
                    <td className="px-4 py-3">{formatRatio(s.coverage)}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-600">{formatDate(s.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link to={`/projects/${p.id}/scans/${s.id}`} className="font-medium text-indigo-700 hover:underline">
                        View report
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Scoped to this project: the backend enforces membership on index and chat. */}
      <ChatPanel
        projectId={projectId}
        role={p.my_role}
        aiEnabled={p.ai_chat_enabled}
        refreshKey={syncTick}
        onSettingsChanged={refreshAll}
      />
    </>
  )
}
