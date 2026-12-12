import clsx from 'clsx'
import { AlertTriangle, ChevronLeft, ChevronRight, Inbox, Loader2, X } from 'lucide-react'
import { useEffect, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { TIER_COLOR, type Tier, titleCase } from '../lib/format'

export function Card({ className, children, title, subtitle, actions, pad = true }: {
  className?: string; children: ReactNode; title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; pad?: boolean
}) {
  return (
    <section className={clsx('card animate-fade-up', className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold text-slate-100">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={clsx(pad && 'p-5')}>{children}</div>
    </section>
  )
}

type BtnVariant = 'primary' | 'secondary' | 'ghost' | 'danger'
export function Button({ variant = 'secondary', size = 'md', loading, icon, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: 'sm' | 'md'; loading?: boolean; icon?: ReactNode }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={clsx(
        'inline-flex items-center justify-center gap-2 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-50',
        size === 'sm' ? 'h-8 px-3 text-xs' : 'h-9 px-4 text-sm',
        variant === 'primary' && 'bg-gradient-to-r from-brand-500 to-violet text-white shadow-lg shadow-brand-600/25 hover:brightness-110',
        variant === 'secondary' && 'border border-line bg-ink-800/80 text-slate-200 hover:border-line-strong hover:bg-ink-700',
        variant === 'ghost' && 'text-slate-300 hover:bg-ink-800 hover:text-white',
        variant === 'danger' && 'border border-rose-500/40 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20',
        className,
      )}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  )
}

export function RiskBadge({ tier, score }: { tier?: string | null; score?: number }) {
  const t = (tier ?? 'low') as Tier
  const c = TIER_COLOR[t] ?? '#94a3b8'
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-semibold"
      style={{ color: c, background: `${c}1a`, boxShadow: `inset 0 0 0 1px ${c}40` }}>
      <span className={clsx('size-1.5 rounded-full', t === 'critical' && 'animate-pulse-ring')} style={{ background: c }} />
      {titleCase(t)}
      {score != null && <span className="font-mono opacity-80">{(score * 100).toFixed(0)}%</span>}
    </span>
  )
}

const TONES: Record<string, string> = {
  slate: 'bg-slate-500/10 text-slate-300 ring-slate-400/20',
  brand: 'bg-brand-500/10 text-brand-300 ring-brand-400/25',
  cyan: 'bg-cyan/10 text-cyan ring-cyan/25',
  violet: 'bg-violet/10 text-violet-300 ring-violet/25',
  green: 'bg-emerald-500/10 text-emerald-300 ring-emerald-400/25',
  amber: 'bg-amber-500/10 text-amber-300 ring-amber-400/25',
  rose: 'bg-rose-500/10 text-rose-300 ring-rose-400/25',
}
export function Badge({ tone = 'slate', children, className }: { tone?: keyof typeof TONES; children: ReactNode; className?: string }) {
  return <span className={clsx('inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset', TONES[tone], className)}>{children}</span>
}

export function StatusBadge({ status }: { status: string }) {
  const tone = ({ new: 'rose', open: 'rose', acknowledged: 'amber', investigating: 'amber', in_progress: 'amber', escalated: 'violet',
    resolved: 'green', closed: 'green', confirmed: 'rose', false_positive: 'slate', dismissed: 'slate' } as Record<string, keyof typeof TONES>)[status] ?? 'slate'
  return <Badge tone={tone}>{titleCase(status)}</Badge>
}

export function Kpi({ label, value, sub, icon, accent = '#6366f1', onClick }: {
  label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; accent?: string; onClick?: () => void
}) {
  return (
    <button type="button" onClick={onClick} disabled={!onClick}
      className={clsx('card group relative overflow-hidden p-4 text-left animate-fade-up', onClick && 'card-hover cursor-pointer')}>
      <div className="pointer-events-none absolute -right-8 -top-8 size-28 rounded-full opacity-25 blur-2xl" style={{ background: accent }} />
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        {icon && <span className="grid size-8 place-items-center rounded-lg" style={{ background: `${accent}1f`, color: accent }}>{icon}</span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-white">{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-400">{sub}</div>}
    </button>
  )
}

export function Loader({ label = 'Loading…', className }: { label?: string; className?: string }) {
  return (
    <div className={clsx('flex items-center justify-center gap-2 py-10 text-sm text-slate-400', className)}>
      <Loader2 className="size-4 animate-spin text-brand-400" /> {label}
    </div>
  )
}

export function Empty({ title, hint, icon }: { title: string; hint?: string; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      <span className="grid size-10 place-items-center rounded-xl bg-ink-800 text-slate-400">{icon ?? <Inbox className="size-5" />}</span>
      <p className="text-sm font-medium text-slate-300">{title}</p>
      {hint && <p className="max-w-sm text-xs text-slate-500">{hint}</p>}
    </div>
  )
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong'
  return (
    <div className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
      <AlertTriangle className="size-4 shrink-0" /> {msg}
    </div>
  )
}

export function PageHeader({ title, subtitle, actions, icon }: { title: string; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="flex items-center gap-3">
        {icon && <span className="grid size-10 place-items-center rounded-xl bg-gradient-to-br from-brand-500/25 to-violet/20 text-brand-300 ring-1 ring-brand-400/25">{icon}</span>}
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-slate-400">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Pagination({ page, pages, total, onPage }: { page: number; pages: number; total: number; onPage: (p: number) => void }) {
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-xs text-slate-400">
      <span>{total.toLocaleString('en-GB')} results</span>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft className="size-4" /></Button>
        <span>Page <b className="text-slate-200">{page}</b> of {pages}</span>
        <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight className="size-4" /></Button>
      </div>
    </div>
  )
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-ink-950/75 p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.stopPropagation()}
        className={clsx('card max-h-[90vh] w-full overflow-y-auto animate-fade-up', wide ? 'max-w-3xl' : 'max-w-lg')}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h3 className="text-sm font-semibold text-white">{title}</h3>
          <button onClick={onClose} className="rounded-md p-1 text-slate-400 hover:bg-ink-800 hover:text-white" aria-label="Close"><X className="size-4" /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink-950/60 backdrop-blur-[2px]" onMouseDown={onClose}>
      <aside onMouseDown={(e) => e.stopPropagation()} className="h-full w-full max-w-xl overflow-y-auto border-l border-line bg-ink-900 shadow-2xl animate-fade-up">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-ink-900/95 px-5 py-3.5 backdrop-blur">
          <div className="text-sm font-semibold text-white">{title}</div>
          <button onClick={onClose} className="rounded-md p-1 text-slate-400 hover:bg-ink-800 hover:text-white" aria-label="Close"><X className="size-4" /></button>
        </div>
        <div className="p-5">{children}</div>
      </aside>
    </div>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string; icon?: ReactNode }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="inline-flex rounded-xl border border-line bg-ink-900/70 p-1" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={clsx('flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition',
            value === t.id ? 'bg-gradient-to-r from-brand-500/30 to-violet/25 text-white ring-1 ring-brand-400/30' : 'text-slate-400 hover:text-slate-200')}>
          {t.icon}{t.label}
        </button>
      ))}
    </div>
  )
}

