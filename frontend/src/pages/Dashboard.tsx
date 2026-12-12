import { useQuery } from '@tanstack/react-query'
import { Activity, AlertTriangle, ArrowRight, Banknote, LayoutDashboard, Receipt, ShieldAlert, Users } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS, ChartTooltip, GRID } from '../components/charts'
import NetworkGraph, { type GraphData } from '../components/NetworkGraph'
import { Badge, Card, ErrorBox, Kpi, Loader, PageHeader, RiskBadge, Select, StatusBadge, SyntheticBanner } from '../components/ui'
import { api } from '../lib/api'
import { MODEL_COLORS, TIER_COLOR, fmtDate, fmtInt, fmtMoney, fmtPct, titleCase, type Tier } from '../lib/format'

interface Summary {
  kpis: Record<string, number>
  risk_tiers: Record<Tier, number>
  risk_distribution: { bin: string; accounts: number }[]
  trend: { date: string; transactions: number; suspicious: number; suspicious_value: number }[]
  by_type: { type: string; count: number; suspicious: number }[]
  top_accounts: { account_id: string; risk_score: number; risk_tier: string; account_type: string }[]
  recent_alerts: { id: number; title: string; severity: string; status: string; created_at: string; account_id?: string; ring_id?: string }[]
  top_rings: { ring_id: string; score: number; size: number; severity: string; suspicious_value: number; typologies: string[] }[]
  model: { name: string; label: string; test: Record<string, number>; comparison: { name: string; label: string; pr_auc: number; recall: number }[] } | null
}

