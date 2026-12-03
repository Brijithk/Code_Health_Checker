import type { FindingStatus } from '../api/types'
import { STATUS_LABEL } from '../lib/rubric'

// Each status differs in colour, icon AND text, so none relies on colour alone.
// Not Assessed is deliberately grey/dashed with a "?" so it can't pass for Pass.
const STYLE: Record<FindingStatus, { cls: string; icon: string }> = {
  pass: { cls: 'bg-emerald-50 text-emerald-800 ring-emerald-600/30', icon: '✓' },
  needs_attention: { cls: 'bg-amber-50 text-amber-800 ring-amber-600/30', icon: '!' },
  fail: { cls: 'bg-red-50 text-red-800 ring-red-600/30', icon: '✕' },
  not_assessed: { cls: 'bg-slate-100 text-slate-600 ring-slate-400/60 ring-dashed border border-dashed border-slate-400', icon: '?' },
}

export function StatusBadge({ status }: { status: FindingStatus }) {
  const s = STYLE[status]
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${s.cls}`}>
      <span aria-hidden="true">{s.icon}</span>
      {STATUS_LABEL[status]}
    </span>
  )
}

export function Pill({ children, tone = 'slate' }: { children: React.ReactNode; tone?: 'slate' | 'indigo' | 'red' | 'amber' }) {
  const tones = {
    slate: 'bg-slate-100 text-slate-700',
    indigo: 'bg-indigo-50 text-indigo-700',
    red: 'bg-red-50 text-red-700',
    amber: 'bg-amber-50 text-amber-800',
  }
  return <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>
}