export function Select({ value, onChange, options, className, ariaLabel }: {
  value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; className?: string; ariaLabel?: string
}) {
  return (
    <select aria-label={ariaLabel} value={value} onChange={(e) => onChange(e.target.value)} className={clsx('input cursor-pointer pr-8', className)}>
      {options.map((o) => <option key={o.value} value={o.value} className="bg-ink-900">{o.label}</option>)}
    </select>
  )
}

export function RiskGauge({ score, tier, size = 132, label = 'Risk score' }: { score: number; tier: string; size?: number; label?: string }) {
  const r = size / 2 - 10
  const c = Math.PI * r
  const color = TIER_COLOR[(tier as Tier) ?? 'low'] ?? '#6366f1'
  return (
    <div className="relative" style={{ width: size, height: size / 2 + 22 }}>
      <svg width={size} height={size / 2 + 10} viewBox={`0 0 ${size} ${size / 2 + 10}`}>
        <defs>
          <linearGradient id={`g-${tier}`} x1="0" x2="1">
            <stop offset="0" stopColor="#6366f1" /><stop offset="1" stopColor={color} />
          </linearGradient>
        </defs>
        <path d={`M10 ${size / 2} A ${r} ${r} 0 0 1 ${size - 10} ${size / 2}`} fill="none" stroke="#172350" strokeWidth="10" strokeLinecap="round" />
        <path d={`M10 ${size / 2} A ${r} ${r} 0 0 1 ${size - 10} ${size / 2}`} fill="none" stroke={`url(#g-${tier})`} strokeWidth="10"
          strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - Math.min(Math.max(score, 0), 1))} style={{ transition: 'stroke-dashoffset .6s ease' }} />
      </svg>
      <div className="absolute inset-x-0 bottom-0 text-center">
        <div className="text-2xl font-semibold text-white">{(score * 100).toFixed(0)}<span className="text-sm text-slate-400">%</span></div>
        <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
      </div>
    </div>
  )
}

export function SyntheticBanner() {
  return (
    <Badge tone="amber" className="whitespace-nowrap">SYNTHETIC DEMO DATA</Badge>
  )
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-ink-950/40 px-3 py-2.5">
      <div className="label">{label}</div>
      <div className="mt-1 text-sm font-semibold text-slate-100">{value}</div>
    </div>
  )
}
