// One source of truth for inspection workflow status labels and colours.
//
//   color — the strong shade: status dots, and solid badges with white text
//   bg    — the pale tint behind a soft badge
//   text  — readable text colour on `bg`
//
// "postponed" is not a stored status: it is a booked job (created/assigned)
// with no date. It is listed here so filters and badges can colour it.

export const STATUSES = {
  created:    { label: 'Created',    color: '#64748b', bg: '#f1f5f9', text: '#475569' },
  assigned:   { label: 'Assigned',   color: '#3b82f6', bg: '#eff6ff', text: '#1d4ed8' },
  active:     { label: 'Active',     color: '#0d9488', bg: '#f0fdfa', text: '#0f766e' },
  processing: { label: 'Processing', color: '#f59e0b', bg: '#fffbeb', text: '#b45309' },
  review:     { label: 'Review',     color: '#8b5cf6', bg: '#f5f3ff', text: '#6d28d9' },
  complete:   { label: 'Complete',   color: '#16a34a', bg: '#f0fdf4', text: '#15803d' },
  postponed:  { label: 'Postponed',  color: '#f97316', bg: '#fff7ed', text: '#c2410c' },
}

// The real workflow, in order (no "postponed").
export const STATUS_ORDER = ['created', 'assigned', 'active', 'processing', 'review', 'complete']

const UNKNOWN = { label: '', color: '#94a3b8', bg: '#f1f5f9', text: '#475569' }

export function statusInfo(key) {
  const s = STATUSES[key]
  if (s) return s
  return { ...UNKNOWN, label: (key || '').replace(/_/g, ' ') }
}

// Strong colour per status, e.g. { created: '#64748b', ... }
export const STATUS_COLORS = Object.fromEntries(
  Object.entries(STATUSES).map(([k, v]) => [k, v.color]),
)
