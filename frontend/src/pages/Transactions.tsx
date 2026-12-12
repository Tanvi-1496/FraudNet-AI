import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, Download, FileUp, Filter, Receipt, Send, Table2, Zap } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AXIS, ChartTooltip, GRID } from '../components/charts'
import { Badge, Button, Card, Drawer, Empty, ErrorBox, Loader, Modal, PageHeader, Pagination, RiskBadge, Select, Stat, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtDate, fmtInt, fmtMoney, fmtPct, titleCase } from '../lib/format'

export interface Tx {
  transaction_id: string; timestamp: string; tx_type: string; src_account?: string; dst_account?: string; merchant_id?: string
  amount: number; channel: string; device_id?: string; ip_id?: string; data_source: string; risk_score: number; risk_tier: string
  reasons: { code: string; label: string }[]; src_risk?: number; dst_risk?: number; scored_at?: string
}
interface Page<T> { items: T[]; page: number; pages: number; total: number }

export function TxTable({ items, onSelect, compact }: { items: Tx[]; onSelect?: (t: Tx) => void; compact?: boolean }) {
  if (!items.length) return <Empty title="No transactions match these filters" />
  return (
    <div className="overflow-x-auto">
      <table className="table-base">
        <thead><tr><th>Transaction</th><th>Time</th><th>Type</th><th>From → To</th><th className="text-right">Amount</th><th>Risk</th>{!compact && <th>Signals</th>}</tr></thead>
        <tbody>
          {items.map((t) => (
            <tr key={t.transaction_id} className="cursor-pointer" onClick={() => onSelect?.(t)}>
              <td className="mono text-slate-200">{t.transaction_id}{t.data_source !== 'synthetic' && <Badge tone="cyan" className="ml-1.5">{t.data_source}</Badge>}</td>
              <td className="whitespace-nowrap text-xs text-slate-400">{fmtDate(t.timestamp)}</td>
              <td><Badge tone={t.tx_type === 'transfer' ? 'brand' : t.tx_type === 'payment' ? 'violet' : 'slate'}>{t.tx_type}</Badge></td>
              <td className="mono whitespace-nowrap text-xs">
                {t.src_account ? <Link onClick={(e) => e.stopPropagation()} to={`/accounts/${t.src_account}`} className="text-slate-300 hover:text-brand-300">{t.src_account}</Link> : <span className="text-slate-600">external</span>}
                <span className="px-1 text-slate-600">→</span>
                {t.dst_account ? <Link onClick={(e) => e.stopPropagation()} to={`/accounts/${t.dst_account}`} className="text-slate-300 hover:text-brand-300">{t.dst_account}</Link> : <span className="text-slate-400">{t.merchant_id ?? 'cash'}</span>}
              </td>
              <td className="text-right font-mono text-slate-100">{fmtMoney(t.amount)}</td>
              <td><RiskBadge tier={t.risk_tier} score={t.risk_score} /></td>
              {!compact && <td className="max-w-[260px]"><div className="flex flex-wrap gap-1">{t.reasons.slice(0, 3).map((r) => <Badge key={r.code} tone="amber">{titleCase(r.code)}</Badge>)}{t.reasons.length > 3 && <Badge>+{t.reasons.length - 3}</Badge>}</div></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function TxDetail({ tx }: { tx: Tx }) {
  const full = useQuery({ queryKey: ['tx', tx.transaction_id], queryFn: () => api.get<Tx>(`/api/transactions/${tx.transaction_id}`) })
  const t = full.data ?? tx
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between"><RiskBadge tier={t.risk_tier} score={t.risk_score} /><span className="text-xs text-slate-500">scored {fmtDate(t.scored_at)}</span></div>
      <div className="grid grid-cols-2 gap-2">
        <Stat label="Amount" value={fmtMoney(t.amount)} /><Stat label="Type" value={titleCase(t.tx_type)} />
        <Stat label="Time" value={fmtDate(t.timestamp)} /><Stat label="Channel" value={titleCase(t.channel)} />
        <Stat label="Sender" value={t.src_account ? <Link className="mono text-brand-300" to={`/accounts/${t.src_account}`}>{t.src_account}</Link> : 'external'} />
        <Stat label="Receiver" value={t.dst_account ? <Link className="mono text-brand-300" to={`/accounts/${t.dst_account}`}>{t.dst_account}</Link> : t.merchant_id ?? '—'} />
        <Stat label="Sender risk" value={fmtPct(t.src_risk)} /><Stat label="Receiver risk" value={fmtPct(t.dst_risk)} />
        <Stat label="Device" value={<span className="mono">{t.device_id ?? '—'}</span>} /><Stat label="IP" value={<span className="mono">{t.ip_id ?? '—'}</span>} />
      </div>
      <div>
        <div className="label mb-2">Why this score</div>
        {t.reasons.length ? (
          <ul className="space-y-1.5">{t.reasons.map((r) => <li key={r.code} className="flex items-center gap-2 rounded-lg border border-amber-400/20 bg-amber-400/5 px-3 py-2 text-sm text-amber-100"><Zap className="size-3.5 text-amber-300" />{r.label}</li>)}</ul>
        ) : <p className="text-sm text-slate-400">No rule signals fired; the score reflects the involved accounts' model risk only.</p>}
        <p className="mt-3 text-[11px] leading-relaxed text-slate-500">Transaction risk = 55% × max(sender, receiver model risk) + 45% × fired rule weights. Rules only use information available at the time of the transaction.</p>
      </div>
    </div>
  )
}

function ScoreForm({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient()
  const [f, setF] = useState({ tx_type: 'transfer', src_account: '', dst_account: '', merchant_id: '', amount: '950', device_id: '', ip_address: '' })
  const m = useMutation({
    mutationFn: () => api.post<{ transaction: Tx; alerts: { title: string; severity: string }[]; processing_seconds: number }>('/api/transactions/score', {
      tx_type: f.tx_type, amount: Number(f.amount),
      src_account: f.src_account || null, dst_account: f.dst_account || null, merchant_id: f.merchant_id || null,
      device_id: f.device_id || null, ip_address: f.ip_address || null,
    }),
    onSuccess: () => { qc.invalidateQueries() },
  })
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })
  const submit = (e: FormEvent) => { e.preventDefault(); m.mutate() }
  const r = m.data
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <label><span className="label">Type</span><select className="input mt-1" value={f.tx_type} onChange={set('tx_type')}>{['transfer', 'payment', 'deposit', 'withdrawal'].map((t) => <option key={t} value={t} className="bg-ink-900">{t}</option>)}</select></label>
        <label><span className="label">Amount (USD)</span><input className="input mt-1" type="number" min="0.01" step="0.01" required value={f.amount} onChange={set('amount')} /></label>
        {f.tx_type !== 'deposit' && <label><span className="label">Sender account</span><input className="input mt-1 font-mono" placeholder="ACC-000123" required value={f.src_account} onChange={set('src_account')} /></label>}
        {(f.tx_type === 'transfer' || f.tx_type === 'deposit') && <label><span className="label">Receiver account</span><input className="input mt-1 font-mono" placeholder="ACC-000456" required value={f.dst_account} onChange={set('dst_account')} /></label>}
        {f.tx_type === 'payment' && <label><span className="label">Merchant</span><input className="input mt-1 font-mono" placeholder="MER-0007" required value={f.merchant_id} onChange={set('merchant_id')} /></label>}
        <label><span className="label">Device ID</span><input className="input mt-1 font-mono" placeholder="optional" value={f.device_id} onChange={set('device_id')} /></label>
        <label><span className="label">IP address</span><input className="input mt-1 font-mono" placeholder="optional, e.g. 10.250.1.9" value={f.ip_address} onChange={set('ip_address')} /></label>
      </div>
      {m.error && <ErrorBox error={m.error} />}
      {r && (
        <div className="space-y-2 rounded-xl border border-line bg-ink-950/50 p-3">
          <div className="flex items-center justify-between"><span className="mono text-sm text-slate-200">{r.transaction.transaction_id}</span><RiskBadge tier={r.transaction.risk_tier} score={r.transaction.risk_score} /></div>
          <div className="flex flex-wrap gap-1">{r.transaction.reasons.map((x) => <Badge key={x.code} tone="amber">{x.label}</Badge>)}</div>
          <div className="text-xs text-slate-400">Graph re-scored in {r.processing_seconds}s · {r.alerts.length ? `${r.alerts.length} alert(s) raised` : 'no alert raised'}</div>
        </div>
      )}
      <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onDone}>Close</Button><Button variant="primary" type="submit" loading={m.isPending} icon={<Send className="size-4" />}>Score transaction</Button></div>
    </form>
  )
}

function UploadForm({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  type UploadResult = { validation: { rows_received: number; rows_valid: number; rows_rejected: number; duplicates_removed: number; rejected_examples: { row: number; reason: string }[]; errors: string[]; missing_values_filled: Record<string, number> }; result: { inserted: number; new_accounts?: number; alerts: unknown[]; processing_seconds?: number } }
  const m = useMutation({
    mutationFn: () => { const fd = new FormData(); fd.append('file', file!); return api.upload<UploadResult>('/api/transactions/upload', fd) },
    onSuccess: () => qc.invalidateQueries(),
  })
  const v = m.data?.validation
  return (
    <div className="space-y-4">
      <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-line-strong bg-ink-950/40 px-4 py-8 text-center hover:border-brand-400"
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); setFile(e.dataTransfer.files[0] ?? null) }}>
        <FileUp className="size-6 text-brand-300" />
        <span className="text-sm text-slate-200">{file ? file.name : 'Drop a CSV here or click to choose'}</span>
        <span className="text-xs text-slate-500">.csv only · max 10 MB / 50,000 rows · validated before anything is stored</span>
        <input type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>Required: <span className="mono">timestamp, tx_type, amount</span> + counterparties for the type.</span>
        <button className="text-brand-300 hover:underline" onClick={() => api.download('/api/transactions/template.csv', 'fraudnet_template.csv')}>Download template</button>
      </div>
      {m.error && <ErrorBox error={m.error} />}
      {v && (
        <div className="space-y-3 rounded-xl border border-line bg-ink-950/50 p-4">
          <div className="grid grid-cols-4 gap-2">
            <Stat label="Received" value={fmtInt(v.rows_received)} /><Stat label="Valid" value={<span className="text-emerald-300">{fmtInt(v.rows_valid)}</span>} />
            <Stat label="Rejected" value={<span className="text-rose-300">{fmtInt(v.rows_rejected)}</span>} /><Stat label="Duplicates" value={fmtInt(v.duplicates_removed)} />
          </div>
          {v.errors.map((e) => <ErrorBox key={e} error={new Error(e)} />)}
          {v.rejected_examples.length > 0 && <div className="max-h-32 overflow-y-auto text-xs text-slate-400">{v.rejected_examples.map((r, i) => <div key={i}>Row {r.row ?? '?'}: {r.reason}</div>)}</div>}
          {m.data!.result.inserted > 0 && <div className="text-sm text-emerald-300">{m.data!.result.inserted} transactions stored and scored in {m.data!.result.processing_seconds}s · {m.data!.result.new_accounts ?? 0} new accounts · {m.data!.result.alerts.length} alerts</div>}
        </div>
      )}
      <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onDone}>Close</Button><Button variant="primary" disabled={!file} loading={m.isPending} onClick={() => m.mutate()} icon={<FileUp className="size-4" />}>Validate & ingest</Button></div>
    </div>
  )
}

