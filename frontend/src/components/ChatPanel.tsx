import { useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, api } from '../api/client'
import type { ChatAnswer, Citation, IndexResult, Role } from '../api/types'
import { formatDate } from '../lib/format'
import { redactSecrets } from '../lib/redact'
import { useAsync } from '../lib/useAsync'
import { Markdown } from './Markdown'

interface Turn {
  id: number
  question: string
  answer?: ChatAnswer
  error?: string
}

/** Renders the answer as Markdown; each [S1] marker becomes a clickable source reference. */
function AnswerText({ text, citations, onOpen }: { text: string; citations: Citation[]; onOpen: (id: string) => void }) {
  const known = new Set(citations.map((c) => c.id))
  return (
    <Markdown
      text={redactSecrets(text)}
      renderCitation={(id, key) =>
        known.has(id) ? (
          <button key={key} onClick={() => onOpen(id)} className="mx-0.5 rounded bg-indigo-100 px-1.5 text-xs font-semibold text-indigo-800 hover:bg-indigo-200">
            {id}
          </button>
        ) : null
      }
    />
  )
}

function AnswerCard({ turn }: { turn: Turn }) {
  const [open, setOpen] = useState<string | null>(null)
  const a = turn.answer
  return (
    <div className="space-y-2">
      <div className="ml-auto max-w-[85%] rounded-lg bg-indigo-600 px-3 py-2 text-sm text-white">{turn.question}</div>
      {turn.error && (
        <div role="alert" className="max-w-[85%] rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{turn.error}</div>
      )}
      {a && (
        <div className={`max-w-[95%] rounded-lg border px-3 py-3 ${a.sufficient_evidence ? 'border-slate-200 bg-white' : 'border-amber-300 border-dashed bg-amber-50'}`}>
          {!a.sufficient_evidence && <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-amber-800">Insufficient evidence</p>}
          <AnswerText text={a.answer} citations={a.citations} onOpen={(id) => setOpen(open === id ? null : id)} />
          {a.citations.length > 0 && (
            <div className="mt-3 border-t border-slate-100 pt-2">
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Sources (click to view)</p>
              <ul className="space-y-1">
                {a.citations.map((c) => (
                  <li key={c.id}>
                    <button onClick={() => setOpen(open === c.id ? null : c.id)} className="text-left font-mono text-xs text-indigo-700 hover:underline">
                      [{c.id}] {c.file_path}:{c.line_start}-{c.line_end}
                    </button>
                    {open === c.id && (
                      <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">{c.snippet}</pre>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="mt-2 text-xs text-slate-400">
            {a.retrieval.chunks_sent} snippet(s) sent to the AI · {a.retrieval.method}
            {a.removed_invalid_citations > 0 && ` · ${a.removed_invalid_citations} unverifiable citation(s) removed`}
          </p>
        </div>
      )}
    </div>
  )
}

interface ChatPanelProps {
  projectId: string
  role: Role
  aiEnabled: boolean
  refreshKey: number // bumped after a sync so the index status reloads
  onSettingsChanged: () => void
}

export function ChatPanel({ projectId, role, aiEnabled, refreshKey, onSettingsChanged }: ChatPanelProps) {
  const status = useAsync(() => api.indexStatus(projectId), [projectId, refreshKey])
  const [togglingAi, setTogglingAi] = useState(false)
  const [aiError, setAiError] = useState<string | null>(null)
  const [indexing, setIndexing] = useState(false)
  const [indexResult, setIndexResult] = useState<IndexResult | null>(null)
  const [indexError, setIndexError] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)

  // UI hint only: the backend enforces who may index.
  const canIndex = role === 'OWNER' || role === 'MAINTAINER'
  const indexed = (status.data?.chunk_count ?? 0) > 0

  async function runIndex() {
    setIndexing(true)
    setIndexError(null)
    try {
      setIndexResult(await api.indexProject(projectId))
      status.reload()
    } catch (e) {
      setIndexError(e instanceof ApiError ? e.message : 'Indexing failed.')
    } finally {
      setIndexing(false)
    }
  }

  async function ask(e: FormEvent) {
    e.preventDefault()
    const q = question.trim()
    if (!q || asking) return
    const id = Date.now()
    setAsking(true)
    setQuestion('')
    setTurns((t) => [...t, { id, question: q }])
    try {
      const answer = await api.chat(projectId, q)
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer } : x)))
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Something went wrong.'
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: msg } : x)))
    } finally {
      setAsking(false)
    }
  }

  async function setAi(enabled: boolean) {
    if (enabled && !window.confirm(
      'Enable AI chat? Short snippets of this project\'s code will be sent to the company AI service to answer questions. ' +
      'Files that look like they contain secrets are never sent.',
    )) return
    setTogglingAi(true)
    setAiError(null)
    try {
      await api.setAiChat(projectId, enabled)
      onSettingsChanged()
    } catch (e) {
      setAiError(e instanceof ApiError ? e.message : 'Could not change the setting.')
    } finally {
      setTogglingAi(false)
    }
  }

  // Backend blocks chat while disabled; this is just the matching UI state.
  if (!aiEnabled) {
    return (
      <section className="mt-8">
        <h2 className="text-lg font-semibold">Ask about this code</h2>
        <div className="mt-3 rounded-lg border border-dashed border-slate-300 bg-white p-5 text-sm text-slate-700">
          <p className="font-medium">AI chat is turned off for this project.</p>
          <p className="mt-1 text-xs text-slate-500">
            Enabling it lets members ask questions about the code. Relevant snippets are sent to the company AI service.
          </p>
          {role === 'OWNER' ? (
            <button
              onClick={() => setAi(true)}
              disabled={togglingAi}
              className="mt-3 rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {togglingAi ? 'Enabling…' : 'Enable AI chat'}
            </button>
          ) : (
            <p className="mt-3 text-xs text-slate-500">Ask a project owner to enable it.</p>
          )}
          {aiError && <p role="alert" className="mt-2 text-sm text-red-700">{aiError}</p>}
        </div>
      </section>
    )
  }

  return (
    <section className="mt-8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Ask about this code</h2>
        {role === 'OWNER' && (
          <button onClick={() => setAi(false)} disabled={togglingAi} className="text-xs text-slate-500 underline hover:text-slate-700">
            Turn off AI chat
          </button>
        )}
      </div>
      {aiError && <p role="alert" className="mt-1 text-sm text-red-700">{aiError}</p>}
      <p className="mt-1 text-xs text-slate-500">
        Uses keyword search (not semantic search) over this project's indexed code. Only a few relevant snippets are sent to
        the company AI service. Files that look like they hold secrets are never indexed.
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm shadow-sm">
        {status.loading && <span className="text-slate-500">Checking index…</span>}
        {status.error && <span className="text-red-700">{status.error.message}</span>}
        {status.data && (
          <span className="text-slate-700">
            {indexed
              ? `Indexed: ${status.data.chunk_count} chunks${status.data.indexed_at ? `, ${formatDate(status.data.indexed_at)}` : ''}`
              : status.data.configured
                ? 'Not indexed yet.'
                : 'No code directory is configured for this project (an administrator must set one).'}
          </span>
        )}
        {canIndex && status.data?.configured && (
          <button onClick={runIndex} disabled={indexing} className="ml-auto rounded-md border border-slate-300 px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60">
            {indexing ? 'Indexing…' : indexed ? 'Re-index code' : 'Index code'}
          </button>
        )}
      </div>
      {!canIndex && !indexed && status.data?.configured && (
        <p className="mt-2 text-xs text-slate-500">A maintainer or owner needs to index this project before you can ask questions.</p>
      )}
      {indexError && <p role="alert" className="mt-2 text-sm text-red-700">{indexError}</p>}
      {indexResult && (
        <div className="mt-2 rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-700">
          Indexed {indexResult.files_indexed} files ({indexResult.chunks} chunks). Skipped {indexResult.skipped_count} sensitive or unreadable file(s).
          {indexResult.skipped.length > 0 && (
            <details className="mt-1">
              <summary className="cursor-pointer">Show skipped files</summary>
              <ul className="mt-1 font-mono">
                {indexResult.skipped.map((s) => (
                  <li key={s.file_path}>{s.file_path}: {s.reason}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      <div className="mt-4 space-y-4">
        {turns.length === 0 && indexed && (
          <p className="text-sm text-slate-500">Try: "How is the invoice total calculated?" Name specific functions or terms for best results.</p>
        )}
        {turns.map((t) => (
          <AnswerCard key={t.id} turn={t} />
        ))}
        {asking && <p role="status" className="text-sm text-slate-500">Searching the code and asking the AI…</p>}
      </div>

      <form onSubmit={ask} className="mt-4 flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={500}
          disabled={!indexed || asking}
          placeholder={indexed ? 'Ask a question about this code…' : 'Index the code to start asking questions'}
          aria-label="Question about this project's code"
          className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/30 disabled:bg-slate-100"
        />
        <button type="submit" disabled={!indexed || asking || !question.trim()} className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60">
          Ask
        </button>
      </form>
    </section>
  )
}
