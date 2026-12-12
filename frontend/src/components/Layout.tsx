import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import {
  Bell, BrainCircuit, FlaskConical, LayoutDashboard, LogOut, Menu, Network, Receipt, Search, Settings, ShieldAlert, UserSearch, X,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { SyntheticBanner } from './ui'

const NAV = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/transactions', label: 'Transactions', icon: Receipt },
  { to: '/network', label: 'Network Explorer', icon: Network },
  { to: '/rings', label: 'Fraud Rings', icon: ShieldAlert },
  { to: '/accounts', label: 'Account Risk', icon: UserSearch },
  { to: '/explain', label: 'Explainability', icon: BrainCircuit },
  { to: '/models', label: 'Model Lab', icon: FlaskConical },
  { to: '/alerts', label: 'Alerts & Cases', icon: Bell },
  { to: '/settings', label: 'Settings & System', icon: Settings },
]

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" className="size-8" />
      {!compact && (
        <div className="leading-tight">
          <div className="text-[15px] font-semibold tracking-tight text-white">FraudNet <span className="gradient-text">AI</span></div>
          <div className="text-[10px] text-slate-500">Graph fraud intelligence</div>
        </div>
      )}
    </div>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const alerts = useQuery({ queryKey: ['alert-stats'], queryFn: () => api.get<{ by_status: Record<string, number> }>('/api/alerts/stats'), refetchInterval: 30000 })
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<{ engine_ready: boolean; database: boolean }>('/api/health'), refetchInterval: 15000 })
  const openAlerts = alerts.data ? (alerts.data.by_status.new ?? 0) + (alerts.data.by_status.acknowledged ?? 0) + (alerts.data.by_status.escalated ?? 0) : 0

  const search = (e: FormEvent) => {
    e.preventDefault()
    const v = q.trim().toUpperCase()
    if (!v) return
    nav(v.startsWith('RING') || v.startsWith('WATCH') ? `/rings/${v}` : v.startsWith('TX') ? `/transactions?q=${v}` : `/accounts/${v}`)
    setQ('')
  }

  const sidebar = (
    <nav className="flex h-full flex-col gap-1 p-3">
      <div className="px-2 pb-5 pt-2"><Logo /></div>
      {NAV.map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to} onClick={() => setOpen(false)}
          className={({ isActive }) => clsx('group flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition',
            isActive ? 'bg-gradient-to-r from-brand-500/25 via-brand-500/10 to-transparent text-white ring-1 ring-brand-400/25' : 'text-slate-400 hover:bg-ink-800 hover:text-slate-100')}>
          <Icon className="size-4" />
          <span className="flex-1">{label}</span>
          {to === '/alerts' && openAlerts > 0 && <span className="rounded-full bg-rose-500/20 px-1.5 text-[10px] font-semibold text-rose-300">{openAlerts}</span>}
        </NavLink>
      ))}
      <div className="mt-auto rounded-xl border border-line bg-ink-900/60 p-3 text-[11px] text-slate-400">
        <div className="flex items-center gap-2">
          <span className={clsx('size-2 rounded-full', health.data?.engine_ready ? 'bg-emerald-400' : 'bg-amber-400 animate-pulse')} />
          {health.data?.engine_ready ? 'Scoring engine online' : 'Engine loading…'}
        </div>
        <div className="mt-1 text-slate-500">Near-real-time micro-batch scoring</div>
      </div>
    </nav>
  )

  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r border-line bg-ink-950/60 backdrop-blur lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-50 bg-ink-950/70 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="h-full w-64 border-r border-line bg-ink-950" onClick={(e) => e.stopPropagation()}>{sidebar}</aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-ink-950/70 px-4 backdrop-blur lg:px-6">
          <button className="rounded-lg p-1.5 text-slate-300 hover:bg-ink-800 lg:hidden" onClick={() => setOpen(!open)} aria-label="Toggle navigation">
            {open ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
          <form onSubmit={search} className="relative w-full max-w-md">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
            <input value={q} onChange={(e) => setQ(e.target.value)} className="input pl-9" placeholder="Jump to account, ring or transaction ID (e.g. ACC-000123, RING-001)" aria-label="Search" />
          </form>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden sm:inline-flex"><SyntheticBanner /></span>
            <div className="hidden text-right sm:block">
              <div className="text-xs font-medium text-slate-200">{user?.full_name}</div>
              <div className="text-[10px] uppercase tracking-wider text-brand-300">{user?.role}</div>
            </div>
            <div className="grid size-8 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-violet text-xs font-semibold text-white">
              {user?.full_name?.split(' ').map((p) => p[0]).join('').slice(0, 2)}
            </div>
            <button onClick={logout} className="rounded-lg p-1.5 text-slate-400 hover:bg-ink-800 hover:text-white" title="Sign out" aria-label="Sign out"><LogOut className="size-4" /></button>
          </div>
        </header>
        <main className="min-w-0 flex-1 overflow-y-auto px-4 py-6 lg:px-8"><Outlet /></main>
      </div>
    </div>
  )
}
