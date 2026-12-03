import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Pill } from '../components/StatusBadge'
import { EmptyState, ErrorState, Spinner } from '../components/States'
import { ROLE_LABEL } from '../lib/rubric'
import { useAsync } from '../lib/useAsync'

export function DashboardPage() {
  const { data, error, loading, reload } = useAsync(() => api.projects(), [])

  return (
    <>
      <h1 className="text-2xl font-semibold">Projects</h1>
      <p className="mt-1 text-sm text-slate-500">Projects you are a member of.</p>

      <div className="mt-6">
        {loading && <Spinner label="Loading projects…" />}
        {error && <ErrorState error={error} onRetry={reload} />}
        {data && data.length === 0 && (
          <EmptyState title="No projects yet">
            You are not a member of any project. Ask a project owner to add you.
          </EmptyState>
        )}
        {data && data.length > 0 && (
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.map((p) => (
              <li key={p.id}>
                <Link
                  to={`/projects/${p.id}`}
                  className="flex h-full flex-col rounded-lg border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300 hover:shadow"
                >
                  <div className="flex items-start justify-between gap-3">
                    <h2 className="font-semibold text-slate-900">{p.name}</h2>
                    <Pill tone="indigo">{ROLE_LABEL[p.my_role]}</Pill>
                  </div>
                  <p className="mt-2 line-clamp-3 text-sm text-slate-600">
                    {p.description || <span className="italic text-slate-400">No description</span>}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  )
}
