import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Briefcase, Cpu, Globe, Info, Repeat, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import { AXIS, ChartTooltip, GRID } from '../components/charts'
import NetworkGraph, { GraphLegend, type GraphData } from '../components/NetworkGraph'
import { Badge, Button, Card, Drawer, ErrorBox, Kpi, Loader, Modal, PageHeader, RiskBadge, Select, StatusBadge } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDate, fmtInt, fmtMoney, fmtPct } from '../lib/format'
import type { RingRow } from './Rings'
import { CaseForm } from './AlertsCases'
import { TxDetail, TxTable, type Tx } from './Transactions'

interface Typology { label: string; summary: string; weight: number; cycles?: string[][]; entities?: { id: string; members_using: number; total_accounts: number; ip_type?: string }[]; [k: string]: unknown }
interface RingDetail extends RingRow {
  members: { account_id: string; risk_score: number; risk_tier: string; account_type: string; opened_at: string }[]
  evidence: { typologies: Record<string, Typology>; connected_entities: { devices: unknown[]; ips: unknown[]; high_risk_merchants: string[]; external_counterparties: number }; max_member_risk: number }
  transactions: Tx[]; network: GraphData; limitations: string[]
}

export default function RingDetail() {
  const { ringId = '' } = useParams()
  const nav = useNavigate()
  const { can } = useAuth()
  const qc = useQueryClient()
  const [tx, setTx] = useState<Tx | null>(null)
  const [caseOpen, setCaseOpen] = useState(false)
  const q = useQuery({ queryKey: ['ring', ringId], queryFn: () => api.get<RingDetail>(`/api/rings/${ringId}`) })
  const review = useMutation({ mutationFn: (s: string) => api.patch(`/api/rings/${ringId}`, { review_status: s }), onSuccess: () => qc.invalidateQueries({ queryKey: ['ring', ringId] }) })
  if (q.isLoading) return <Loader />
  if (q.error) return <ErrorBox error={q.error} />
  const r = q.data!
  const typ = Object.entries(r.evidence.typologies ?? {})
  const scatter = r.transactions.map((t) => ({ x: new Date(t.timestamp).getTime(), y: t.amount, z: t.risk_score, id: t.transaction_id, type: t.tx_type }))

  return (
    <div className="space-y-5">
      <Link to="/rings" className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"><ArrowLeft className="size-3.5" />All rings</Link>
      <PageHeader icon={<ShieldAlert className="size-5" />} title={`${r.ring_id} · ${r.size}-account ${r.status === 'ring' ? 'fraud ring' : 'watchlist group'}`}
        subtitle={`Active ${fmtDate(r.first_seen, false)} – ${fmtDate(r.last_seen, false)}`}
        actions={<>
          <RiskBadge tier={r.severity} />
          <StatusBadge status={r.review_status} />
          {can('analyst') && <Select ariaLabel="Review status" className="w-40" value={r.review_status} onChange={(v) => review.mutate(v)}
            options={['open', 'investigating', 'confirmed', 'dismissed'].map((s) => ({ value: s, label: `Mark ${s}` }))} />}
          {can('analyst') && <Button variant="primary" icon={<Briefcase className="size-4" />} onClick={() => setCaseOpen(true)}>Open case</Button>}
        </>} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Ring risk score" value={`${Math.round(r.score)}/100`} accent="#f43f5e" />
        <Kpi label="Connected accounts" value={r.size} accent="#6366f1" />
        <Kpi label="Suspicious transactions" value={fmtInt(r.suspicious_transactions)} accent="#fb923c" />
        <Kpi label="Total suspicious value" value={fmtMoney(r.suspicious_value, true)} accent="#8b5cf6" />
        <Kpi label="Mean member risk" value={fmtPct(r.mean_member_risk)} sub={`max ${fmtPct(r.evidence.max_member_risk)}`} accent="#22d3ee" />
        <Kpi label="Outside senders" value={fmtInt(r.evidence.connected_entities.external_counterparties)} sub="possible victims" accent="#34d399" />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Ring network" subtitle="Members, the transfers between them and their shared infrastructure" pad={false}>
          <NetworkGraph data={r.network} height={460} onSelect={(n) => n.type === 'account' && nav(`/accounts/${n.id}`)} />
          <div className="border-t border-line px-4 py-2.5"><GraphLegend /></div>
        </Card>
        <Card title="Supporting evidence" subtitle={`${typ.length} independent typologies detected · pattern strength ${fmtPct(r.pattern_strength ?? 0)}`}>
          <ul className="space-y-2.5">
            {typ.map(([code, t]) => (
              <li key={code} className="rounded-xl border border-line bg-ink-950/40 p-3">
                <div className="flex items-center gap-2 text-sm font-medium text-slate-100">
                  {code.includes('device') ? <Cpu className="size-4 text-cyan" /> : code.includes('ip') ? <Globe className="size-4 text-violet-300" /> : <Repeat className="size-4 text-rose-300" />}
                  {t.label}<Badge className="ml-auto" tone="slate">weight {t.weight}</Badge>
                </div>
                <p className="mt-1 text-xs text-slate-400">{t.summary}</p>
                {t.cycles && <div className="mt-2 space-y-1">{t.cycles.slice(0, 3).map((c, i) => <div key={i} className="font-mono text-[11px] text-rose-200">{[...c, c[0]].join(' → ')}</div>)}</div>}
                {t.entities && <div className="mt-2 flex flex-wrap gap-1">{t.entities.slice(0, 6).map((e) => <Badge key={e.id} tone={code.includes('device') ? 'cyan' : 'violet'}>{e.id} · {e.members_using} members{e.ip_type ? ` · ${e.ip_type}` : ''}</Badge>)}</div>}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] text-slate-500">Score = 40% mean member risk + 50% typology strength + 10% internal transfer density.</p>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_1.4fr]">
        <Card title="Members" pad={false}>
          <table className="table-base">
            <thead><tr><th>Account</th><th>Type</th><th>Opened</th><th>Risk</th></tr></thead>
            <tbody>{r.members.map((m) => (
              <tr key={m.account_id} className="cursor-pointer" onClick={() => nav(`/accounts/${m.account_id}`)}>
                <td className="mono text-slate-200">{m.account_id}</td><td className="text-xs text-slate-400">{m.account_type}</td>
                <td className="text-xs text-slate-400">{fmtDate(m.opened_at, false)}</td><td><RiskBadge tier={m.risk_tier} score={m.risk_score} /></td>
              </tr>))}</tbody>
          </table>
        </Card>
        <Card title="Suspicious transaction timeline" subtitle="Each dot is a transaction; size shows its risk score">
          <ResponsiveContainer width="100%" height={260}>
            <ScatterChart margin={{ left: -6, right: 8 }}>
              <CartesianGrid {...GRID} />
              <XAxis type="number" dataKey="x" domain={['dataMin', 'dataMax']} {...AXIS} tickFormatter={(v) => new Date(v).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' })} name="Time" />
              <YAxis type="number" dataKey="y" {...AXIS} tickFormatter={(v) => `$${Math.round(v / 1000)}k`} name="Amount" />
              <ZAxis type="number" dataKey="z" range={[30, 220]} name="Risk" />
              <Tooltip content={<ChartTooltip formatter={(v, n) => n === 'Time' ? fmtDate(new Date(Number(v)).toISOString()) : n === 'Amount' ? fmtMoney(Number(v)) : fmtPct(Number(v))} />} />
              <Scatter data={scatter} fill="#f43f5e" fillOpacity={0.7} onClick={(d) => { const id = (d as unknown as { payload?: { id?: string } }).payload?.id; const t = r.transactions.find((x) => x.transaction_id === id); if (t) setTx(t) }} />
            </ScatterChart>
          </ResponsiveContainer>
        </Card>
      </div>

      <Card title="Suspicious transactions" subtitle="Internal transfers, collection-hub inflows, structured deposits and high-risk cash-outs" pad={false}>
        <div className="max-h-[420px] overflow-y-auto"><TxTable items={r.transactions} onSelect={setTx} /></div>
      </Card>

      <Card title={<span className="flex items-center gap-2"><Info className="size-4 text-amber-300" />Limitations</span>}>
        <ul className="list-disc space-y-1 pl-5 text-xs text-slate-400">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
      </Card>
      <Drawer open={!!tx} onClose={() => setTx(null)} title={<span className="mono">{tx?.transaction_id}</span>}>{tx && <TxDetail tx={tx} />}</Drawer>
      <Modal open={caseOpen} onClose={() => setCaseOpen(false)} title="Open investigation case">
        <CaseForm defaults={{ title: `Investigate ${r.ring_id}`, ring_id: r.ring_id, priority: r.severity === 'critical' ? 'critical' : 'high' }} onDone={() => { setCaseOpen(false); nav('/alerts?tab=cases') }} />
      </Modal>
    </div>
  )
}
