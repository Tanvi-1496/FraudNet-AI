import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing, Briefcase, Download, FolderPlus, MessageSquarePlus, Search } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartTooltip } from '../components/charts'
import { Badge, Button, Card, Drawer, Empty, ErrorBox, Kpi, Loader, Modal, PageHeader, Pagination, RiskBadge, Select, StatusBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { TIER_COLOR, fmtDate, fmtInt, titleCase } from '../lib/format'

interface Alert { id: number; created_at: string; alert_type: string; severity: string; title: string; description: string; risk_score: number
  transaction_id: string | null; account_id: string | null; ring_id: string | null; status: string; assigned_to: number | null; source: string }
interface Page<T> { items: T[]; total: number; page: number; pages: number }
interface Case { id: number; title: string; description: string; status: string; priority: string; account_id: string | null; ring_id: string | null
  alert_id: number | null; resolution: string | null; created_by: string | null; assignee: string | null; created_at: string; updated_at: string
  notes?: { id: number; body: string; author: string | null; created_at: string }[] }
interface AlertStats { by_status: Record<string, number>; open_by_severity: Record<string, number>; by_type: Record<string, number>; daily: { date: string; alerts: number }[] }

const ALERT_STATUSES = ['new', 'acknowledged', 'escalated', 'resolved', 'false_positive']
const opt = (xs: string[], all: string) => [{ value: '', label: all }, ...xs.map((x) => ({ value: x, label: titleCase(x) }))]

export function CaseForm({ defaults, onDone }: { defaults: { title: string; account_id?: string; ring_id?: string; alert_id?: number; priority?: string }; onDone: (c: Case) => void }) {
  const [title, setTitle] = useState(defaults.title)
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState(defaults.priority ?? 'medium')
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: () => api.post<Case>('/api/cases', { title, description, priority, account_id: defaults.account_id, ring_id: defaults.ring_id, alert_id: defaults.alert_id }),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ['cases'] }); qc.invalidateQueries({ queryKey: ['alerts'] }); onDone(c) },
  })
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); m.mutate() }}>
      <label className="block"><span className="label">Title</span><input className="input mt-1 w-full" value={title} onChange={(e) => setTitle(e.target.value)} minLength={3} maxLength={200} required /></label>
      <div className="flex flex-wrap gap-2 text-xs">
        {defaults.account_id && <Badge tone="brand">Account {defaults.account_id}</Badge>}
        {defaults.ring_id && <Badge tone="violet">{defaults.ring_id}</Badge>}
        {defaults.alert_id && <Badge tone="amber">Alert #{defaults.alert_id}</Badge>}
      </div>
      <label className="block"><span className="label">Priority</span>
        <Select className="mt-1 w-full" value={priority} onChange={setPriority} options={['low', 'medium', 'high', 'critical'].map((p) => ({ value: p, label: titleCase(p) }))} /></label>
      <label className="block"><span className="label">Initial notes (optional)</span>
        <textarea className="input mt-1 h-24 w-full py-2" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} placeholder="What should the investigator look at first?" /></label>
      {m.error && <ErrorBox error={m.error} />}
      <div className="flex justify-end"><Button variant="primary" type="submit" loading={m.isPending} icon={<FolderPlus className="size-4" />}>Open case</Button></div>
    </form>
  )
}