function DatasetStats() {
  type Stats = { transactions: number; first: string; last: string; total_value: number; mean_amount: number; max_amount: number; data_is_synthetic: boolean
    by_type: { type: string; count: number; value: number; mean: number }[]; by_source: Record<string, number>; by_channel: Record<string, number>
    weekly: { week: string; start: string; count: number; value: number }[]; amount_histogram: { range: string; count: number }[]
    quality: Record<string, number>; uploads: { id: number; filename: string; rows_received: number; rows_valid: number; created_at: string; uploaded_by: string }[] }
  const q = useQuery({ queryKey: ['tx-stats'], queryFn: () => api.get<Stats>('/api/transactions/stats') })
  if (q.isLoading) return <Loader />
  if (q.error) return <ErrorBox error={q.error} />
  const s = q.data!
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        <Stat label="Transactions" value={fmtInt(s.transactions)} /><Stat label="Total value" value={fmtMoney(s.total_value, true)} />
        <Stat label="Mean amount" value={fmtMoney(s.mean_amount)} /><Stat label="Largest" value={fmtMoney(s.max_amount)} />
        <Stat label="First" value={fmtDate(s.first, false)} /><Stat label="Last" value={fmtDate(s.last, false)} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Weekly volume">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={s.weekly} margin={{ left: -10 }}><CartesianGrid {...GRID} /><XAxis dataKey="start" {...AXIS} tickFormatter={(v) => String(v).slice(5, 10)} minTickGap={20} /><YAxis {...AXIS} />
              <Tooltip content={<ChartTooltip />} /><Bar dataKey="count" name="Transactions" fill="#6366f1" radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Amount distribution">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={s.amount_histogram} margin={{ left: -10 }}><CartesianGrid {...GRID} /><XAxis dataKey="range" {...AXIS} tick={{ fontSize: 9, fill: '#64748b' }} /><YAxis {...AXIS} scale="sqrt" />
              <Tooltip content={<ChartTooltip />} /><Bar dataKey="count" name="Transactions" fill="#22d3ee" radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="By type" pad={false}><table className="table-base"><thead><tr><th>Type</th><th className="text-right">Count</th><th className="text-right">Mean</th></tr></thead>
          <tbody>{s.by_type.map((t) => <tr key={t.type}><td>{titleCase(t.type)}</td><td className="text-right font-mono">{fmtInt(t.count)}</td><td className="text-right font-mono">{fmtMoney(t.mean)}</td></tr>)}</tbody></table></Card>
        <Card title="Data quality report">
          <div className="space-y-2 text-sm">
            {Object.entries(s.quality).map(([k, v]) => <div key={k} className="flex justify-between"><span className="text-slate-400">{titleCase(k)}</span><span className="font-mono">{fmtInt(v)}</span></div>)}
            <div className="border-t border-line pt-2 text-xs text-slate-500">Sources: {Object.entries(s.by_source).map(([k, v]) => `${k} ${fmtInt(v)}`).join(' · ')}</div>
            <div className="text-xs text-slate-500">Channels: {Object.entries(s.by_channel).map(([k, v]) => `${k} ${fmtInt(v)}`).join(' · ')}</div>
          </div>
        </Card>
        <Card title="Upload history" pad={false}>
          {s.uploads.length ? <ul className="divide-y divide-line">{s.uploads.map((u) => <li key={u.id} className="px-5 py-2.5 text-xs"><div className="text-slate-200">{u.filename}</div><div className="text-slate-500">{u.rows_valid}/{u.rows_received} valid · {u.uploaded_by} · {fmtDate(u.created_at)}</div></li>)}</ul>
            : <Empty title="No uploads yet" hint="CSV uploads and their validation reports appear here." />}
        </Card>
      </div>
    </div>
  )
}

