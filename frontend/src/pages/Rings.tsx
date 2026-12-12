import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Info, Link2, RefreshCw, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, Empty, ErrorBox, Loader, PageHeader, RiskBadge, Select, StatusBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDate, fmtInt, fmtMoney, fmtPct } from '../lib/format'

export interface RingRow {
  ring_id: string; status: string; severity: string; score: number; size: number; suspicious_transactions: number; suspicious_value: number
  mean_member_risk: number; typologies: string[]; typology_labels: string[]; first_seen: string; last_seen: string; review_status: string
  internal_transfers?: number; pattern_strength?: number; internal_density?: number
}
interface RingList { items: RingRow[]; total: number; typologies: { code: string; label: string; weight: number }[]; limitations: string[] }
interface Links { rings: { ring_id: string; score: number; size: number; severity: string }[]; links: { source: string; target: string; shared_devices: number; shared_ips: number; transfers: number; transfer_value: number }[] }

function ScoreRing({ score }: { score: number }) {
  const c = 2 * Math.PI * 22
  const color = score >= 80 ? '#f43f5e' : score >= 65 ? '#fb923c' : '#fbbf24'
  return (
    <div className="relative size-14 shrink-0">
      <svg viewBox="0 0 56 56" className="size-14 -rotate-90"><circle cx="28" cy="28" r="22" stroke="#172350" strokeWidth="5" fill="none" />
        <circle cx="28" cy="28" r="22" stroke={color} strokeWidth="5" fill="none" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - score / 100)} /></svg>
      <span className="absolute inset-0 grid place-items-center text-sm font-semibold text-white">{Math.round(score)}</span>
    </div>
  )
}

