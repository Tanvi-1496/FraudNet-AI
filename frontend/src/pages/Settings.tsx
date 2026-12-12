import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cpu, Database, RefreshCw, Save, ScrollText, Server, SlidersHorizontal, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Button, Card, ErrorBox, Loader, PageHeader, Pagination, Select, Stat } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDate, fmtInt, titleCase } from '../lib/format'

interface RiskSettings { production_model: string; high_threshold: number; critical_threshold: number; alert_threshold: number; ring_candidate_threshold: number; ring_score_threshold: number }
interface SettingsResp { settings: RiskSettings; models: Record<string, { label: string; threshold: number }> }
interface Status { engine_ready: boolean; engine_loaded_at: string | null; last_batch: { at: string; inserted: number; alerts: number; seconds: number } | null
  database: string; counts: Record<string, number>; model_run: { run_id: string; created_at: string; training_seconds: number }
  versions: Record<string, string>; processing_mode: string }
interface Health { status: string; database: boolean; engine_ready: boolean }
interface UserRow { id: number; email: string; full_name: string; role: string; is_active: boolean; last_login: string | null }
interface AuditRow { id: number; timestamp: string; user: string | null; action: string; entity_type: string | null; entity_id: string | null; details: Record<string, unknown> | null; ip_address: string | null }

const FIELDS: { key: keyof RiskSettings; label: string; help: string; max: number; step: number }[] = [
  { key: 'high_threshold', label: 'High-risk threshold', help: 'Account risk at or above this is “high”. Defaults to the production model’s validation-optimal threshold.', max: 1, step: 0.01 },
  { key: 'critical_threshold', label: 'Critical threshold', help: 'Must be greater than the high threshold.', max: 1, step: 0.01 },
  { key: 'alert_threshold', label: 'Transaction alert threshold', help: 'Incoming transactions scoring at or above this raise an alert.', max: 1, step: 0.01 },
  { key: 'ring_candidate_threshold', label: 'Ring candidate threshold', help: 'Minimum account risk to seed community detection.', max: 1, step: 0.01 },
  { key: 'ring_score_threshold', label: 'Ring score threshold', help: 'Groups below this score (or with fewer than 2 typologies) stay on the watchlist.', max: 100, step: 1 },
]

function RiskSettingsCard() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['settings'], queryFn: () => api.get<SettingsResp>('/api/settings') })
  const [draft, setDraft] = useState<RiskSettings | null>(null)
  useEffect(() => { if (q.data) setDraft(q.data.settings) }, [q.data])
  const save = useMutation({
    mutationFn: (body: Partial<RiskSettings>) => api.put<{ settings: RiskSettings }>('/api/settings', body),
    onSuccess: () => { qc.invalidateQueries() },
  })
  if (q.isLoading || !draft) return <Card title="Risk settings"><Loader /></Card>
  if (q.error) return <ErrorBox error={q.error} />
  const admin = can('admin')
  const dirty = JSON.stringify(draft) !== JSON.stringify(q.data!.settings)
  return (
    <Card title={<span className="flex items-center gap-2"><SlidersHorizontal className="size-4" />Risk & decision settings</span>}
      subtitle={admin ? 'Changes apply immediately to tiers and future alerts, and are recorded in the audit log' : 'Read-only: only administrators can change settings'}
      actions={admin && <Button size="sm" variant="primary" disabled={!dirty} loading={save.isPending} icon={<Save className="size-3.5" />} onClick={() => save.mutate(draft)}>Save</Button>}>
      <div className="space-y-4">
        <label className="block"><span className="label">Production model</span>
          <Select ariaLabel="Production model" className="mt-1 w-full" value={draft.production_model}
            onChange={(v) => setDraft({ ...draft, production_model: v, high_threshold: Number(q.data!.models[v].threshold.toFixed(3)) })}
            options={Object.entries(q.data!.models).map(([k, m]) => ({ value: k, label: `${m.label} (threshold ${m.threshold.toFixed(3)})` }))} />
          <span className="mt-1 block text-xs text-slate-500">Switching model re-tiers every account using that model’s stored scores and resets the high threshold to its validation threshold.</span>
        </label>
        {FIELDS.map((f) => (
          <label key={f.key} className="block">
            <div className="flex items-center justify-between"><span className="label">{f.label}</span><span className="font-mono text-sm text-slate-100">{Number(draft[f.key]).toFixed(f.max === 1 ? 2 : 0)}</span></div>
            <input type="range" className="mt-1 w-full accent-indigo-500" min={f.step} max={f.max - (f.max === 1 ? 0.01 : 0)} step={f.step} disabled={!admin}
              value={Number(draft[f.key])} onChange={(e) => setDraft({ ...draft, [f.key]: Number(e.target.value) })} aria-label={f.label} />
            <span className="text-xs text-slate-500">{f.help}</span>
          </label>
        ))}
        {save.error && <ErrorBox error={save.error} />}
        {save.isSuccess && !dirty && <p className="text-xs text-emerald-300">Settings saved.</p>}
      </div>
    </Card>
  )
}

