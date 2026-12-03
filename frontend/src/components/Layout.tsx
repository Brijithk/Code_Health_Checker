import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav className="flex h-full flex-col gap-1 p-4" aria-label="Main">
      <Link to="/" onClick={onNavigate} className="mb-6 flex items-center gap-2 px-2 text-white">
        <span className="flex h-8 w-8 items-center justify-center rounded-md bg-indigo-500 font-bold">C</span>
        <span className="text-sm font-semibold leading-tight">Code Health<br />Checker</span>
      </Link>
      <NavLink
        to="/"
        end={false}
        onClick={onNavigate}
        className={({ isActive }) =>
          `rounded-md px-3 py-2 text-sm font-medium ${isActive ? 'bg-slate-800 text-white' : 'text-slate-300 hover:bg-slate-800/60 hover:text-white'}`
        }
      >
        Projects
      </NavLink>
    </nav>
  )
}

export function Layout() {
  const { logout } = useAuth()
  const [open, setOpen] = useState(false)

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[16rem_1fr]">
      {/* Desktop sidebar */}
      <aside className="hidden bg-slate-900 lg:block">
        <div className="sticky top-0 h-screen"><Sidebar /></div>
      </aside>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 bg-slate-900"><Sidebar onNavigate={() => setOpen(false)} /></aside>
        </div>
      )}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
          <button
            className="rounded-md p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
            aria-label="Open navigation"
            onClick={() => setOpen(true)}
          >
            ☰
          </button>
          <span className="hidden text-sm font-medium text-slate-500 lg:block">Code health overview</span>
          <button onClick={logout} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
            Sign out
          </button>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export function Breadcrumbs({ items }: { items: { to?: string; label: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-4 flex flex-wrap items-center gap-1.5 text-sm text-slate-500">
      {items.map((it, i) => (
        <span key={i} className="flex items-center gap-1.5">
          {i > 0 && <span aria-hidden="true">/</span>}
          {it.to ? <Link to={it.to} className="hover:text-indigo-700 hover:underline">{it.label}</Link> : <span className="text-slate-800">{it.label}</span>}
        </span>
      ))}
    </nav>
  )
}
