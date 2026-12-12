import { useQuery } from '@tanstack/react-query'
import { UserSearch } from 'lucide-react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Badge, Card, ErrorBox, Loader, PageHeader, Pagination, RiskBadge, Select } from '../components/ui'
import { api } from '../lib/api'
import { MODEL_COLORS, fmtDate, titleCase } from '../lib/format'

interface Acc { account_id: string; customer_id?: string; account_type: string; opened_at: string; risk_score: number; risk_tier: string; model_scores: Record<string, number>; split?: string; data_source: string }

export default function Accounts() {
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const get = (k: string, d = '') => params.get(k) ?? d
  const set = (k: string, v: string) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); if (k !== 'page') p.delete('page'); setParams(p) }
  const f = { q: get('q'), tier: get('tier'), account_type: get('account_type'), sort: get('sort', 'risk_score'), order: get('order', 'desc'), page: get('page', '1'), page_size: 25 }
  const q = useQuery({ queryKey: ['accounts', f], queryFn: () => api.get<{ items: Acc[]; page: number; pages: number; total: number }>('/api/accounts', f), placeholderData: (p) => p })
  return (
    <div className="space-y-5">
      <PageHeader icon={<UserSearch className="size-5" />} title="Account Risk Profiling" subtitle="Every monitored account with its production-model risk and the scores of all five models" />
      <Card pad={false}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
          <input className="input w-60 font-mono" placeholder="Account or customer ID" defaultValue={f.q} onKeyDown={(e) => e.key === 'Enter' && set('q', (e.target as HTMLInputElement).value)} aria-label="Search accounts" />
          <Select ariaLabel="Tier" className="w-36" value={f.tier} onChange={(v) => set('tier', v)} options={[{ value: '', label: 'All tiers' }, ...['critical', 'high', 'medium', 'low'].map((t) => ({ value: t, label: titleCase(t) }))]} />
          <Select ariaLabel="Account type" className="w-36" value={f.account_type} onChange={(v) => set('account_type', v)} options={[{ value: '', label: 'All types' }, { value: 'personal', label: 'Personal' }, { value: 'business', label: 'Business' }]} />
          <Select ariaLabel="Sort" className="w-44" value={`${f.sort}:${f.order}`} onChange={(v) => { const [s, o] = v.split(':'); const p = new URLSearchParams(params); p.set('sort', s); p.set('order', o); setParams(p) }}
            options={[{ value: 'risk_score:desc', label: 'Highest risk' }, { value: 'risk_score:asc', label: 'Lowest risk' }, { value: 'opened_at:desc', label: 'Newest accounts' }, { value: 'account_id:asc', label: 'Account ID' }]} />
        </div>
        {q.isLoading ? <Loader /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
          <>
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead><tr><th>Account</th><th>Customer</th><th>Type</th><th>Opened</th><th>Risk</th><th>All-model scores</th><th>Split</th></tr></thead>
                <tbody>{q.data!.items.map((a) => (
                  <tr key={a.account_id} className="cursor-pointer" onClick={() => nav(`/accounts/${a.account_id}`)}>
                    <td className="mono text-slate-100">{a.account_id}{a.data_source !== 'synthetic' && <Badge tone="cyan" className="ml-1.5">{a.data_source}</Badge>}</td>
                    <td className="mono text-xs text-slate-400">{a.customer_id ?? '—'}</td>
                    <td className="text-xs">{titleCase(a.account_type)}</td>
                    <td className="text-xs text-slate-400">{fmtDate(a.opened_at, false)}</td>
                    <td><RiskBadge tier={a.risk_tier} score={a.risk_score} /></td>
                    <td><div className="flex h-5 items-end gap-0.5" title={Object.entries(a.model_scores).map(([k, v]) => `${k}: ${(v * 100).toFixed(0)}%`).join('\n')}>
                      {Object.entries(a.model_scores).map(([k, v]) => <span key={k} className="w-2.5 rounded-sm" style={{ height: `${Math.max(8, v * 100)}%`, background: MODEL_COLORS[k] }} />)}
                    </div></td>
                    <td><Badge tone={a.split === 'test' ? 'cyan' : a.split === 'val' ? 'violet' : 'slate'}>{a.split ?? 'new'}</Badge></td>
                  </tr>))}</tbody>
              </table>
            </div>
            <Pagination page={q.data!.page} pages={q.data!.pages} total={q.data!.total} onPage={(p) => set('page', String(p))} />
          </>
        )}
      </Card>
      <p className="text-xs text-slate-500">Split shows which temporal evaluation split an account belongs to. Scores for training-period accounts are in-sample; test-period scores are out-of-sample.</p>
    </div>
  )
}
