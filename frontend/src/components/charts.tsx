import type { ReactNode } from 'react'

export const AXIS = { stroke: '#475569', fontSize: 11, tickLine: false, axisLine: false } as const
export const GRID = { stroke: '#1e2a5a', strokeDasharray: '3 3', vertical: false } as const

export function ChartTooltip({ active, payload, label, formatter }: {
  active?: boolean; payload?: { name?: string; value?: number | string; color?: string; dataKey?: string | number }[]; label?: ReactNode
  formatter?: (v: number | string, name: string) => ReactNode
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-line-strong bg-ink-900/95 px-3 py-2 text-xs shadow-xl backdrop-blur">
      {label != null && <div className="mb-1 font-medium text-slate-200">{label}</div>}
      {payload.map((p, i) => (
        <div key={i} className="flex items-center gap-2 text-slate-300">
          <span className="size-2 rounded-full" style={{ background: p.color }} />
          <span className="text-slate-400">{p.name}</span>
          <span className="ml-auto pl-3 font-mono text-slate-100">{formatter ? formatter(p.value ?? '', String(p.name)) : typeof p.value === 'number' ? p.value.toLocaleString('en-GB') : p.value}</span>
        </div>
      ))}
    </div>
  )
}
