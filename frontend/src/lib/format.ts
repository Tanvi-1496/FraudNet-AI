export const fmtInt = (n?: number | null) => (n == null ? '—' : Math.round(n).toLocaleString('en-GB'))

export function fmtMoney(n?: number | null, compact = false) {
  if (n == null) return '—'
  return new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'USD',
    notation: compact ? 'compact' : 'standard',
    maximumFractionDigits: compact ? 1 : 2,
  }).format(n)
}

export const fmtPct = (n?: number | null, digits = 0) => (n == null ? '—' : `${(n * 100).toFixed(digits)}%`)
export const fmtNum = (n?: number | null, digits = 3) => (n == null ? '—' : n.toFixed(digits))

export function fmtDate(s?: string | null, withTime = true) {
  if (!s) return '—'
  const d = new Date(s)
  return d.toLocaleString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
  })
}

export const titleCase = (s: string) =>
  s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).replace(/\b(Ip|Kyc|Id|Psi|Auc)\b/g, (w) => w.toUpperCase())

export type Tier = 'low' | 'medium' | 'high' | 'critical'
export const TIER_COLOR: Record<Tier, string> = {
  low: '#34d399',
  medium: '#fbbf24',
  high: '#fb923c',
  critical: '#f43f5e',
}
export function riskColor(score: number, high = 0.5) {
  if (score >= 0.85) return TIER_COLOR.critical
  if (score >= high) return TIER_COLOR.high
  if (score >= high / 2) return TIER_COLOR.medium
  return TIER_COLOR.low
}

/** Consistent categorical colours for the five models across every chart. */
export const MODEL_COLORS: Record<string, string> = {
  logistic_regression: '#94a3b8',
  random_forest: '#22d3ee',
  random_forest_graph: '#3b82f6',
  graphsage: '#8b5cf6',
  gat: '#f472b6',
}