function RingRerun() {
  const qc = useQueryClient()
  const m = useMutation({ mutationFn: () => api.post<Record<string, unknown>>('/api/rings/detect'), onSuccess: () => qc.invalidateQueries() })
  return (
    <Card title={<span className="flex items-center gap-2"><RefreshCw className="size-4" />Re-run ring detection</span>} subtitle="Rebuilds communities with the current thresholds; analyst review decisions are kept for matching rings">
      <Button loading={m.isPending} onClick={() => m.mutate()} icon={<RefreshCw className="size-4" />}>Run detection now</Button>
      {m.error && <div className="mt-3"><ErrorBox error={m.error} /></div>}
      {m.data && <div className="mt-3 flex flex-wrap gap-2">{Object.entries(m.data).map(([k, v]) => <Badge key={k} tone="brand">{titleCase(k)}: {String(v)}</Badge>)}</div>}
    </Card>
  )
}

function AuditLog() {
  const [page, setPage] = useState(1)
  const [action, setAction] = useState('')
  const q = useQuery({ queryKey: ['audit', page, action], queryFn: () => api.get<{ items: AuditRow[]; total: number; page: number; pages: number }>('/api/audit', { page, action, page_size: 15 }) })
  const actions = ['login', 'login_failed', 'user_created', 'settings_updated', 'ring_detection_run', 'ring_review', 'case_created', 'case_updated', 'case_note', 'alert_updated', 'analyst_feedback', 'csv_upload', 'transaction_scored', 'export_alerts', 'export_rings', 'export_transactions']
  return (
    <Card pad={false} title={<span className="flex items-center gap-2"><ScrollText className="size-4" />Audit log</span>} subtitle="Every sensitive action, with user, time and source IP"
      actions={<Select ariaLabel="Action filter" className="w-52" value={action} onChange={(v) => { setAction(v); setPage(1) }} options={[{ value: '', label: 'All actions' }, ...actions.map((a) => ({ value: a, label: titleCase(a) }))]} />}>
      {q.isLoading ? <Loader /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
        <>
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
              <tbody>{q.data!.items.map((r) => (
                <tr key={r.id}><td className="whitespace-nowrap text-xs text-slate-400">{fmtDate(r.timestamp)}</td><td className="text-xs">{r.user ?? '—'}</td>
                  <td><Badge tone={r.action.includes('fail') ? 'rose' : 'brand'}>{r.action}</Badge></td>
                  <td className="font-mono text-xs text-slate-400">{r.entity_type ? `${r.entity_type}:${r.entity_id ?? ''}` : '—'}</td>
                  <td className="max-w-sm truncate font-mono text-[11px] text-slate-500" title={JSON.stringify(r.details)}>{r.details && Object.keys(r.details).length ? JSON.stringify(r.details) : '—'}</td></tr>))}</tbody>
            </table>
          </div>
          <Pagination page={q.data!.page} pages={q.data!.pages} total={q.data!.total} onPage={setPage} />
        </>
      )}
    </Card>
  )
}