function AlertsTab() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const [f, setF] = useState({ status: 'open', severity: '', alert_type: '', source: '', q: '' })
  const [page, setPage] = useState(1)
  const [caseFor, setCaseFor] = useState<Alert | null>(null)
  const [, setParams] = useSearchParams()
  const q = useQuery({ queryKey: ['alerts', f, page], queryFn: () => api.get<Page<Alert>>('/api/alerts', { ...f, page, page_size: 20 }) })
  const stats = useQuery({ queryKey: ['alerts', 'stats'], queryFn: () => api.get<AlertStats>('/api/alerts/stats') })
  const upd = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) => api.patch(`/api/alerts/${id}`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }),
  })
  const set = (k: keyof typeof f) => (v: string) => { setF({ ...f, [k]: v }); setPage(1) }
  const s = stats.data
  const open = s ? (s.by_status.new ?? 0) + (s.by_status.acknowledged ?? 0) + (s.by_status.escalated ?? 0) : undefined

  return (
    <div className="space-y-5">
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-[repeat(4,1fr)_1.6fr]">
        <Kpi label="Open alerts" value={fmtInt(open)} accent="#f43f5e" icon={<BellRing className="size-4" />} onClick={() => set('status')('open')} />
        <Kpi label="Critical open" value={fmtInt(s?.open_by_severity.critical ?? 0)} accent={TIER_COLOR.critical} onClick={() => setF({ ...f, status: 'open', severity: 'critical' })} />
        <Kpi label="Resolved" value={fmtInt(s?.by_status.resolved ?? 0)} accent="#34d399" onClick={() => set('status')('resolved')} />
        <Kpi label="False positives" value={fmtInt(s?.by_status.false_positive ?? 0)} accent="#94a3b8" onClick={() => set('status')('false_positive')} />
        <Card className="!p-0" pad={false}>
          <div className="px-4 pt-3 label">Alerts raised per day</div>
          <ResponsiveContainer width="100%" height={78}>
            <BarChart data={s?.daily ?? []} margin={{ left: 8, right: 8, top: 4, bottom: 4 }}>
              <XAxis dataKey="date" hide /><YAxis hide /><Tooltip content={<ChartTooltip />} cursor={{ fill: '#ffffff08' }} />
              <Bar dataKey="alerts" name="Alerts" fill="#6366f1" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <Card pad={false} title="Alert queue" subtitle="Raised by batch scoring and by the near-real-time micro-batch engine"
        actions={can('analyst') && <Button size="sm" icon={<Download className="size-3.5" />} onClick={() => api.download('/api/alerts/export.csv', 'fraudnet_alerts.csv', { status: f.status })}>Export CSV</Button>}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
          <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-slate-500" />
            <input className="input w-60 pl-8" placeholder="Search title or account" value={f.q} onChange={(e) => set('q')(e.target.value)} aria-label="Search alerts" /></div>
          <Select ariaLabel="Status" className="w-72" value={f.status} onChange={set('status')} options={[{ value: 'open', label: 'Open (new / ack. / escalated)' }, ...opt(ALERT_STATUSES, 'Any status').slice(1), { value: '', label: 'Any status' }]} />
          <Select ariaLabel="Severity" className="w-40" value={f.severity} onChange={set('severity')} options={opt(['critical', 'high', 'medium', 'low'], 'Any severity')} />
          <Select ariaLabel="Type" className="w-36" value={f.alert_type} onChange={set('alert_type')} options={opt(['transaction', 'account', 'ring'], 'Any type')} />
          <Select ariaLabel="Source" className="w-36" value={f.source} onChange={set('source')} options={opt(['batch', 'live'], 'Any source')} />
        </div>
        {q.isLoading ? <Loader /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data!.items.length ? <Empty title="No alerts match these filters" /> : (
          <>
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead><tr><th>Raised</th><th>Alert</th><th>Severity</th><th>Linked</th><th>Status</th><th className="text-right">Actions</th></tr></thead>
                <tbody>{q.data!.items.map((a) => (
                  <tr key={a.id}>
                    <td className="whitespace-nowrap text-xs text-slate-400">{fmtDate(a.created_at)}<div className="mt-0.5"><Badge tone={a.source === 'live' ? 'cyan' : 'slate'}>{a.source}</Badge></div></td>
                    <td className="max-w-md"><div className="font-medium text-slate-100">{a.title}</div><div className="mt-0.5 line-clamp-2 text-xs text-slate-400">{a.description}</div></td>
                    <td><RiskBadge tier={a.severity} score={a.risk_score} /></td>
                    <td className="space-y-0.5 text-xs">
                      {a.account_id && <Link className="block text-brand-300 hover:underline" to={`/accounts/${a.account_id}`}>{a.account_id}</Link>}
                      {a.ring_id && <Link className="block text-violet-300 hover:underline" to={`/rings/${a.ring_id}`}>{a.ring_id}</Link>}
                      {a.transaction_id && <Link className="block font-mono text-slate-400 hover:underline" to={`/transactions?q=${a.transaction_id}`}>{a.transaction_id}</Link>}
                    </td>
                    <td><StatusBadge status={a.status} /></td>
                    <td className="text-right">
                      {can('analyst') ? (
                        <div className="flex justify-end gap-1 whitespace-nowrap">
                          {a.status === 'new' && <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: a.id, status: 'acknowledged' })}>Acknowledge</Button>}
                          {!['resolved', 'false_positive'].includes(a.status) && <>
                            <Button size="sm" variant="ghost" onClick={() => setCaseFor(a)} icon={<FolderPlus className="size-3.5" />}>Case</Button>
                            <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: a.id, status: 'resolved' })}>Resolve</Button>
                            <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: a.id, status: 'false_positive' })}>False positive</Button>
                          </>}
                          {['resolved', 'false_positive'].includes(a.status) && <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: a.id, status: 'acknowledged' })}>Reopen</Button>}
                        </div>
                      ) : <span className="text-xs text-slate-500">read-only</span>}
                    </td>
                  </tr>))}</tbody>
              </table>
            </div>
            <Pagination page={q.data!.page} pages={q.data!.pages} total={q.data!.total} onPage={setPage} />
          </>
        )}
      </Card>
      <Modal open={!!caseFor} onClose={() => setCaseFor(null)} title="Open investigation case">
        {caseFor && <CaseForm defaults={{ title: caseFor.title, account_id: caseFor.account_id ?? undefined, ring_id: caseFor.ring_id ?? undefined, alert_id: caseFor.id,
          priority: caseFor.severity === 'critical' ? 'critical' : caseFor.severity === 'high' ? 'high' : 'medium' }}
          onDone={() => { setCaseFor(null); setParams({ tab: 'cases' }) }} />}
      </Modal>
    </div>
  )
}

function CaseDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const [note, setNote] = useState('')
  const [resolution, setResolution] = useState('')
  const q = useQuery({ queryKey: ['cases', id], queryFn: () => api.get<Case>(`/api/cases/${id}`) })
  const refresh = (c: Case) => { qc.setQueryData(['cases', id], c); qc.invalidateQueries({ queryKey: ['cases'], exact: false }) }
  const patch = useMutation({ mutationFn: (body: Record<string, string>) => api.patch<Case>(`/api/cases/${id}`, body), onSuccess: refresh })
  const addNote = useMutation({ mutationFn: () => api.post<Case>(`/api/cases/${id}/notes`, { body: note }), onSuccess: (c) => { setNote(''); refresh(c) } })
  const c = q.data
  return (
    <Drawer open onClose={onClose} title={c ? <>Case #{c.id} · {c.title}</> : 'Case'}>
      {!c ? <Loader /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2"><StatusBadge status={c.status} /><RiskBadge tier={c.priority} />{c.resolution && <Badge tone={c.resolution === 'confirmed_fraud' ? 'rose' : 'slate'}>{titleCase(c.resolution)}</Badge>}</div>
          <div className="grid grid-cols-2 gap-2 text-sm">
            <Info k="Created" v={`${fmtDate(c.created_at)} by ${c.created_by ?? '—'}`} /><Info k="Updated" v={fmtDate(c.updated_at)} />
            <Info k="Account" v={c.account_id ? <Link className="text-brand-300 hover:underline" to={`/accounts/${c.account_id}`}>{c.account_id}</Link> : '—'} />
            <Info k="Ring" v={c.ring_id ? <Link className="text-violet-300 hover:underline" to={`/rings/${c.ring_id}`}>{c.ring_id}</Link> : '—'} />
          </div>
          {c.description && <p className="rounded-xl border border-line bg-ink-950/40 p-3 text-sm text-slate-300">{c.description}</p>}
          {c.account_id && <Link to={`/explain/${c.account_id}`} className="inline-block text-xs text-cyan hover:underline">Open the explanation for {c.account_id} →</Link>}

          {can('analyst') && (
            <Card title="Workflow">
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {c.status === 'open' && <Button size="sm" onClick={() => patch.mutate({ status: 'in_progress' })}>Start investigating</Button>}
                  {c.status === 'closed' && <Button size="sm" onClick={() => patch.mutate({ status: 'in_progress' })}>Reopen</Button>}
                  <Select ariaLabel="Priority" className="h-8 w-44 text-xs" value={c.priority} onChange={(p) => patch.mutate({ priority: p })} options={['low', 'medium', 'high', 'critical'].map((p) => ({ value: p, label: `Priority: ${titleCase(p)}` }))} />
                </div>
                {c.status !== 'closed' && (
                  <div className="flex flex-wrap items-center gap-2">
                    <Select ariaLabel="Resolution" className="h-8 w-52 text-xs" value={resolution} onChange={setResolution}
                      options={[{ value: '', label: 'Choose resolution…' }, ...['confirmed_fraud', 'false_positive', 'inconclusive'].map((r) => ({ value: r, label: titleCase(r) }))]} />
                    <Button size="sm" variant="primary" disabled={!resolution} loading={patch.isPending} onClick={() => patch.mutate({ status: 'closed', resolution })}>Close case</Button>
                  </div>
                )}
                {patch.error && <ErrorBox error={patch.error} />}
              </div>
            </Card>
          )}

          <Card title={`Investigation notes (${c.notes?.length ?? 0})`}>
            <div className="space-y-3">
              {c.notes?.length ? c.notes.map((n) => (
                <div key={n.id} className="rounded-xl border border-line bg-ink-950/40 p-3">
                  <div className="mb-1 flex justify-between text-[11px] text-slate-500"><span className="font-medium text-slate-300">{n.author ?? 'Unknown'}</span><span>{fmtDate(n.created_at)}</span></div>
                  <p className="whitespace-pre-wrap text-sm text-slate-200">{n.body}</p>
                </div>)) : <p className="text-xs text-slate-500">No notes yet.</p>}
              {can('analyst') && (
                <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (note.trim()) addNote.mutate() }}>
                  <textarea className="input h-20 w-full py-2" placeholder="Add a finding, decision or next step…" value={note} onChange={(e) => setNote(e.target.value)} maxLength={5000} aria-label="New note" />
                  <div className="flex justify-end"><Button size="sm" type="submit" disabled={!note.trim()} loading={addNote.isPending} icon={<MessageSquarePlus className="size-3.5" />}>Add note</Button></div>
                </form>
              )}
            </div>
          </Card>
        </div>
      )}
    </Drawer>
  )
}

