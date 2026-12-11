// Display helpers shared by the inspection page and its cards.

export function formatUKDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

export function formatLongDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}

const TYPE_LABELS = {
  check_in: 'Check In',
  check_out: 'Check Out',
  inventory: 'Inventory',
  interim: 'Interim',
  midterm: 'Midterm',
  damage_report: 'Damage Report',
  heads_up: 'Heads Up',
}
export function typeLabel(type) {
  return TYPE_LABELS[type] || (type || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
}

function toHHMM(m) {
  const wrapped = ((m % 1440) + 1440) % 1440
  return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`
}

// Check In / Inventory: the specific time booked is the check-in time, and the
// clerk must arrive earlier based on job size (1hr for 1-2 beds, 2hr for 3+).
// Check Out (and everything else): the specific time is the clerk's arrival.
// Mirrors the calendar block logic in InspectionsView.vue.
export function describeTime(pref, inspectionType, bedrooms) {
  if (!pref || pref === 'anytime') return 'Anytime'
  if (pref === 'am') return 'AM (morning)'
  if (pref === 'pm') return 'PM (afternoon)'
  if (pref.startsWith('specific:')) {
    const [, time] = pref.split(':')
    const [h, m] = time.split('_')
    const mins = Number(h) * 60 + Number(m)
    const duration = Number(bedrooms) >= 3 ? 120 : 60
    if (['check_in', 'inventory'].includes(inspectionType)) {
      return `Arrive ${toHHMM(mins - duration)} · Check-in ${toHHMM(mins)}`
    }
    return `Arrive ${toHHMM(mins)}`
  }
  return 'Anytime'
}

// Preview shown in the date & time modal while choosing a specific time.
export function describeSchedule(hour, minute, inspectionType, bedrooms) {
  const mins = Number(hour) * 60 + Number(minute)
  const duration = Number(bedrooms) >= 3 ? 120 : 60
  if (['check_in', 'inventory'].includes(inspectionType)) {
    return `Clerk arrives ${toHHMM(mins - duration)} — check-in at ${toHHMM(mins)}`
  }
  return `Clerk arrives ${toHHMM(mins)} — job runs until ${toHHMM(mins + duration)}`
}

export function formatMoney(v) {
  if (v === null || v === undefined || v === '') return ''
  return `£${Number(v).toFixed(2)}`
}
