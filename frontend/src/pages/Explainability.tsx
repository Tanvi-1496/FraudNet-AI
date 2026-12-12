import { useQuery } from '@tanstack/react-query'
import { BrainCircuit, Cpu, Eye, Globe, MessageSquareText, Search, Users } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS } from '../components/charts'
import { Badge, Button, Card, Empty, ErrorBox, Loader, PageHeader, RiskBadge, RiskGauge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { MODEL_COLORS, fmtPct, riskColor, titleCase } from '../lib/format'

interface Explanation {
  account_id: string; model: string; model_label: string; risk_score: number; risk_tier: string; threshold: number
  model_scores: Record<string, number>
  feature_contributions: { method: string; features: { feature: string; description: string; display_value: string; contribution: number; direction: string }[] }
  attention_neighbours: { id: string; type: string; relation: string; relation_label: string; attention: number; risk: number | null }[]
  graph_evidence: {
    devices: { id: string; accounts: number; hub: boolean; other_accounts: string[] }[]; ips: { id: string; accounts: number; hub: boolean; other_accounts: string[] }[]
    transfer_counterparties: { account_id: string; direction: string; transfers: number; amount: number; risk: number }[]
    suspicious_neighbours: { account_id: string; risk: number; link: string }[]
  }
  ring: { ring_id: string; size: number; score: number } | null
  narrative: string[]
  features: { feature: string; description: string; value: number }[]
}
const MODELS = [
  { id: 'graphsage', label: 'GraphSAGE' }, { id: 'gat', label: 'GAT' }, { id: 'random_forest_graph', label: 'RF + Graph' },
  { id: 'random_forest', label: 'Random Forest' }, { id: 'logistic_regression', label: 'Logistic Reg.' },
] as const
type ModelId = (typeof MODELS)[number]['id']

export default function Explainability() {
  const { accountId } = useParams()
  const nav = useNavigate()
  const [model, setModel] = useState<ModelId | ''>('')
  const [input, setInput] = useState(accountId ?? '')
  const picks = useQuery({ queryKey: ['top-accounts'], queryFn: () => api.get<{ items: { account_id: string; risk_score: number; risk_tier: string }[] }>('/api/accounts', { tier: 'critical', page_size: 8 }) })
  const q = useQuery({
    queryKey: ['explain', accountId, model], enabled: !!accountId,
    queryFn: () => api.get<Explanation>(`/api/accounts/${accountId}/explanation`, { model: model || undefined }),
  })
  const go = (e: FormEvent) => { e.preventDefault(); if (input.trim()) nav(`/explain/${input.trim().toUpperCase()}`) }
  const e = q.data
  const contrib = e?.feature_contributions.features.map((f) => ({ ...f, label: f.description.length > 42 ? f.description.slice(0, 40) + '…' : f.description })).reverse()

  return (
    <div className="space-y-5">
      <PageHeader icon={<BrainCircuit className="size-5" />} title="Explainable AI" subtitle="Why an account was flagged: feature attributions, graph attention and network evidence, in plain English" />
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <form onSubmit={go} className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" />
            <input className="input w-60 pl-9 font-mono" placeholder="Account ID" value={input} onChange={(x) => setInput(x.target.value)} aria-label="Account to explain" />
          </form>
          <Button size="sm" onClick={() => input.trim() && nav(`/explain/${input.trim().toUpperCase()}`)}>Explain</Button>
          <span className="text-xs text-slate-500">or pick a critical account:</span>
          {picks.data?.items.map((a) => (
            <button key={a.account_id} onClick={() => { setInput(a.account_id); nav(`/explain/${a.account_id}`) }}
              className="rounded-md border border-line px-2 py-1 font-mono text-[11px] text-slate-300 hover:border-brand-400 hover:text-white">{a.account_id}</button>
          ))}
        </div>
        <div className="mt-3"><Tabs value={(model || e?.model || 'graphsage') as ModelId} onChange={(m) => setModel(m)} tabs={MODELS.map((m) => ({ id: m.id, label: m.label }))} /></div>
      </Card>

      {!accountId ? <Card><Empty icon={<Eye className="size-5" />} title="Choose an account to explain" hint="Explanations are generated on demand for the selected model." /></Card>
        : q.isLoading ? <Loader label="Computing explanation…" /> : q.error ? <ErrorBox error={q.error} /> : e && (
          <>
            <div className="grid gap-5 xl:grid-cols-[300px_1fr]">
              <Card title={<Link to={`/accounts/${e.account_id}`} className="font-mono hover:text-brand-300">{e.account_id}</Link>} subtitle={e.model_label}>
                <div className="flex flex-col items-center gap-3">
                  <RiskGauge score={e.risk_score} tier={e.risk_tier} size={170} />
                  <RiskBadge tier={e.risk_tier} />
                  <div className="text-xs text-slate-500">High-risk threshold {fmtPct(e.threshold)}</div>
                  <div className="w-full space-y-1.5 pt-2">
                    {Object.entries(e.model_scores).map(([k, v]) => (
                      <div key={k} className="flex items-center gap-2 text-xs">
                        <span className="w-24 text-slate-400">{MODELS.find((m) => m.id === k)?.label}</span>
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink-800"><div className="h-full rounded-full" style={{ width: `${v * 100}%`, background: MODEL_COLORS[k] }} /></div>
                        <span className="w-10 text-right font-mono text-slate-200">{fmtPct(v)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </Card>
              <Card title={<span className="flex items-center gap-2"><MessageSquareText className="size-4 text-cyan" />Analyst summary</span>} subtitle="Generated from the model attributions and graph evidence below">
                <ol className="space-y-2.5">
                  {e.narrative.map((line, i) => (
                    <li key={i} className="flex gap-3 text-sm leading-relaxed text-slate-200">
                      <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-brand-500/20 text-[10px] font-semibold text-brand-300">{i + 1}</span>{line}
                    </li>
                  ))}
                </ol>
              </Card>
            </div>

            <div className="grid gap-5 xl:grid-cols-[1.3fr_1fr]">
              <Card title="Feature contributions" subtitle={e.feature_contributions.method}>
                <ResponsiveContainer width="100%" height={Math.max(260, (contrib?.length ?? 0) * 34)}>
                  <BarChart data={contrib} layout="vertical" margin={{ left: 10, right: 30 }}>
                    <XAxis type="number" {...AXIS} />
                    <YAxis type="category" dataKey="label" width={250} {...AXIS} tick={{ fill: '#cbd5e1', fontSize: 11 }} />
                    <ReferenceLine x={0} stroke="#475569" />
                    <Tooltip content={({ active, payload }) => active && payload?.[0] ? (
                      <div className="rounded-lg border border-line-strong bg-ink-900/95 px-3 py-2 text-xs">
                        <div className="font-medium text-slate-100">{(payload[0].payload as { description: string }).description}</div>
                        <div className="text-slate-400">value: <span className="font-mono text-slate-200">{(payload[0].payload as { display_value: string }).display_value}</span></div>
                        <div className="text-slate-400">contribution: <span className="font-mono text-slate-200">{Number(payload[0].value).toFixed(4)}</span></div>
                      </div>) : null} />
                    <Bar dataKey="contribution" radius={4}>{contrib?.map((c) => <Cell key={c.feature} fill={c.contribution > 0 ? '#f43f5e' : '#34d399'} />)}</Bar>
                  </BarChart>
                </ResponsiveContainer>
                <div className="mt-2 flex gap-4 text-[11px] text-slate-400"><span className="flex items-center gap-1"><span className="size-2 rounded-sm bg-rose-500" />Pushes towards fraud</span><span className="flex items-center gap-1"><span className="size-2 rounded-sm bg-emerald-400" />Pushes towards legitimate</span></div>
              </Card>
              <Card title="Graph attention (GAT)" subtitle="Neighbours the attention model weighted most when scoring this account">
                {e.attention_neighbours.length ? (
                  <ul className="space-y-1.5">
                    {e.attention_neighbours.map((n) => (
                      <li key={n.relation + n.id} className="flex items-center gap-2 rounded-lg border border-line bg-ink-950/40 px-3 py-2 text-xs">
                        {n.type === 'account' ? <Users className="size-3.5 text-brand-300" /> : n.type === 'device' ? <Cpu className="size-3.5 text-cyan" /> : <Globe className="size-3.5 text-violet-300" />}
                        {n.type === 'account' ? <Link to={`/accounts/${n.id}`} className="font-mono text-slate-100 hover:text-brand-300">{n.id}</Link> : <span className="font-mono text-slate-100">{n.id}</span>}
                        <span className="truncate text-slate-500">{n.relation_label}</span>
                        {n.risk != null && <span className="font-mono" style={{ color: riskColor(n.risk) }}>{fmtPct(n.risk)}</span>}
                        <div className="ml-auto flex w-24 items-center gap-1"><div className="h-1.5 flex-1 rounded-full bg-ink-800"><div className="h-full rounded-full bg-gradient-to-r from-brand-500 to-cyan" style={{ width: `${Math.min(100, n.attention * 100)}%` }} /></div><span className="w-9 text-right font-mono text-slate-300">{n.attention.toFixed(2)}</span></div>
                      </li>
                    ))}
                  </ul>
                ) : <Empty title="No attention weights" hint="Attention comes from the GAT model's final layer." />}
                <p className="mt-3 text-[11px] text-slate-500">Attention shows where the model looked, not proof of causation. It is shown alongside the model-free evidence below.</p>
              </Card>
            </div>

            <div className="grid gap-5 xl:grid-cols-3">
              <Card title="Suspicious neighbours" subtitle="Directly linked accounts above the high-risk threshold">
                {e.graph_evidence.suspicious_neighbours.length ? e.graph_evidence.suspicious_neighbours.map((n) => (
                  <Link key={n.account_id + n.link} to={`/explain/${n.account_id}`} className="flex items-center justify-between rounded-lg px-2 py-1.5 text-xs hover:bg-ink-800">
                    <span className="font-mono text-slate-100">{n.account_id}</span><span className="text-slate-500">{n.link}</span><RiskBadge tier={n.risk >= 0.85 ? 'critical' : 'high'} score={n.risk} />
                  </Link>)) : <Empty title="None" hint="No high-risk accounts are directly linked." />}
              </Card>
              <Card title="Devices & IP addresses">
                <div className="space-y-2 text-xs">
                  {[...e.graph_evidence.devices.map((d) => ({ ...d, kind: 'Device' })), ...e.graph_evidence.ips.map((d) => ({ ...d, kind: 'IP' }))].map((d) => (
                    <div key={d.id} className="rounded-lg border border-line bg-ink-950/40 px-3 py-2">
                      <div className="flex items-center justify-between"><span className="font-mono text-slate-200">{d.id}</span>
                        {d.hub ? <Badge tone="slate">hub · {d.accounts} accounts · ignored</Badge> : d.accounts > 1 ? <Badge tone="amber">shared · {d.accounts} accounts</Badge> : <Badge tone="green">private</Badge>}</div>
                      {d.other_accounts.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{d.other_accounts.map((o) => <Link key={o} to={`/accounts/${o}`} className="font-mono text-[10px] text-brand-300 hover:underline">{o}</Link>)}</div>}
                    </div>
                  ))}
                </div>
              </Card>
              <Card title="Transfer counterparties" pad={false}>
                <table className="table-base text-xs"><tbody>{e.graph_evidence.transfer_counterparties.slice(0, 10).map((c) => (
                  <tr key={c.account_id + c.direction}><td><Link to={`/accounts/${c.account_id}`} className="font-mono text-slate-200 hover:text-brand-300">{c.account_id}</Link></td>
                    <td><Badge tone={c.direction === 'out' ? 'violet' : 'cyan'}>{c.direction === 'out' ? 'sent to' : 'received from'}</Badge></td>
                    <td className="text-right font-mono">{c.transfers}×</td><td className="text-right font-mono" style={{ color: riskColor(c.risk) }}>{fmtPct(c.risk)}</td></tr>))}</tbody></table>
              </Card>
            </div>

            <Card title="Complete feature vector" subtitle="Raw values the models received for this account" pad={false}>
              <div className="grid gap-x-6 p-4 text-xs sm:grid-cols-2 xl:grid-cols-3">
                {e.features.map((f) => <div key={f.feature} className="flex justify-between border-b border-line/60 py-1.5"><span className="text-slate-400" title={f.feature}>{f.description}</span><span className="font-mono text-slate-100">{Number.isInteger(f.value) ? f.value : f.value.toFixed(3)}</span></div>)}
              </div>
            </Card>
            <p className="text-xs text-slate-500">{titleCase(e.model)} explanation. Explanations describe the model's behaviour; they are decision support for analysts, not a verdict.</p>
          </>
        )}
    </div>
  )
}
