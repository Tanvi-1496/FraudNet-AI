import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, BrainCircuit, Briefcase, CheckCircle2, GitBranch, ShieldAlert, ThumbsDown, UserSearch } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS, ChartTooltip, GRID } from '../components/charts'
import NetworkGraph, { GraphLegend, type GraphData } from '../components/NetworkGraph'
import { Badge, Button, Card, Drawer, Empty, ErrorBox, Loader, Modal, PageHeader, RiskBadge, RiskGauge, Select, Stat } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { MODEL_COLORS, fmtDate, fmtMoney, fmtPct, riskColor, titleCase } from '../lib/format'
import { CaseForm } from './AlertsCases'
import { TxDetail, TxTable, type Tx } from './Transactions'

interface Profile {
  account_id: string; account_type: string; opened_at: string; risk_score: number; risk_tier: string; model_scores: Record<string, number>; split?: string; data_source: string
  customer: { customer_id: string; name: string; segment: string; kyc_score: number; joined_at: string } | null
  flow: { transactions: number; money_in: number; money_out: number; first_seen: string; last_seen: string }
  ring: { ring_id: string; status: string; size: number; score: number; severity: string } | null
  timeline: { date: string; transactions: number; amount: number; max_risk: number }[]
  recent_transactions: Tx[]
  feedback: { id: number; label: string; comment: string; created_at: string }[]
}
interface Trace { nodes: { id: string; level: number; risk: number }[]; edges: { transaction_id: string; from: string; to: string; amount: number; timestamp: string; level: number }[] }
const LABELS: Record<string, string> = { logistic_regression: 'Logistic Reg.', random_forest: 'Random Forest', random_forest_graph: 'RF + Graph', graphsage: 'GraphSAGE', gat: 'GAT' }