export default function Rings() {
  const { can } = useAuth()
  const qc = useQueryClient()
  const [tab, setTab] = useState<'list' | 'links'>('list')
  const [f, setF] = useState({ status: 'ring', severity: '', review_status: '', typology: '', sort: 'score' })
  const q = useQuery({ queryKey: ['rings', f], queryFn: () => api.get<RingList>('/api/rings', f) })
  const links = useQuery({ queryKey: ['ring-links'], queryFn: () => api.get<Links>('/api/rings/links'), enabled: tab === 'links' })
  const rerun = useMutation({ mutationFn: () => api.post<{ rings: number; watchlist: number }>('/api/rings/detect'), onSuccess: () => qc.invalidateQueries() })
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })

  return (
    <div className="space-y-5">
      <PageHeader icon={<ShieldAlert className="size-5" />} title="Fraud Ring Investigation"
        subtitle="Coordinated groups detected from the account evidence graph. A group is only called a ring when its score and independent typology evidence both pass the thresholds."
        actions={<>
          <Tabs value={tab} onChange={setTab} tabs={[{ id: 'list', label: 'Detected rings' }, { id: 'links', label: 'Ring-to-ring links', icon: <Link2 className="size-3.5" /> }]} />
          {can('analyst') && <Button icon={<Download className="size-4" />} onClick={() => api.download('/api/rings/export.csv', 'fraudnet_rings.csv')}>Export CSV</Button>}
          {can('admin') && <Button icon={<RefreshCw className="size-4" />} loading={rerun.isPending} onClick={() => rerun.mutate()}>Re-run detection</Button>}
        </>} />
      {rerun.data && <Badge tone="green">Detection re-run: {rerun.data.rings} rings, {rerun.data.watchlist} watchlist groups</Badge>}
      {rerun.error && <ErrorBox error={rerun.error} />}

      {tab === 'links' ? (
        <Card title="Ring-to-ring relationships" subtitle="Rings sharing devices or IPs, or moving money between each other, may belong to one larger organisation" pad={false}>
          {links.isLoading ? <Loader /> : links.data && (links.data.links.length ? (
            <table className="table-base">
              <thead><tr><th>Ring A</th><th>Ring B</th><th className="text-right">Shared devices</th><th className="text-right">Shared IPs</th><th className="text-right">Transfers</th><th className="text-right">Value</th></tr></thead>
              <tbody>{links.data.links.sort((a, b) => (b.shared_devices + b.transfers) - (a.shared_devices + a.transfers)).map((l) => (
                <tr key={l.source + l.target}>
                  <td><Link className="mono text-brand-300" to={`/rings/${l.source}`}>{l.source}</Link></td><td><Link className="mono text-brand-300" to={`/rings/${l.target}`}>{l.target}</Link></td>
                  <td className="text-right font-mono">{l.shared_devices}</td><td className="text-right font-mono">{l.shared_ips}</td><td className="text-right font-mono">{l.transfers}</td><td className="text-right font-mono">{fmtMoney(l.transfer_value, true)}</td>
                </tr>))}</tbody>
            </table>
          ) : <Empty title="No links between detected rings" hint="Rings are isolated from each other in this dataset." />)}
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Select ariaLabel="Status" className="w-40" value={f.status} onChange={set('status')} options={[{ value: 'ring', label: 'Fraud rings' }, { value: 'watchlist', label: 'Watchlist groups' }, { value: 'all', label: 'All groups' }]} />
            <Select ariaLabel="Severity" className="w-36" value={f.severity} onChange={set('severity')} options={[{ value: '', label: 'Any severity' }, { value: 'critical', label: 'Critical' }, { value: 'high', label: 'High' }, { value: 'medium', label: 'Medium' }]} />
            <Select ariaLabel="Review status" className="w-40" value={f.review_status} onChange={set('review_status')} options={[{ value: '', label: 'Any review status' }, ...['open', 'investigating', 'confirmed', 'dismissed'].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))]} />
            <Select ariaLabel="Typology" className="w-56" value={f.typology} onChange={set('typology')} options={[{ value: '', label: 'Any typology' }, ...(q.data?.typologies ?? []).map((t) => ({ value: t.code, label: t.label }))]} />
            <Select ariaLabel="Sort" className="w-44" value={f.sort} onChange={set('sort')} options={[{ value: 'score', label: 'Highest score' }, { value: 'suspicious_value', label: 'Most money' }, { value: 'size', label: 'Largest' }, { value: 'last_seen', label: 'Most recent' }]} />
            <span className="ml-auto text-xs text-slate-400">{q.data ? `${q.data.total} groups` : ''}</span>
          </div>
          {q.isLoading ? <Loader /> : q.error ? <ErrorBox error={q.error} /> : q.data!.items.length === 0 ? <Empty title="No groups match" /> : (
            <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
              {q.data!.items.map((r) => (
                <Link key={r.ring_id} to={`/rings/${r.ring_id}`} className="card card-hover block p-4 animate-fade-up">
                  <div className="flex items-start gap-3">
                    <ScoreRing score={r.score} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2"><span className="font-semibold text-white">{r.ring_id}</span><RiskBadge tier={r.severity} /><span className="ml-auto"><StatusBadge status={r.review_status} /></span></div>
                      <div className="mt-1 text-xs text-slate-400">{fmtDate(r.first_seen, false)} – {fmtDate(r.last_seen, false)}</div>
                    </div>
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg bg-ink-950/50 py-1.5"><div className="text-sm font-semibold text-white">{r.size}</div><div className="label">Accounts</div></div>
                    <div className="rounded-lg bg-ink-950/50 py-1.5"><div className="text-sm font-semibold text-white">{fmtInt(r.suspicious_transactions)}</div><div className="label">Susp. tx</div></div>
                    <div className="rounded-lg bg-ink-950/50 py-1.5"><div className="text-sm font-semibold text-white">{fmtMoney(r.suspicious_value, true)}</div><div className="label">Value</div></div>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1">{r.typology_labels.map((t) => <Badge key={t} tone="violet">{t}</Badge>)}</div>
                  <div className="mt-2 text-[11px] text-slate-500">Mean member risk {fmtPct(r.mean_member_risk)}</div>
                </Link>
              ))}
            </div>
          )}
          {q.data && (
            <Card title={<span className="flex items-center gap-2"><Info className="size-4 text-amber-300" />Known limitations of ring detection</span>}>
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-400">{q.data.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
