import { useQuery } from '@tanstack/react-query'
import { Activity, FlaskConical, Gauge, Layers, ShieldCheck } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS, ChartTooltip, GRID } from '../components/charts'
import { Badge, Card, ErrorBox, Loader, PageHeader, Select, Stat, SyntheticBanner, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { MODEL_COLORS, fmtDate, fmtInt, fmtNum, fmtPct, titleCase } from '../lib/format'

interface Metrics { n: number; positives: number; threshold: number; precision: number; recall: number; f1: number; pr_auc: number; roc_auc: number
  false_positive_rate: number; false_negative_rate: number; confusion_matrix: { tn: number; fp: number; fn: number; tp: number }; baseline_pr_auc: number
  pr_curve?: { x: number; y: number }[]; roc_curve?: { x: number; y: number }[] }
interface Model { name: string; label: string; family: string; features: string; imbalance: string; threshold: number; train_seconds: number
  hyperparameters: Record<string, unknown>; validation: Metrics; test: Metrics; feature_importance?: { feature: string; importance: number; kind: string }[]
  training_history?: { epoch: number; loss: number; val_pr_auc: number }[] }
interface RingEval { true_rings: number; detected_rings: number; ring_precision: number | null; ring_recall: number | null; member_precision: number | null; member_recall: number | null; match_rule: string }
interface Lab { run_id: string; created_at: string; splits: Record<string, { accounts: number; fraud: number; fraud_rate: number; cutoff: string | null }>
  selection_rule: string; production_model: string; trained_production_model: string; models: Model[]
  ring_detection?: { all_rings: RingEval; test_period_rings: RingEval; note: string }; config: { gnn: Record<string, number>; split: Record<string, number> } }
interface Drift { reference_accounts: number; current_accounts: number; features: { feature: string; description: string; psi: number; status: string; reference_mean: number; current_mean: number }[]; rule: string; note: string }

function mergeCurves(models: Model[], key: 'pr_curve' | 'roc_curve') {
  const rows: Record<string, number>[] = []
  models.forEach((m) => (m.test[key] ?? []).forEach((p) => rows.push({ x: p.x, [m.name]: p.y })))
  return rows.sort((a, b) => a.x - b.x)
}

export default function ModelLab() {
  const [tab, setTab] = useState<'compare' | 'detail' | 'rings' | 'drift'>('compare')
  const [split, setSplit] = useState<'test' | 'validation'>('test')
  const [focus, setFocus] = useState('graphsage')
  const q = useQuery({ queryKey: ['models'], queryFn: () => api.get<Lab>('/api/models') })
  const drift = useQuery({ queryKey: ['drift'], queryFn: () => api.get<Drift>('/api/models/drift'), enabled: tab === 'drift' })
  const pr = useMemo(() => (q.data ? mergeCurves(q.data.models, 'pr_curve') : []), [q.data])
  const roc = useMemo(() => (q.data ? mergeCurves(q.data.models, 'roc_curve') : []), [q.data])
  if (q.isLoading) return <Loader />
  if (q.error) return <ErrorBox error={q.error} />
  const d = q.data!
  const fm = d.models.find((m) => m.name === focus) ?? d.models[0]
  const best = Math.max(...d.models.map((m) => m.test.pr_auc))

  return (
    <div className="space-y-5">
      <PageHeader icon={<FlaskConical className="size-5" />} title="Model Comparison Laboratory"
        subtitle={<>Run <span className="mono">{d.run_id}</span> · trained {fmtDate(d.created_at)} · every number below comes from this evaluation run</>}
        actions={<><SyntheticBanner /><Tabs value={tab} onChange={setTab} tabs={[{ id: 'compare', label: 'Comparison' }, { id: 'detail', label: 'Model detail' }, { id: 'rings', label: 'Ring detection' }, { id: 'drift', label: 'Drift monitor' }]} /></>} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {(['train', 'val', 'test'] as const).map((s) => (
          <Stat key={s} label={`${s === 'val' ? 'Validation' : titleCase(s)} split`} value={<>{fmtInt(d.splits[s].accounts)} accounts · <span className="text-rose-300">{d.splits[s].fraud} fraud ({fmtPct(d.splits[s].fraud_rate, 1)})</span></>} />
        ))}
        <Stat label="Production model" value={<>{d.models.find((m) => m.name === d.production_model)?.label} <Badge tone="brand">best val PR-AUC</Badge></>} />
      </div>

      {tab === 'compare' && (
        <>
          <Card title="Performance comparison" subtitle="Fraud class metrics at the threshold chosen on validation (max F1)"
            actions={<Tabs value={split} onChange={setSplit} tabs={[{ id: 'test', label: 'Test (held out)' }, { id: 'validation', label: 'Validation' }]} />} pad={false}>
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead><tr><th>Model</th><th>Family</th><th className="text-right">PR-AUC</th><th className="text-right">ROC-AUC</th><th className="text-right">Precision</th><th className="text-right">Recall</th><th className="text-right">F1</th><th className="text-right">FPR</th><th className="text-right">FNR</th><th className="text-right">Threshold</th><th className="text-right">Train time</th></tr></thead>
                <tbody>{d.models.map((m) => { const s = m[split]; return (
                  <tr key={m.name} className="cursor-pointer" onClick={() => { setFocus(m.name); setTab('detail') }}>
                    <td><span className="flex items-center gap-2 font-medium text-slate-100"><span className="size-2.5 rounded-full" style={{ background: MODEL_COLORS[m.name] }} />{m.label}{m.name === d.production_model && <Badge tone="brand">production</Badge>}</span></td>
                    <td className="text-xs text-slate-400">{m.family}</td>
                    <td className="text-right font-mono font-semibold" style={{ color: split === 'test' && m.test.pr_auc === best ? '#34d399' : undefined }}>{fmtNum(s.pr_auc)}</td>
                    <td className="text-right font-mono">{fmtNum(s.roc_auc)}</td><td className="text-right font-mono">{fmtNum(s.precision)}</td>
                    <td className="text-right font-mono">{fmtNum(s.recall)}</td><td className="text-right font-mono">{fmtNum(s.f1)}</td>
                    <td className="text-right font-mono">{fmtPct(s.false_positive_rate, 1)}</td><td className="text-right font-mono">{fmtPct(s.false_negative_rate, 1)}</td>
                    <td className="text-right font-mono text-slate-400">{fmtNum(m.threshold)}</td><td className="text-right text-xs text-slate-400">{m.train_seconds}s</td>
                  </tr>) })}</tbody>
              </table>
            </div>
            <div className="border-t border-line px-5 py-3 text-xs text-slate-400">{d.selection_rule} Random-classifier PR-AUC on test = fraud rate ({fmtNum(d.models[0].test.baseline_pr_auc)}). With {d.splits.test.fraud} test fraud accounts, differences of ~0.01 are within noise.</div>
          </Card>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card title="Precision–recall curves (test)" subtitle="The key curve for imbalanced fraud data">
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={pr} margin={{ left: -10 }}>
                  <CartesianGrid {...GRID} vertical />
                  <XAxis type="number" dataKey="x" domain={[0, 1]} {...AXIS} label={{ value: 'Recall', position: 'insideBottom', offset: -2, fill: '#64748b', fontSize: 11 }} />
                  <YAxis domain={[0, 1]} {...AXIS} />
                  <Tooltip content={<ChartTooltip formatter={(v) => Number(v).toFixed(3)} />} labelFormatter={(v) => `Recall ${Number(v).toFixed(2)}`} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {d.models.map((m) => <Line key={m.name} dataKey={m.name} name={m.label} stroke={MODEL_COLORS[m.name]} dot={false} strokeWidth={2} connectNulls type="stepAfter" />)}
                </LineChart>
              </ResponsiveContainer>
            </Card>
            <Card title="ROC curves (test)">
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={roc} margin={{ left: -10 }}>
                  <CartesianGrid {...GRID} vertical />
                  <XAxis type="number" dataKey="x" domain={[0, 1]} {...AXIS} label={{ value: 'False positive rate', position: 'insideBottom', offset: -2, fill: '#64748b', fontSize: 11 }} />
                  <YAxis domain={[0, 1]} {...AXIS} />
                  <Tooltip content={<ChartTooltip formatter={(v) => Number(v).toFixed(3)} />} labelFormatter={(v) => `FPR ${Number(v).toFixed(3)}`} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {d.models.map((m) => <Line key={m.name} dataKey={m.name} name={m.label} stroke={MODEL_COLORS[m.name]} dot={false} strokeWidth={2} connectNulls />)}
                </LineChart>
              </ResponsiveContainer>
            </Card>
          </div>

          <Card title="Confusion matrices (test set)">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
              {d.models.map((m) => { const c = m.test.confusion_matrix; return (
                <div key={m.name} className="rounded-xl border border-line bg-ink-950/40 p-3">
                  <div className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-200"><span className="size-2 rounded-full" style={{ background: MODEL_COLORS[m.name] }} />{m.label}</div>
                  <div className="grid grid-cols-2 gap-1 text-center text-xs">
                    <div className="rounded-md bg-emerald-500/10 p-2"><div className="font-mono text-base text-emerald-300">{c.tn}</div><div className="text-[10px] text-slate-500">true neg.</div></div>
                    <div className="rounded-md bg-amber-500/10 p-2"><div className="font-mono text-base text-amber-300">{c.fp}</div><div className="text-[10px] text-slate-500">false pos.</div></div>
                    <div className="rounded-md bg-rose-500/10 p-2"><div className="font-mono text-base text-rose-300">{c.fn}</div><div className="text-[10px] text-slate-500">missed fraud</div></div>
                    <div className="rounded-md bg-brand-500/15 p-2"><div className="font-mono text-base text-brand-300">{c.tp}</div><div className="text-[10px] text-slate-500">caught fraud</div></div>
                  </div>
                </div>) })}
            </div>
          </Card>
        </>
      )}

      {tab === 'detail' && (
        <>
          <div className="flex items-center gap-3"><Select ariaLabel="Model" className="w-72" value={fm.name} onChange={setFocus} options={d.models.map((m) => ({ value: m.name, label: m.label }))} />
            <Badge tone="violet">{fm.family}</Badge><Badge tone="cyan">{fm.imbalance}</Badge></div>
          <div className="grid gap-5 xl:grid-cols-[1fr_1.3fr]">
            <Card title={<span className="flex items-center gap-2"><Layers className="size-4" />Configuration</span>}>
              <div className="space-y-2 text-sm">
                <Row k="Inputs" v={fm.features} /><Row k="Imbalance handling" v={fm.imbalance} /><Row k="Decision threshold" v={fmtNum(fm.threshold)} />
                {Object.entries(fm.hyperparameters ?? {}).map(([k, v]) => <Row key={k} k={titleCase(k)} v={String(v)} />)}
              </div>
            </Card>
            {fm.feature_importance ? (
              <Card title="Global feature importance" subtitle={fm.feature_importance[0]?.kind}>
                <ResponsiveContainer width="100%" height={380}>
                  <BarChart data={fm.feature_importance.slice(0, 15).map((f) => ({ ...f, abs: Math.abs(f.importance) })).reverse()} layout="vertical" margin={{ left: 20, right: 20 }}>
                    <XAxis type="number" {...AXIS} /><YAxis type="category" dataKey="feature" width={170} {...AXIS} tick={{ fill: '#cbd5e1', fontSize: 10 }} />
                    <Tooltip content={<ChartTooltip formatter={(v) => Number(v).toFixed(4)} />} />
                    <Bar dataKey="importance" name="Importance" radius={4}>{fm.feature_importance.slice(0, 15).reverse().map((f) => <Cell key={f.feature} fill={f.importance >= 0 ? MODEL_COLORS[fm.name] : '#34d399'} />)}</Bar>
                  </BarChart>
                </ResponsiveContainer>
              </Card>
            ) : (
              <Card title={<span className="flex items-center gap-2"><Activity className="size-4" />Training curve</span>} subtitle="Focal loss and validation PR-AUC (early stopping on validation)">
                <ResponsiveContainer width="100%" height={340}>
                  <LineChart data={fm.training_history} margin={{ left: -6 }}>
                    <CartesianGrid {...GRID} /><XAxis dataKey="epoch" {...AXIS} /><YAxis yAxisId="l" {...AXIS} /><YAxis yAxisId="r" orientation="right" domain={[0, 1]} {...AXIS} />
                    <Tooltip content={<ChartTooltip formatter={(v) => Number(v).toFixed(4)} />} /><Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line yAxisId="l" dataKey="loss" name="Train loss" stroke="#94a3b8" dot={false} strokeWidth={2} />
                    <Line yAxisId="r" dataKey="val_pr_auc" name="Val PR-AUC" stroke={MODEL_COLORS[fm.name]} dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </Card>
            )}
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {(['validation', 'test'] as const).map((s) => (
              <Card key={s} title={`${titleCase(s)} metrics`}>
                <div className="grid grid-cols-3 gap-2">
                  {(['pr_auc', 'roc_auc', 'precision', 'recall', 'f1', 'false_positive_rate'] as const).map((k) => <Stat key={k} label={k.replace(/_/g, ' ')} value={fmtNum(fm[s][k])} />)}
                </div>
              </Card>
            ))}
          </div>
        </>
      )}

      {tab === 'rings' && d.ring_detection && (
        <div className="grid gap-5 lg:grid-cols-2">
          {([['all_rings', 'All ground-truth rings'], ['test_period_rings', 'Test-period rings (out-of-sample)']] as const).map(([k, title]) => { const r = d.ring_detection![k]; return (
            <Card key={k} title={<span className="flex items-center gap-2"><ShieldCheck className="size-4 text-emerald-300" />{title}</span>} subtitle={r.match_rule}>
              <div className="grid grid-cols-2 gap-2">
                <Stat label="True rings" value={r.true_rings} /><Stat label="Detected rings" value={r.detected_rings} />
                <Stat label="Ring precision" value={fmtPct(r.ring_precision, 1)} /><Stat label="Ring recall" value={fmtPct(r.ring_recall, 1)} />
                <Stat label="Member precision" value={fmtPct(r.member_precision, 1)} /><Stat label="Member recall" value={fmtPct(r.member_recall, 1)} />
              </div>
            </Card>) })}
          <p className="text-xs text-slate-400 lg:col-span-2">{d.ring_detection.note}</p>
        </div>
      )}

      {tab === 'drift' && (drift.isLoading ? <Loader /> : drift.data && (
        <Card title={<span className="flex items-center gap-2"><Gauge className="size-4" />Feature drift (Population Stability Index)</span>}
          subtitle={`${fmtInt(drift.data.reference_accounts)} training-snapshot accounts vs ${fmtInt(drift.data.current_accounts)} accounts active in the last 30 days · ${drift.data.rule}`} pad={false}>
          <table className="table-base">
            <thead><tr><th>Feature</th><th className="w-1/3">PSI</th><th>Status</th><th className="text-right">Reference mean</th><th className="text-right">Current mean</th></tr></thead>
            <tbody>{drift.data.features.map((f) => (
              <tr key={f.feature}><td><div className="text-slate-200">{f.description}</div><div className="mono text-slate-500">{f.feature}</div></td>
                <td><div className="flex items-center gap-2"><div className="h-1.5 flex-1 rounded-full bg-ink-800"><div className="h-full rounded-full" style={{ width: `${Math.min(100, f.psi * 200)}%`, background: f.status === 'significant' ? '#f43f5e' : f.status === 'moderate' ? '#fbbf24' : '#34d399' }} /></div><span className="w-12 font-mono text-xs">{f.psi.toFixed(3)}</span></div></td>
                <td><Badge tone={f.status === 'significant' ? 'rose' : f.status === 'moderate' ? 'amber' : 'green'}>{f.status}</Badge></td>
                <td className="text-right font-mono text-xs">{f.reference_mean.toFixed(3)}</td><td className="text-right font-mono text-xs">{f.current_mean.toFixed(3)}</td></tr>))}</tbody>
          </table>
          <div className="border-t border-line px-5 py-3 text-xs text-slate-400">{drift.data.note}</div>
        </Card>
      ))}
    </div>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between gap-4 border-b border-line/60 pb-1.5"><span className="text-slate-400">{k}</span><span className="text-right font-mono text-xs text-slate-100">{v}</span></div>
}