export default function AccountProfile() {
  const { accountId = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { can } = useAuth()
  const [tx, setTx] = useState<Tx | null>(null)
  const [hops, setHops] = useState('1')
  const [depth, setDepth] = useState('3')
  const [modal, setModal] = useState<'case' | 'fraud' | 'fp' | null>(null)
  const [comment, setComment] = useState('')
  const p = useQuery({ queryKey: ['account', accountId], queryFn: () => api.get<Profile>(`/api/accounts/${accountId}`) })
  const net = useQuery({ queryKey: ['acc-net', accountId, hops], queryFn: () => api.get<GraphData>(`/api/accounts/${accountId}/network`, { hops }) })
  const trace = useQuery({ queryKey: ['acc-trace', accountId, depth], queryFn: () => api.get<Trace>(`/api/accounts/${accountId}/trace`, { depth }) })
  const fb = useMutation({
    mutationFn: (label: string) => api.post(`/api/accounts/${accountId}/feedback`, { label, comment }),
    onSuccess: () => { setModal(null); setComment(''); qc.invalidateQueries({ queryKey: ['account', accountId] }) },
  })
  if (p.isLoading) return <Loader />
  if (p.error) return <ErrorBox error={p.error} />
  const a = p.data!
  const scores = Object.entries(a.model_scores).map(([k, v]) => ({ name: LABELS[k] ?? k, key: k, score: v }))

  return (
    <div className="space-y-5">
      <Link to="/accounts" className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"><ArrowLeft className="size-3.5" />All accounts</Link>
      <PageHeader icon={<UserSearch className="size-5" />} title={a.account_id}
        subtitle={<>{titleCase(a.account_type)} account · opened {fmtDate(a.opened_at, false)} · {a.split ? `${a.split} split` : 'added after training'}</>}
        actions={<>
          <Link to={`/explain/${a.account_id}`}><Button icon={<BrainCircuit className="size-4" />}>Explain score</Button></Link>
          <Link to={`/network?account=${a.account_id}`}><Button icon={<GitBranch className="size-4" />}>Open in network</Button></Link>
          {can('analyst') && <Button icon={<CheckCircle2 className="size-4" />} onClick={() => setModal('fraud')}>Confirm fraud</Button>}
          {can('analyst') && a.risk_tier !== 'low' && <Button icon={<ThumbsDown className="size-4" />} onClick={() => setModal('fp')}>False positive</Button>}
          {can('analyst') && <Button variant="primary" icon={<Briefcase className="size-4" />} onClick={() => setModal('case')}>Open case</Button>}
        </>} />

      <div className="grid gap-5 xl:grid-cols-[320px_1fr_1fr]">
        <Card title="Risk assessment">
          <div className="flex flex-col items-center gap-3">
            <RiskGauge score={a.risk_score} tier={a.risk_tier} size={170} />
            <RiskBadge tier={a.risk_tier} />
            {a.ring && (
              <Link to={`/rings/${a.ring.ring_id}`} className="flex w-full items-center gap-2 rounded-xl border border-rose-400/30 bg-rose-500/10 p-3 text-sm text-rose-100 hover:bg-rose-500/15">
                <ShieldAlert className="size-4" />Member of {a.ring.ring_id} ({a.ring.size} accounts, score {Math.round(a.ring.score)})<ArrowRight className="ml-auto size-4" />
              </Link>
            )}
            {a.feedback.length > 0 && <div className="w-full space-y-1">{a.feedback.map((f) => <div key={f.id} className="text-xs text-slate-400"><Badge tone={f.label === 'confirmed_fraud' ? 'rose' : 'green'}>{titleCase(f.label)}</Badge> {fmtDate(f.created_at)} {f.comment && `· ${f.comment}`}</div>)}</div>}
          </div>
        </Card>
        <Card title="Scores from every model" subtitle="Disagreement between models is itself a useful signal">
          <ResponsiveContainer width="100%" height={210}>
            <BarChart data={scores} layout="vertical" margin={{ left: 10, right: 40 }}>
              <XAxis type="number" domain={[0, 1]} hide />
              <YAxis type="category" dataKey="name" {...AXIS} width={92} tick={{ fill: '#94a3b8', fontSize: 11 }} />
              <Tooltip content={<ChartTooltip formatter={(v) => fmtPct(Number(v), 1)} />} />
              <Bar dataKey="score" name="Fraud probability" radius={[0, 4, 4, 0]} label={{ position: 'right', fill: '#e2e8f0', fontSize: 11, formatter: (v: unknown) => fmtPct(Number(v)) }}>
                {scores.map((s) => <Cell key={s.key} fill={MODEL_COLORS[s.key]} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Profile & money flow">
          <div className="grid grid-cols-2 gap-2">
            <Stat label="Customer" value={a.customer ? `${a.customer.name}` : 'Unknown (uploaded)'} />
            <Stat label="KYC score" value={a.customer ? a.customer.kyc_score.toFixed(2) : '—'} />
            <Stat label="Money in" value={fmtMoney(a.flow.money_in)} /><Stat label="Money out" value={fmtMoney(a.flow.money_out)} />
            <Stat label="Transactions" value={a.flow.transactions.toLocaleString('en-GB')} /><Stat label="Pass-through" value={a.flow.money_in ? fmtPct(a.flow.money_out / a.flow.money_in) : '—'} />
            <Stat label="First seen" value={fmtDate(a.flow.first_seen, false)} /><Stat label="Last seen" value={fmtDate(a.flow.last_seen, false)} />
          </div>
        </Card>
      </div>

      <Card title="Activity timeline" subtitle="Daily volume (bars) and the highest transaction risk that day (line)">
        <ResponsiveContainer width="100%" height={220}>
          <ComposedChart data={a.timeline} margin={{ left: -6 }}>
            <CartesianGrid {...GRID} />
            <XAxis dataKey="date" {...AXIS} tickFormatter={(v) => String(v).slice(5)} minTickGap={20} />
            <YAxis yAxisId="l" {...AXIS} tickFormatter={(v) => `$${v >= 1000 ? `${Math.round(v / 1000)}k` : v}`} />
            <YAxis yAxisId="r" orientation="right" domain={[0, 1]} {...AXIS} tickFormatter={(v) => fmtPct(v)} />
            <Tooltip content={<ChartTooltip formatter={(v, n) => n === 'Max risk' ? fmtPct(Number(v)) : n === 'Amount' ? fmtMoney(Number(v)) : String(v)} />} />
            <Bar yAxisId="l" dataKey="amount" name="Amount" fill="#6366f1" radius={[3, 3, 0, 0]} />
            <Line yAxisId="r" dataKey="max_risk" name="Max risk" stroke="#f43f5e" dot={false} strokeWidth={2} />
          </ComposedChart>
        </ResponsiveContainer>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Connected entities" subtitle="Counterparties and shared devices/IPs" actions={<Select ariaLabel="Hops" className="w-28" value={hops} onChange={setHops} options={[{ value: '0', label: 'Direct' }, { value: '1', label: '1 hop' }, { value: '2', label: '2 hops' }]} />} pad={false}>
          {net.isLoading ? <Loader className="h-[380px]" /> : net.data && <NetworkGraph data={net.data} height={380} minimap={false} selected={a.account_id} onSelect={(n) => n.type === 'account' && n.id !== a.account_id && nav(`/accounts/${n.id}`)} />}
          <div className="border-t border-line px-4 py-2"><GraphLegend /></div>
        </Card>
        <Card title="Follow the money" subtitle="Time-respecting downstream transfers (next hop within 72h of the previous)"
          actions={<Select ariaLabel="Depth" className="w-28" value={depth} onChange={setDepth} options={[{ value: '2', label: '2 levels' }, { value: '3', label: '3 levels' }, { value: '4', label: '4 levels' }]} />}>
          {trace.isLoading ? <Loader /> : trace.data && (trace.data.edges.length ? (
            <div className="max-h-[380px] space-y-1 overflow-y-auto">
              {trace.data.edges.map((e) => {
                const risk = trace.data!.nodes.find((n) => n.id === e.to)?.risk ?? 0
                return (
                  <div key={e.transaction_id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-ink-800/60" style={{ paddingLeft: 8 + (e.level - 1) * 22 }}>
                    <span className="text-slate-600">{'└'}</span>
                    <Link to={`/accounts/${e.from}`} className="font-mono text-slate-400 hover:text-white">{e.from}</Link><ArrowRight className="size-3 text-slate-600" />
                    <Link to={`/accounts/${e.to}`} className="font-mono" style={{ color: riskColor(risk) }}>{e.to}</Link>
                    <span className="ml-auto font-mono text-slate-200">{fmtMoney(e.amount)}</span><span className="w-28 text-right text-slate-500">{fmtDate(e.timestamp)}</span>
                  </div>
                )
              })}
            </div>
          ) : <Empty title="No outgoing transfers to trace" />)}
        </Card>
      </div>

      <Card title="Recent transactions" actions={<Link to={`/transactions?account=${a.account_id}`} className="text-xs text-brand-300 hover:underline">All transactions →</Link>} pad={false}>
        <TxTable items={a.recent_transactions} onSelect={setTx} />
      </Card>

      <Drawer open={!!tx} onClose={() => setTx(null)} title={<span className="mono">{tx?.transaction_id}</span>}>{tx && <TxDetail tx={tx} />}</Drawer>
      <Modal open={modal === 'case'} onClose={() => setModal(null)} title="Open investigation case">
        <CaseForm defaults={{ title: `Investigate account ${a.account_id}`, account_id: a.account_id, priority: a.risk_tier === 'critical' ? 'critical' : 'high' }} onDone={() => { setModal(null); nav('/alerts?tab=cases') }} />
      </Modal>
      <Modal open={modal === 'fraud' || modal === 'fp'} onClose={() => setModal(null)} title={modal === 'fraud' ? 'Confirm this account as fraud' : 'Report a false positive'}>
        <div className="space-y-3">
          <p className="text-sm text-slate-400">Feedback is stored with the current model score and used in the next retraining cycle. It does not change the score immediately.</p>
          <textarea className="input h-24 py-2" placeholder="Comment (optional)" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} />
          {fb.error && <ErrorBox error={fb.error} />}
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setModal(null)}>Cancel</Button>
            <Button variant={modal === 'fraud' ? 'danger' : 'primary'} loading={fb.isPending} onClick={() => fb.mutate(modal === 'fraud' ? 'confirmed_fraud' : 'false_positive')}>Submit feedback</Button></div>
        </div>
      </Modal>
    </div>
  )
}