function Info({ k, v }: { k: string; v: ReactNode }) {
  return <div className="rounded-lg border border-line bg-ink-950/40 px-3 py-2"><div className="label">{k}</div><div className="mt-0.5 text-xs text-slate-200">{v}</div></div>
}

function CasesTab() {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<number | null>(null)
  const q = useQuery({ queryKey: ['cases', 'list', status, page], queryFn: () => api.get<Page<Case> & { counts: Record<string, number> }>('/api/cases', { status, page, page_size: 20 }) })
  const counts = q.data?.counts ?? {}
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-3">
        {(['open', 'in_progress', 'closed'] as const).map((s) => (
          <Kpi key={s} label={titleCase(s)} value={fmtInt(counts[s] ?? 0)} accent={s === 'open' ? '#f43f5e' : s === 'in_progress' ? '#fbbf24' : '#34d399'}
            icon={<Briefcase className="size-4" />} onClick={() => { setStatus(status === s ? '' : s); setPage(1) }} />
        ))}
      </div>
      <Card pad={false} title="Investigation cases" subtitle="Open a case from an alert, an account profile or a ring investigation"
        actions={<Select ariaLabel="Case status" className="w-40" value={status} onChange={(v) => { setStatus(v); setPage(1) }} options={opt(['open', 'in_progress', 'closed'], 'All cases')} />}>
        {q.isLoading ? <Loader /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data!.items.length ? <Empty title="No cases yet" hint="Use “Case” on an alert, or “Open case” on an account or ring page." /> : (
          <>
            <table className="table-base">
              <thead><tr><th>#</th><th>Title</th><th>Priority</th><th>Subject</th><th>Status</th><th>Resolution</th><th>Updated</th></tr></thead>
              <tbody>{q.data!.items.map((c) => (
                <tr key={c.id} className="cursor-pointer" onClick={() => setOpen(c.id)}>
                  <td className="font-mono text-xs text-slate-500">{c.id}</td><td className="font-medium text-slate-100">{c.title}</td>
                  <td><RiskBadge tier={c.priority} /></td><td className="font-mono text-xs text-slate-300">{c.ring_id ?? c.account_id ?? '—'}</td>
                  <td><StatusBadge status={c.status} /></td><td className="text-xs text-slate-400">{c.resolution ? titleCase(c.resolution) : '—'}</td>
                  <td className="text-xs text-slate-400">{fmtDate(c.updated_at)}</td>
                </tr>))}</tbody>
            </table>
            <Pagination page={q.data!.page} pages={q.data!.pages} total={q.data!.total} onPage={setPage} />
          </>
        )}
      </Card>
      {open != null && <CaseDetail id={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

export default function AlertsCases() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'cases' ? 'cases' : 'alerts'
  return (
    <div>
      <PageHeader icon={<BellRing className="size-5" />} title="Alerts & Case Management" subtitle="Triage model alerts, escalate them into cases and record investigation outcomes"
        actions={<Tabs value={tab} onChange={(t) => setParams(t === 'cases' ? { tab: 'cases' } : {})} tabs={[{ id: 'alerts', label: 'Alerts', icon: <BellRing className="size-3.5" /> }, { id: 'cases', label: 'Cases', icon: <Briefcase className="size-3.5" /> }]} />} />
      {tab === 'alerts' ? <AlertsTab /> : <CasesTab />}
    </div>
  )
}
