import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, api } from '../api/client'
import type { Project, SyncResult } from '../api/types'
import { formatDate, shortSha } from '../lib/format'

/**
 * GitHub repository card. The role checks below only decide which controls are
 * shown; the backend enforces them (Owner sets the URL, Owner/Maintainer sync).
 */
export function RepositoryPanel({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const isOwner = project.my_role === 'OWNER'
  const canSync = isOwner || project.my_role === 'MAINTAINER'

  const [url, setUrl] = useState(project.repository_url)
  const [saving, setSaving] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<SyncResult | null>(null)

  const dirty = url.trim() !== project.repository_url

  async function save(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    setResult(null)
    try {
      const updated = await api.setRepository(String(project.id), url.trim())
      setUrl(updated.repository_url)
      onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the repository.')
    } finally {
      setSaving(false)
    }
  }

  async function sync() {
    setSyncing(true)
    setError(null)
    setResult(null)
    try {
      setResult(await api.syncProject(String(project.id)))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sync failed.')
    } finally {
      setSyncing(false)
      onChanged() // refresh scans, sync status and the chat index either way
    }
  }

  return (
    <section className="mt-6 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-semibold">GitHub repository</h2>
      <p className="mt-1 text-xs text-slate-500">
        Public GitHub repositories only. Private repositories are not supported yet.
      </p>

      {isOwner ? (
        <form onSubmit={save} className="mt-3 flex flex-col gap-2 sm:flex-row">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://github.com/owner/repo"
            aria-label="GitHub repository URL"
            maxLength={200}
            disabled={saving || syncing}
            className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/30 disabled:bg-slate-100"
          />
          <button
            type="submit"
            disabled={!dirty || saving || syncing}
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {saving ? 'Saving…' : 'Save'}
          </button>
        </form>
      ) : (
        <p className="mt-3 break-all text-sm">
          {project.repository_url || <span className="text-slate-400">No repository connected. An owner can add one.</span>}
        </p>
      )}
      {isOwner && dirty && project.repository_url && (
        <p className="mt-1 text-xs text-amber-700">
          Saving a different repository discards the current clone and chat index. Scan history is kept.
        </p>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        {canSync && (
          <button
            onClick={sync}
            disabled={!project.repository_url || dirty || syncing || saving}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {syncing ? 'Fetching, scanning, indexing…' : 'Fetch, scan & index'}
          </button>
        )}
        <p className="text-sm text-slate-600">
          {project.last_synced_at ? (
            <>
              Last synced {formatDate(project.last_synced_at)} at commit{' '}
              <span className="font-mono" title={project.last_synced_sha}>{shortSha(project.last_synced_sha)}</span>
            </>
          ) : (
            'Not synced yet.'
          )}
        </p>
      </div>

      {syncing && <p role="status" className="mt-2 text-xs text-slate-500">This can take up to a minute for larger repositories.</p>}
      {error && (
        <p role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
      )}
      {!error && !result && project.last_sync_error && (
        <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          Last sync failed: {project.last_sync_error} The previous scan and index are unchanged.
        </p>
      )}
      {result && (
        <p role="status" className="mt-3 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          Synced commit <span className="font-mono">{shortSha(result.commit_sha)}</span> ({result.branch || 'default branch'}).
          Indexed {result.files_indexed} files; {result.skipped_count} skipped as sensitive or unreadable.{' '}
          <Link to={`/projects/${project.id}/scans/${result.scan_id}`} className="font-medium underline">
            View scan report
          </Link>
        </p>
      )}
    </section>
  )
}