export default function Dashboard() {
  const nav = useNavigate()
  const [days, setDays] = useState('90')
  const q = useQuery({ queryKey: ['dashboard', days], queryFn: () => api.get<Summary>('/api/dashboard/summary', { days }) })
  const topRing = q.data?.top_rings[0]?.ring_id
  const ringNet = useQuery({
    queryKey: ['ring-net', topRing], enabled: !!topRing,
    queryFn: () => api.get<{ network: GraphData }>(`/api/rings/${topRing}`).then((r) => r.network),
  })
  if (q.isLoading) return <Loader />
  if (q.error) return <ErrorBox error={q.error} />
  const d = q.data!
  const k = d.kpis
  const tiers = (['low', 'medium', 'high', 'critical'] as Tier[]).map((t) => ({ name: titleCase(t), value: d.risk_tiers[t], color: TIER_COLOR[t] }))

  return (
    <div className="space-y-5">
      <PageHeader icon={<LayoutDashboard className="size-5" />} title="Fraud Intelligence Overview"
        subtitle="Live figures computed from the platform database" actions={<SyntheticBanner />} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Transactions analysed" value={fmtInt(k.transactions)} sub={fmtMoney(k.transaction_value, true) + ' total value'} icon={<Receipt className="size-4" />} accent="#3b82f6" onClick={() => nav('/transactions')} />
        <Kpi label="Accounts monitored" value={fmtInt(k.accounts)} sub={`${fmtInt(k.high_risk_accounts)} high / critical risk`} icon={<Users className="size-4" />} accent="#6366f1" onClick={() => nav('/accounts')} />
        <Kpi label="Suspicious transactions" value={fmtInt(k.suspicious_transactions)} sub={`risk ≥ ${fmtPct(k.suspicious_threshold)}`} icon={<Activity className="size-4" />} accent="#fb923c" onClick={() => nav(`/transactions?min_risk=${k.suspicious_threshold}`)} />
        <Kpi label="Suspicious value" value={fmtMoney(k.suspicious_value, true)} sub="flagged transaction volume" icon={<Banknote className="size-4" />} accent="#f43f5e" />
        <Kpi label="Fraud rings" value={fmtInt(k.fraud_rings)} sub={`${fmtMoney(k.ring_value, true)} ring-linked value`} icon={<ShieldAlert className="size-4" />} accent="#8b5cf6" onClick={() => nav('/rings')} />
        <Kpi label="Open alerts" value={fmtInt(k.open_alerts)} sub="awaiting analyst review" icon={<AlertTriangle className="size-4" />} accent="#22d3ee" onClick={() => nav('/alerts')} />
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Detection trend" subtitle="Daily transactions vs. transactions above the suspicious threshold"
          actions={<Select ariaLabel="Trend window" value={days} onChange={setDays} className="w-32" options={[{ value: '30', label: 'Last 30 days' }, { value: '90', label: 'Last 90 days' }, { value: '180', label: 'Last 180 days' }]} />}>
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={d.trend} margin={{ left: -10, right: 4 }}>
              <defs>
                <linearGradient id="gtx" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6366f1" stopOpacity={0.45} /><stop offset="1" stopColor="#6366f1" stopOpacity={0} /></linearGradient>
                <linearGradient id="gsu" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f43f5e" stopOpacity={0.5} /><stop offset="1" stopColor="#f43f5e" stopOpacity={0} /></linearGradient>
              </defs>
              <CartesianGrid {...GRID} />
              <XAxis dataKey="date" {...AXIS} tickFormatter={(v) => v.slice(5)} minTickGap={24} />
              <YAxis yAxisId="l" {...AXIS} />
              <YAxis yAxisId="r" orientation="right" {...AXIS} />
              <Tooltip content={<ChartTooltip />} />
              <Area yAxisId="l" type="monotone" dataKey="transactions" name="Transactions" stroke="#818cf8" fill="url(#gtx)" strokeWidth={2} />
              <Area yAxisId="r" type="monotone" dataKey="suspicious" name="Suspicious" stroke="#f43f5e" fill="url(#gsu)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Account risk tiers" subtitle={`Production model: ${d.model?.label ?? '—'}`}>
          <div className="flex items-center gap-4">
            <ResponsiveContainer width="55%" height={200}>
              <PieChart>
                <Pie data={tiers} dataKey="value" nameKey="name" innerRadius={52} outerRadius={80} paddingAngle={3} stroke="none">
                  {tiers.map((t) => <Cell key={t.name} fill={t.color} />)}
                </Pie>
                <Tooltip content={<ChartTooltip />} />
              </PieChart>
            </ResponsiveContainer>
            <div className="flex-1 space-y-2">
              {tiers.map((t) => (
                <button key={t.name} onClick={() => nav(`/accounts?tier=${t.name.toLowerCase()}`)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1 text-sm hover:bg-ink-800">
                  <span className="size-2.5 rounded-full" style={{ background: t.color }} />
                  <span className="text-slate-300">{t.name}</span>
                  <span className="ml-auto font-mono text-slate-100">{fmtInt(t.value)}</span>
                </button>
              ))}
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <Card title="Risk score distribution" subtitle="Accounts per model-risk band">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={d.risk_distribution} margin={{ left: -14 }}>
              <CartesianGrid {...GRID} />
              <XAxis dataKey="bin" {...AXIS} interval={1} />
              <YAxis {...AXIS} scale="sqrt" />
              <Tooltip content={<ChartTooltip />} />
              <Bar dataKey="accounts" name="Accounts" radius={[4, 4, 0, 0]}>
                {d.risk_distribution.map((_, i) => <Cell key={i} fill={i >= 8 ? '#f43f5e' : i >= 5 ? '#fb923c' : i >= 3 ? '#fbbf24' : '#6366f1'} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <p className="mt-1 text-[11px] text-slate-500">Square-root scale: most accounts are low risk.</p>
        </Card>
        <Card title="Model performance" subtitle="Held-out test PR-AUC (temporal split)" actions={<Link to="/models" className="text-xs text-brand-300 hover:underline">Model lab →</Link>}>
          {d.model && (
            <>
              <div className="mb-3 grid grid-cols-3 gap-2 text-center">
                {(['pr_auc', 'recall', 'precision'] as const).map((m) => (
                  <div key={m} className="rounded-lg bg-ink-950/50 py-2">
                    <div className="text-lg font-semibold text-white">{fmtNum3(d.model!.test[m])}</div>
                    <div className="label">{m === 'pr_auc' ? 'PR-AUC' : titleCase(m)}</div>
                  </div>
                ))}
              </div>
              <ResponsiveContainer width="100%" height={150}>
                <BarChart data={d.model.comparison} layout="vertical" margin={{ left: 20, right: 30 }}>
                  <XAxis type="number" domain={[0, 1]} hide />
                  <YAxis type="category" dataKey="label" {...AXIS} width={130} tick={{ fontSize: 10, fill: '#94a3b8' }} />
                  <Tooltip content={<ChartTooltip formatter={(v) => Number(v).toFixed(3)} />} />
                  <Bar dataKey="pr_auc" name="PR-AUC" radius={[0, 4, 4, 0]} label={{ position: 'right', fill: '#cbd5e1', fontSize: 10, formatter: (v: unknown) => Number(v).toFixed(3) }}>
                    {d.model.comparison.map((m) => <Cell key={m.name} fill={MODEL_COLORS[m.name]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </>
          )}
        </Card>
        <Card title="Highest-risk fraud rings" actions={<Link to="/rings" className="text-xs text-brand-300 hover:underline">All rings →</Link>} pad={false}>
          <ul className="divide-y divide-line">
            {d.top_rings.map((r) => (
              <li key={r.ring_id}>
                <Link to={`/rings/${r.ring_id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-ink-800/50">
                  <div className="grid size-10 place-items-center rounded-xl bg-rose-500/10 font-mono text-sm font-semibold text-rose-300 ring-1 ring-rose-400/25">{Math.round(r.score)}</div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-sm font-medium text-slate-100">{r.ring_id}<RiskBadge tier={r.severity} /></div>
                    <div className="truncate text-xs text-slate-400">{r.size} accounts · {fmtMoney(r.suspicious_value, true)} · {r.typologies.slice(0, 3).map(titleCase).join(', ')}</div>
                  </div>
                  <ArrowRight className="size-4 text-slate-500" />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-5">
        <Card className="xl:col-span-3" title={`Fraud network · ${topRing ?? ''}`} subtitle="Highest-scoring ring with its shared devices and IPs"
          actions={<Link to="/network" className="text-xs text-brand-300 hover:underline">Open explorer →</Link>} pad={false}>
          {ringNet.data ? <NetworkGraph data={ringNet.data} height={340} minimap={false} onSelect={(n) => n.type === 'account' && nav(`/accounts/${n.id}`)} /> : <Loader />}
        </Card>
        <div className="space-y-5 xl:col-span-2">
          <Card title="High-risk accounts" pad={false}>
            <table className="table-base">
              <tbody>
                {d.top_accounts.slice(0, 6).map((a) => (
                  <tr key={a.account_id} className="cursor-pointer" onClick={() => nav(`/accounts/${a.account_id}`)}>
                    <td className="mono text-slate-200">{a.account_id}</td>
                    <td className="text-xs text-slate-400">{titleCase(a.account_type)}</td>
                    <td className="text-right"><RiskBadge tier={a.risk_tier} score={a.risk_score} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Card title="Recent alerts" actions={<Link to="/alerts" className="text-xs text-brand-300 hover:underline">Alert queue →</Link>} pad={false}>
            <ul className="divide-y divide-line">
              {d.recent_alerts.slice(0, 5).map((a) => (
                <li key={a.id} className="flex items-center gap-3 px-5 py-2.5">
                  <RiskBadge tier={a.severity} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-xs text-slate-200">{a.title}</div>
                    <div className="text-[11px] text-slate-500">{fmtDate(a.created_at)}</div>
                  </div>
                  <StatusBadge status={a.status} />
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <Card title="Activity by transaction type">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {d.by_type.map((t) => (
            <div key={t.type} className="rounded-xl border border-line bg-ink-950/40 p-3">
              <div className="flex items-center justify-between"><span className="label">{titleCase(t.type)}</span><Badge tone="rose">{fmtInt(t.suspicious)} flagged</Badge></div>
              <div className="mt-1 text-lg font-semibold text-white">{fmtInt(t.count)}</div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-ink-800"><div className="h-full rounded-full bg-gradient-to-r from-amber-400 to-rose-500" style={{ width: `${Math.max(1, (t.suspicious / Math.max(t.count, 1)) * 100 * 10)}%` }} /></div>
              <div className="mt-1 text-[10px] text-slate-500">{fmtPct(t.suspicious / Math.max(t.count, 1), 2)} flagged (bar ×10)</div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}

const fmtNum3 = (n?: number) => (n == null ? '—' : n.toFixed(3))