export default function Settings() {
  const { can, user } = useAuth()
  const status = useQuery({ queryKey: ['system-status'], queryFn: () => api.get<Status>('/api/system/status'), refetchInterval: 15000 })
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/api/health'), refetchInterval: 15000 })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.get<UserRow[]>('/api/auth/users'), enabled: can('analyst') })
  const s = status.data
  return (
    <div className="space-y-5">
      <PageHeader icon={<Server className="size-5" />} title="Settings & System" subtitle={`Signed in as ${user?.full_name} (${user?.role})`} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="API health" value={health.data ? <Badge tone={health.data.status === 'ok' ? 'green' : 'rose'}>{health.data.status}</Badge> : '…'} />
        <Stat label="Scoring engine" value={s ? <Badge tone={s.engine_ready ? 'green' : 'amber'}>{s.engine_ready ? `ready · loaded ${fmtDate(s.engine_loaded_at)}` : 'loading'}</Badge> : '…'} />
        <Stat label="Database" value={s ? <span className="flex items-center gap-1.5"><Database className="size-3.5" />{s.database}</span> : '…'} />
        <Stat label="Last live batch" value={s?.last_batch ? `${fmtDate(s.last_batch.at)} · ${s.last_batch.inserted} tx · ${s.last_batch.seconds}s` : 'none since start-up'} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.1fr_1fr]">
        <RiskSettingsCard />
        <div className="space-y-5">
          <Card title={<span className="flex items-center gap-2"><Cpu className="size-4" />Platform</span>} subtitle={s?.processing_mode}>
            {status.isLoading ? <Loader /> : status.error ? <ErrorBox error={status.error} /> : s && (
              <div className="space-y-4">
                <div className="grid grid-cols-3 gap-2">{Object.entries(s.counts).map(([k, v]) => <Stat key={k} label={k} value={fmtInt(v)} />)}</div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <Stat label="Model run" value={<span className="font-mono text-xs">{s.model_run.run_id}</span>} />
                  <Stat label="Trained" value={`${fmtDate(s.model_run.created_at)} · ${Math.round(s.model_run.training_seconds ?? 0)}s`} />
                  {Object.entries(s.versions).map(([k, v]) => <Stat key={k} label={titleCase(k)} value={<span className="font-mono text-xs">{v}</span>} />)}
                </div>
              </div>
            )}
          </Card>
          {can('admin') && <RingRerun />}
        </div>
      </div>

      {can('analyst') && (
        <Card pad={false} title={<span className="flex items-center gap-2"><Users className="size-4" />Users & roles</span>} subtitle="viewer: read-only · analyst: triage, cases, feedback, scoring · admin: settings, audit, users">
          {users.isLoading ? <Loader /> : users.error ? <div className="p-4"><ErrorBox error={users.error} /></div> : (
            <table className="table-base">
              <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Last login</th></tr></thead>
              <tbody>{users.data!.map((u) => (
                <tr key={u.id}><td className="font-medium text-slate-100">{u.full_name}</td><td className="font-mono text-xs">{u.email}</td>
                  <td><Badge tone={u.role === 'admin' ? 'violet' : u.role === 'analyst' ? 'brand' : 'slate'}>{u.role}</Badge></td>
                  <td><Badge tone={u.is_active ? 'green' : 'slate'}>{u.is_active ? 'active' : 'disabled'}</Badge></td>
                  <td className="text-xs text-slate-400">{fmtDate(u.last_login)}</td></tr>))}</tbody>
            </table>
          )}
        </Card>
      )}
      {can('admin') && <AuditLog />}
    </div>
  )
}