export default function Transactions() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const [tab, setTab] = useState<'explore' | 'dataset'>('explore')
  const [sel, setSel] = useState<Tx | null>(null)
  const [modal, setModal] = useState<'score' | 'upload' | null>(null)
  const get = (k: string, d = '') => params.get(k) ?? d
  const set = (k: string, v: string) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); if (k !== 'page') p.delete('page'); setParams(p) }
  const filters = { q: get('q'), tx_type: get('tx_type'), min_risk: get('min_risk'), source: get('source'), account: get('account'), date_from: get('date_from'), date_to: get('date_to'),
    sort: get('sort', 'timestamp'), order: get('order', 'desc'), page: get('page', '1'), page_size: 25 }
  const q = useQuery({ queryKey: ['txs', filters], queryFn: () => api.get<Page<Tx>>('/api/transactions', filters), placeholderData: (p) => p })

  return (
    <div className="space-y-5">
      <PageHeader icon={<Receipt className="size-5" />} title="Transaction Explorer" subtitle="Search, filter and score transactions. Uploaded and live transactions are scored in micro-batches."
        actions={<>
          <Tabs value={tab} onChange={setTab} tabs={[{ id: 'explore', label: 'Explorer', icon: <Table2 className="size-3.5" /> }, { id: 'dataset', label: 'Dataset', icon: <BarChart3 className="size-3.5" /> }]} />
          {can('analyst') && <Button onClick={() => setModal('upload')} icon={<FileUp className="size-4" />}>Upload CSV</Button>}
          {can('analyst') && <Button variant="primary" onClick={() => setModal('score')} icon={<Zap className="size-4" />}>Score transaction</Button>}
        </>} />
      {tab === 'dataset' ? <DatasetStats /> : (
        <Card pad={false}>
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <Filter className="size-4 text-slate-500" />
            <input className="input w-56" placeholder="ID, account or merchant" defaultValue={filters.q} onKeyDown={(e) => e.key === 'Enter' && set('q', (e.target as HTMLInputElement).value)} aria-label="Search transactions" />
            <Select ariaLabel="Type" className="w-36" value={filters.tx_type} onChange={(v) => set('tx_type', v)} options={[{ value: '', label: 'All types' }, ...['transfer', 'payment', 'deposit', 'withdrawal'].map((t) => ({ value: t, label: titleCase(t) }))]} />
            <Select ariaLabel="Minimum risk" className="w-36" value={filters.min_risk} onChange={(v) => set('min_risk', v)} options={[{ value: '', label: 'Any risk' }, { value: '0.3', label: 'Risk ≥ 30%' }, { value: '0.5', label: 'Risk ≥ 50%' }, { value: '0.6', label: 'Risk ≥ 60%' }, { value: '0.75', label: 'Risk ≥ 75%' }]} />
            <Select ariaLabel="Source" className="w-36" value={filters.source} onChange={(v) => set('source', v)} options={[{ value: '', label: 'All sources' }, { value: 'synthetic', label: 'Synthetic' }, { value: 'upload', label: 'Uploaded' }, { value: 'live', label: 'Live scored' }]} />
            <input type="date" className="input w-40" value={filters.date_from.slice(0, 10)} onChange={(e) => set('date_from', e.target.value)} aria-label="From date" />
            <input type="date" className="input w-40" value={filters.date_to.slice(0, 10)} onChange={(e) => set('date_to', e.target.value ? `${e.target.value}T23:59:59` : '')} aria-label="To date" />
            <Select ariaLabel="Sort" className="w-40" value={`${filters.sort}:${filters.order}`} onChange={(v) => { const [s, o] = v.split(':'); const p = new URLSearchParams(params); p.set('sort', s); p.set('order', o); p.delete('page'); setParams(p) }}
              options={[{ value: 'timestamp:desc', label: 'Newest first' }, { value: 'risk_score:desc', label: 'Highest risk' }, { value: 'amount:desc', label: 'Largest amount' }, { value: 'timestamp:asc', label: 'Oldest first' }]} />
            {filters.account && <Badge tone="brand">account {filters.account} <button onClick={() => set('account', '')} aria-label="Clear account filter">×</button></Badge>}
            <div className="ml-auto flex gap-2">
              {[...params.keys()].length > 0 && <Button size="sm" variant="ghost" onClick={() => setParams(new URLSearchParams())}>Reset</Button>}
              {can('analyst') && <Button size="sm" icon={<Download className="size-3.5" />} onClick={() => api.download('/api/transactions/export.csv', 'fraudnet_transactions.csv', { q: filters.q, tx_type: filters.tx_type, min_risk: filters.min_risk, account: filters.account })}>Export</Button>}
            </div>
          </div>
          {q.isLoading ? <Loader /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
            <>
              <TxTable items={q.data!.items} onSelect={setSel} />
              <Pagination page={q.data!.page} pages={q.data!.pages} total={q.data!.total} onPage={(p) => set('page', String(p))} />
            </>
          )}
        </Card>
      )}
      <Drawer open={!!sel} onClose={() => setSel(null)} title={<span className="mono">{sel?.transaction_id}</span>}>{sel && <TxDetail tx={sel} />}</Drawer>
      <Modal open={modal === 'score'} onClose={() => setModal(null)} title="Score a new transaction">{modal === 'score' && <ScoreForm onDone={() => setModal(null)} />}</Modal>
      <Modal open={modal === 'upload'} onClose={() => setModal(null)} title="Upload transactions (CSV)" wide>{modal === 'upload' && <UploadForm onDone={() => setModal(null)} />}</Modal>
    </div>
  )
}
