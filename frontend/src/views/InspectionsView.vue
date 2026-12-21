<script setup>
import DatePicker from '../components/ui/DatePicker.vue'
import { ref, shallowRef, onMounted, computed, watch, nextTick, defineAsyncComponent } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '../services/api'
import { useToast } from '../composables/useToast'
import { useAuthStore } from '../stores/auth'
import PdfImportModal from '../components/PdfImportModal.vue'
import { usePersistedFilters } from '../composables/usePersistedFilters'
import { useUnavailableUsers, timePrefFromForm } from '../composables/useUnavailableUsers'
import { STATUS_COLORS } from '../constants/status'

const toast = useToast()
const authStore = useAuthStore()

// FullCalendar (+ plugins) is only needed for the calendar tab, which isn't
// the default view — load it on demand instead of bundling it into every
// visit to the Inspections page.
const FullCalendar = defineAsyncComponent(() => import('@fullcalendar/vue3').then(m => m.default))
const calendarPlugins = shallowRef([])

async function ensureCalendarPlugins() {
  if (calendarPlugins.value.length) return
  const [dayGrid, timeGrid, interaction] = await Promise.all([
    import('@fullcalendar/daygrid'),
    import('@fullcalendar/timegrid'),
    import('@fullcalendar/interaction'),
  ])
  calendarPlugins.value = [dayGrid.default, timeGrid.default, interaction.default]
}

const router = useRouter()
const route  = useRoute()

const activeTab = ref(localStorage.getItem('inspections_view') || 'list')
const calendarView = ref('dayGridMonth')
watch(activeTab, val => {
  localStorage.setItem('inspections_view', val)
  hideEventPopup()
  if (val === 'calendar') {
    ensureCalendarPlugins()
    // Give FullCalendar time to mount before reading title
    setTimeout(() => {
      if (calendarRef.value) calendarTitle.value = calendarRef.value.getApi().view.title
    }, 100)
  }
})
const calendarRef = ref(null)

// Grid density picker — a target column count at the current width, not a hard lock;
// the grid still reflows responsively via auto-fill as the window resizes (see
// .inspections-list.grid-cols-N rules). Same ad-hoc localStorage pattern as activeTab above.
const gridCols = ref(Number(localStorage.getItem('inspections_grid_cols')) || 4)
function setGridCols(n) {
  gridCols.value = n
  localStorage.setItem('inspections_grid_cols', n)
}
const selectedDate        = ref('')
const selectedDateDisplay = ref('')  // DD/MM/YYYY for display
const conductDateDisplay  = ref('')  // DD/MM/YYYY for Add Inspection form

function onDateDisplayInput(e) {
  let v = e.target.value.replace(/[^0-9]/g, '')
  if (v.length > 2) v = v.slice(0,2) + '/' + v.slice(2)
  if (v.length > 5) v = v.slice(0,5) + '/' + v.slice(5,9)
  selectedDateDisplay.value = v
  if (v.length === 10) {
    const [dd, mm, yyyy] = v.split('/')
    selectedDate.value = `${yyyy}-${mm}-${dd}`
  } else {
    selectedDate.value = ''
  }
}

function onConductDateInput(e) {
  let v = e.target.value.replace(/[^0-9]/g, '')
  if (v.length > 2) v = v.slice(0,2) + '/' + v.slice(2)
  if (v.length > 5) v = v.slice(0,5) + '/' + v.slice(5,9)
  conductDateDisplay.value = v
  if (v.length === 10) {
    const [dd, mm, yyyy] = v.split('/')
    form.value.conduct_date = `${yyyy}-${mm}-${dd}`
  } else {
    form.value.conduct_date = ''
  }
}

function onConductNativeChange(e) {
  const val = e.target.value // YYYY-MM-DD
  if (!val) return
  const [yyyy, mm, dd] = val.split('-')
  conductDateDisplay.value = `${dd}/${mm}/${yyyy}`
  form.value.conduct_date = val
}
const showDatePicker = ref(false)
const inspections = ref([])
const properties = ref([])
const clients = ref([])
const users = ref([])
const templates = ref([])
const loading = ref(true)
const showModal = ref(false)

// Filters
// Both filter sets persist in localStorage (per user) so they survive reloads.
// `month` is not saved — a stale month would make the list look empty.
const filters = usePersistedFilters('inspections', {
  client_ids: [],    // multi-select array
  postcode: '',
  reference: '',     // reference number text search
  statuses: [],      // multi-select array
  clerk_ids: [],     // multi-select array
  types: [],         // multi-select array of inspection_type values
  month: '',         // 'YYYY-MM' or ''
}, { exclude: ['month'] })

// Calendar filters
const calendarFilters = usePersistedFilters('inspections-calendar', {
  client_ids: [],  // multi-select array
  statuses: [],    // multi-select array
  clerk_ids: [],   // multi-select array
  types: []        // multi-select array of inspection_type values
})

// Collapsible filter panels (closed by default)
const filtersOpen = ref(false)
const calFiltersOpen = ref(false)

const form = ref({
  client_id: null,
  property_id: null,
  inspection_type: 'check_in',
  report_type_id: null,
  template_id: null,
  inspector_id: null,
  typist_id: null,
  tenant_email: '',
  reference_number: '',
  conduct_date: '',
  time_preference: 'anytime',
  time_hour: '09',
  time_minute: '00',
  source_inspection_id: null,
  include_photos: false,
  create_heads_up: false
})

// ── Lifecycle suggestion state ─────────────────────────────────────────
const propertyHistory     = ref([])
const lifecycleSuggestion = ref(null)   // { sourceId, sourceType, sourceDateStr, label }
const noCheckInFound      = ref(false)  // true when check_out selected but no check_in exists
const historyLoading      = ref(false)
const overrideTemplate    = ref(false)  // admin chose to pick a template instead of following the source

// Watch property + inspection_type — load history and compute suggestion
watch(
  () => [form.value.property_id, form.value.inspection_type],
  async ([propId, iType], [, oldIType] = []) => {
    lifecycleSuggestion.value = null
    noCheckInFound.value = false
    overrideTemplate.value = false
    sourceChosenByHand.value = false
    form.value.source_inspection_id = null
    // A template picked for one type must never carry over to another type
    // (e.g. an Inventory template silently attached to a Heads Up Report).
    if (oldIType !== undefined && oldIType !== iType) form.value.template_id = null
    if (!propId) return

    // Standalone types — no lifecycle lookup needed
    if (iType === 'damage_report' || iType === 'midterm' || iType === 'heads_up') return

    historyLoading.value = true
    try {
      const res = await api.getPropertyHistory(propId)
      // Guard: type may have changed while the request was in-flight
      if (form.value.inspection_type !== iType) return
      propertyHistory.value = res.data

      if (iType === 'check_out' && !sourceCandidates.value.length) {
        noCheckInFound.value = true
        // Auto-switch to Damage Report — standalone type used when no Check In exists
        form.value.inspection_type = 'damage_report'
      } else {
        applyDefaultSource()
      }
    } catch {
      // silent fail
    } finally {
      historyLoading.value = false
    }
  }
)

// ── Which earlier report to work from ──────────────────────────────────
// The choice follows the inspection's own date, not the order reports were created in: a Check Out
// dated 09/01/2027 works from the Check In before that date, even if a later Check In (dated 2028)
// was booked first. Every candidate stays selectable in the list.
const sourceChosenByHand = ref(false)
const _dayOf = h => (h.conduct_date || h.created_at || '').slice(0, 10)
const _niceDate = h => {
  const d = h.conduct_date || h.created_at
  return d ? new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : 'undated'
}
const _typeLabel = h => (h.inspection_type === 'check_out' ? 'Check Out' : 'Check In')

const sourceCandidates = computed(() => {
  const t = form.value.inspection_type
  const list = propertyHistory.value || []
  let pool = []
  if (t === 'check_out') pool = list.filter(h => h.id !== undefined && h.inspection_type === 'check_in')
  else if (t === 'check_in') pool = list.filter(h => h.id !== undefined && h.has_report_data &&
    (h.inspection_type === 'check_out' || h.inspection_type === 'check_in'))
  const when = form.value.conduct_date
  return pool
    .map(h => ({ ...h, day: _dayOf(h), after: !!when && _dayOf(h) > when }))
    .sort((a, b) => b.day.localeCompare(a.day) || (a.inspection_type === 'check_out' ? -1 : 1))
})

function candidateLabel(c) {
  return `${_typeLabel(c)} · ${_niceDate(c)}${c.reference_number ? ' · ' + c.reference_number : ''}${c.after ? ' (dated after this inspection)' : ''}`
}

function setSource(c) {
  lifecycleSuggestion.value = {
    sourceId: c.id,
    sourceType: c.inspection_type,
    sourceDateStr: _niceDate(c),
    label: _typeLabel(c),
    noCheckOut: form.value.inspection_type === 'check_in' && c.inspection_type === 'check_in'
  }
  form.value.source_inspection_id = c.id
}

function applyDefaultSource() {
  const list = sourceCandidates.value
  if (!list.length) { lifecycleSuggestion.value = null; form.value.source_inspection_id = null; return }
  // newest report dated on or before this inspection; failing that, the closest one after it
  const pick = list.find(c => !c.after) || list[list.length - 1]
  setSource(pick)
}

function pickSource(id) {
  const c = sourceCandidates.value.find(x => x.id === id)
  if (!c) return
  sourceChosenByHand.value = true
  setSource(c)
}

// Changing the date re-picks the right report, unless it was chosen by hand
watch(() => form.value.conduct_date, () => {
  if (!sourceChosenByHand.value && propertyHistory.value.length && sourceCandidates.value.length) applyDefaultSource()
})

// ── Create-from-PDF modal ──────────────────────────────────────────────────
// All PDF import state and logic lives in <PdfImportModal>. The parent only
// tracks whether the modal is open so it can v-if the component in/out of DOM.
const showPdfImportModal = ref(false)
function openPdfImportModal() { showPdfImportModal.value = true }

// Time options
const timePreferenceOptions = [
  { value: 'anytime', label: 'Anytime' },
  { value: 'am', label: 'AM (Morning)' },
  { value: 'pm', label: 'PM (Afternoon)' },
  { value: 'specific', label: 'Specific Time' }
]

const hourOptions = ['09', '10', '11', '12', '13', '14', '15', '16', '17']
const minuteOptions = ['00', '15', '30', '45']

// Live preview of the arrival/check-in split shown next to the Specific Time
// picker in the Add/Edit Inspection form, using the same rules as the
// calendar block (see getScheduleWindow below).
const schedulePreview = computed(() => {
  if (form.value.time_preference !== 'specific') return ''
  const prop = properties.value.find(p => p.id === form.value.property_id)
  const schedule = getScheduleWindow({
    conduct_time_preference: `specific:${form.value.time_hour}_${form.value.time_minute}`,
    inspection_type: form.value.inspection_type,
    bedrooms: prop?.bedrooms,
  })
  if (!schedule) return ''
  return schedule.checkin
    ? `Clerk arrives ${schedule.arrival} — check-in at ${schedule.checkin}`
    : `Clerk arrives ${schedule.arrival} — job runs until ${schedule.end}`
})

const statusColors = STATUS_COLORS

const inspectionTypeLabels = {
  check_in:      'Check In',
  check_out:     'Check Out',
  inventory:     'Inventory',
  interim:       'Interim',
  midterm:       'Midterm',
  damage_report: 'Damage Report',
  heads_up:      'Heads Up',
}
// The company's own report types (Settings > Report types). Picking one books the job as the built-in type it works like.
const reportTypes = ref([])
const activeReportTypes = computed(() => reportTypes.value.filter(t => t.active))
const typeChoice = computed({
  get: () => form.value.report_type_id ? `rt:${form.value.report_type_id}` : form.value.inspection_type,
  set: (v) => {
    if (String(v).startsWith('rt:')) {
      const t = reportTypes.value.find(r => r.id === Number(String(v).slice(3)))
      if (t) { form.value.report_type_id = t.id; form.value.inspection_type = t.base_type }
    } else { form.value.report_type_id = null; form.value.inspection_type = v }
  },
})
function jobTypeLabel(inspection) {
  const t = inspection.report_type_id && reportTypes.value.find(r => r.id === inspection.report_type_id)
  return t ? t.name : typeLabel(inspection.inspection_type)
}

function typeLabel(type) {
  return inspectionTypeLabels[type] || (type || '').replace(/_/g, ' ')
}

const typeOptions = Object.entries(inspectionTypeLabels).map(([value, label]) => ({ value, label }))

const statusOptions = [
  { value: null, label: 'All Statuses' },
  { value: 'created', label: 'Created' },
  { value: 'assigned', label: 'Assigned' },
  { value: 'active', label: 'Active' },
  { value: 'processing', label: 'Processing' },
  { value: 'review', label: 'Review' },
  { value: 'complete', label: 'Complete' }
]

// Postponed = booked but undated, waiting to be rescheduled (not a real status, so it's list-only:
// the calendar can't show a job with no date). Matches the rule the Telegram bot postpones by.
const listStatusOptions = [
  ...statusOptions,
  { value: 'postponed', label: 'Postponed (no date)' },
]
const isPostponed = i => !i.conduct_date && ['created', 'assigned'].includes(i.status)

// FullCalendar options
const calendarOptions = computed(() => ({
  plugins: calendarPlugins.value,
  initialView: calendarView.value,
  firstDay: 1,
  headerToolbar: false,
  events: calendarEvents.value,
  eventClick: handleEventClick,
  eventDidMount: handleEventMount,
  height: 'auto',
  slotMinTime: '09:00:00',
  slotMaxTime: '18:00:00',
  allDaySlot: true,
  nowIndicator: true,
  // Always render a solid colour block aligned to the clerk's legend colour —
  // FullCalendar's default 'auto' display shows timed (non-all-day) events as
  // a small dot + time in month view, which broke the "one glance = one clerk"
  // reading of the calendar. 'block' keeps every event (timed or all-day) the
  // same bar style in every view.
  eventDisplay: 'block',
  eventTimeFormat: {
    hour: '2-digit',
    minute: '2-digit',
    meridiem: false,
    hour12: false
  }
}))

// Check In / Inventory jobs: the specific time booked is the check-in time —
// the clerk must arrive earlier, so the calendar block runs from arrival to
// check-in. Check Out (and everything else): the specific time booked is the
// arrival time itself, so the block runs from arrival forward.
const ARRIVE_BEFORE_TYPES = ['check_in', 'inventory']

// 1-2 bedrooms → 1 hour block; 3+ bedrooms → 2 hour block.
function scheduleDurationMins(bedrooms) {
  return Number(bedrooms) >= 3 ? 120 : 60
}

function minsToHHMM(mins) {
  const wrapped = ((mins % 1440) + 1440) % 1440
  const h = Math.floor(wrapped / 60)
  const m = wrapped % 60
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

// Returns null when no specific time was booked (Anytime/AM/PM) — those have
// no arrival time to compute a block from.
function getScheduleWindow(inspection) {
  const pref = inspection.conduct_time_preference
  if (!pref || !pref.startsWith('specific:')) return null
  const [, time] = pref.split(':')
  const [hourStr, minuteStr] = time.split('_')
  const specificMins = Number(hourStr) * 60 + Number(minuteStr)
  const durationMins = scheduleDurationMins(inspection.bedrooms)

  if (ARRIVE_BEFORE_TYPES.includes(inspection.inspection_type)) {
    return {
      arrival: minsToHHMM(specificMins - durationMins),
      end: minsToHHMM(specificMins),
      checkin: minsToHHMM(specificMins),
    }
  }
  return {
    arrival: minsToHHMM(specificMins),
    end: minsToHHMM(specificMins + durationMins),
    checkin: null,
  }
}

const calendarEvents = computed(() => {
  let filtered = [...inspections.value]

  if (calendarFilters.value.client_ids?.length)
    filtered = filtered.filter(i => calendarFilters.value.client_ids.map(Number).includes(Number(i.client_id)))
  if (calendarFilters.value.statuses?.length)
    filtered = filtered.filter(i => calendarFilters.value.statuses.includes(i.status))
  if (calendarFilters.value.clerk_ids?.length)
    filtered = filtered.filter(i => calendarFilters.value.clerk_ids.map(Number).includes(Number(i.inspector_id)))
  if (calendarFilters.value.types?.length)
    filtered = filtered.filter(i => calendarFilters.value.types.includes(i.inspection_type))

  return filtered
    .filter(i => i.conduct_date)
    .map(inspection => {
      const schedule = getScheduleWindow(inspection)
      const eventDate = inspection.conduct_date.split('T')[0]
      let postcode = ''
      if (inspection.property_address) {
        const parts = inspection.property_address.split(',').map(p => p.trim())
        postcode = parts[parts.length - 1] || ''
      }
      let typeShort = ''
      switch (inspection.inspection_type) {
        case 'check_in':      typeShort = 'C/I'; break
        case 'check_out':     typeShort = 'C/O'; break
        case 'inventory':     typeShort = 'INV'; break
        case 'damage_report': typeShort = 'DMG'; break
        default: typeShort = inspection.inspection_type.substring(0, 3).toUpperCase()
      }
      const title = `${typeShort} - ${postcode}`
      const assignedClerk = users.value.find(u => u.id === inspection.inspector_id)
      const clerkColor = assignedClerk?.color || '#6366f1'
      const timeLabel = schedule
        ? (schedule.checkin ? `${schedule.arrival} - ${schedule.end}` : schedule.arrival)
        : 'All day'
      return {
        id: inspection.id,
        title,
        start: schedule ? `${eventDate}T${schedule.arrival}:00` : eventDate,
        end: schedule ? `${eventDate}T${schedule.end}:00` : undefined,
        allDay: !schedule,
        backgroundColor: clerkColor,
        borderColor: clerkColor,
        extendedProps: {
          inspectionType: inspection.inspection_type,
          clerkName: inspection.inspector_name,
          clientName: inspection.client_name,
          status: inspection.status,
          fullAddress: inspection.property_address,
          bedrooms: inspection.bedrooms,
          bathrooms: inspection.bathrooms,
          referenceNumber: inspection.reference_number,
          timeLabel,
        }
      }
    })
})

const filteredInspections = computed(() => {
  let result = [...inspections.value]
  // Clients must not see inspections in active or processing stage
  if (authStore.isClient) {
    result = result.filter(i => !['active', 'processing'].includes(i.status))
  }
  if (filters.value.client_ids?.length)
    result = result.filter(i => filters.value.client_ids.map(Number).includes(Number(i.client_id)))
  if (filters.value.postcode) {
    const s = filters.value.postcode.toLowerCase()
    result = result.filter(i => i.property_address && i.property_address.toLowerCase().includes(s))
  }
  if (filters.value.reference) {
    const s = filters.value.reference.toLowerCase()
    result = result.filter(i => i.reference_number && i.reference_number.toLowerCase().includes(s))
  }
  if (filters.value.statuses && filters.value.statuses.length)
    result = result.filter(i => filters.value.statuses.some(s => s === 'postponed' ? isPostponed(i) : s === i.status))
  if (filters.value.clerk_ids?.length)
    result = result.filter(i => filters.value.clerk_ids.map(Number).includes(Number(i.inspector_id)))
  if (filters.value.types?.length)
    result = result.filter(i => filters.value.types.includes(i.inspection_type))
  if (filters.value.month) {
    result = result.filter(i => {
      const d = i.conduct_date || i.created_at
      if (!d) return false
      return d.startsWith(filters.value.month)
    })
  }
  // Sort newest first by conduct_date, falling back to created_at; nulls last
  result.sort((a, b) => {
    const da = a.conduct_date || a.created_at || ''
    const db = b.conduct_date || b.created_at || ''
    if (!da && !db) return 0
    if (!da) return 1
    if (!db) return -1
    return db.localeCompare(da)
  })
  return result
})

const propertySearchQuery = ref('')

const filteredProperties = computed(() => {
  let props = form.value.client_id
    ? properties.value.filter(p => p.client_id === form.value.client_id)
    : properties.value
  if (propertySearchQuery.value.trim()) {
    const q = propertySearchQuery.value.trim().toLowerCase()
    props = props.filter(p => p.address && p.address.toLowerCase().includes(q))
  }
  return props
})

// Anyone who can carry out an inspection: clerks, plus managers and admins
const clerks = computed(() => users.value.filter(u => ['clerk', 'manager', 'admin'].includes(u.role)))
const typists = computed(() => users.value.filter(u => u.role === 'typist'))
// Clerks who haven't marked themselves unavailable for the chosen date/time (Add Inspection picker only)
const { unavailableIds } = useUnavailableUsers(
  () => form.value.conduct_date,
  () => timePrefFromForm(form.value.time_preference, form.value.time_hour, form.value.time_minute),
)
const assignableClerks = computed(() =>
  clerks.value.filter(c => !unavailableIds.value.includes(c.id) || c.id === form.value.inspector_id))
const filteredTemplates = computed(() =>
  form.value.inspection_type === 'damage_report'
    ? templates.value
    : templates.value.filter(t => t.inspection_type === form.value.inspection_type)
)

function convertDateToUKFormat(isoDate) {
  if (!isoDate) return ''
  const date = new Date(isoDate)
  const day = String(date.getDate()).padStart(2, '0')
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const year = date.getFullYear()
  return `${day}/${month}/${year}`
}

function toggleClientFilter(val, isCalendar = false) {
  const arr = isCalendar ? calendarFilters.value.client_ids : filters.value.client_ids
  const i = arr.indexOf(val)
  if (i >= 0) arr.splice(i, 1)
  else arr.push(val)
}

function toggleClerkFilter(val, isCalendar = false) {
  const arr = isCalendar ? calendarFilters.value.clerk_ids : filters.value.clerk_ids
  const i = arr.indexOf(val)
  if (i >= 0) arr.splice(i, 1)
  else arr.push(val)
}

function toggleStatus(val) {
  const i = filters.value.statuses.indexOf(val)
  if (i >= 0) filters.value.statuses.splice(i, 1)
  else filters.value.statuses.push(val)
}

function toggleCalStatus(val) {
  const i = calendarFilters.value.statuses.indexOf(val)
  if (i >= 0) calendarFilters.value.statuses.splice(i, 1)
  else calendarFilters.value.statuses.push(val)
}

function toggleType(val, isCalendar = false) {
  const arr = isCalendar ? calendarFilters.value.types : filters.value.types
  const i = arr.indexOf(val)
  if (i >= 0) arr.splice(i, 1)
  else arr.push(val)
}

function filterLabel(arr, options, emptyLabel) {
  if (!arr.length) return emptyLabel
  if (arr.length === 1) return options.find(o => o.value === arr[0])?.label || arr[0]
  return `${arr.length} selected`
}
function clientFilterLabel(ids, isCalendar) {
  const arr = isCalendar ? calendarFilters.value.client_ids : filters.value.client_ids
  if (!arr.length) return 'All Clients'
  if (arr.length === 1) return clients.value.find(c => c.id === arr[0])?.name || 'Client'
  return `${arr.length} clients`
}
function clerkFilterLabel(ids, isCalendar) {
  const arr = isCalendar ? calendarFilters.value.clerk_ids : filters.value.clerk_ids
  if (!arr.length) return 'All Clerks'
  if (arr.length === 1) return users.value.find(u => u.id === arr[0])?.name || 'Clerk'
  return `${arr.length} clerks`
}

function clearFilters() {
  filters.value = { client_ids: [], postcode: '', reference: '', statuses: [], clerk_ids: [], types: [], month: '' }
}

function clearCalendarFilters() {
  calendarFilters.value = { client_ids: [], statuses: [], clerk_ids: [], types: [] }
}

function handleEventClick(info) {
  // A long-press on mobile shows the preview popup instead of navigating — see
  // handleEventMount below. The flag is the reliable suppression mechanism since
  // it's checked inside FullCalendar's own eventClick callback, independent of
  // whatever internal touch/click handling FullCalendar itself does.
  if (suppressNextClick) { suppressNextClick = false; return }
  router.push(`/inspections/${info.event.id}`)
}

// ── Calendar event hover (desktop) / long-press (mobile) preview popup ─────
// Read-only summary card, positioned near the hovered/pressed calendar event.
// Does not replace tap-to-navigate — a normal short tap still opens the
// inspection as before; only a genuine long-press shows the preview instead.
const eventPopup = ref({ visible: false, x: 0, y: 0, data: null })
let hoverTimer = null
let longPressTimer = null
let touchStartPos = null
let suppressNextClick = false

const HOVER_DELAY_MS = 300
const LONG_PRESS_MS  = 450
const TOUCH_MOVE_CANCEL_PX = 10

function positionPopup(rect) {
  const popupWidth  = 260
  const popupHeight = 210 // rough estimate — only used to decide whether to flip above
  const margin = 8
  let x = rect.left + rect.width / 2 - popupWidth / 2
  x = Math.max(margin, Math.min(x, window.innerWidth - popupWidth - margin))
  let y = rect.bottom + 8
  if (y + popupHeight > window.innerHeight) y = Math.max(margin, rect.top - 8 - popupHeight)
  return { x, y }
}

function showEventPopupAt(el, props) {
  const { x, y } = positionPopup(el.getBoundingClientRect())
  eventPopup.value = {
    visible: true, x, y,
    data: {
      inspectionType:  props.inspectionType,
      clerkName:       props.clerkName,
      clientName:      props.clientName,
      status:          props.status,
      fullAddress:     props.fullAddress,
      bedrooms:        props.bedrooms,
      bathrooms:       props.bathrooms,
      referenceNumber: props.referenceNumber,
      timeLabel:       props.timeLabel,
    },
  }
}

function hideEventPopup() {
  eventPopup.value.visible = false
}

// eventDidMount — FullCalendar hook, called once per rendered event element.
// Old elements (and their listeners) are discarded by FullCalendar itself on
// re-render/navigation, so no manual listener cleanup is needed here.
function handleEventMount(info) {
  const el = info.el
  const props = info.event.extendedProps

  el.addEventListener('mouseenter', () => {
    clearTimeout(hoverTimer)
    hoverTimer = setTimeout(() => showEventPopupAt(el, props), HOVER_DELAY_MS)
  })
  el.addEventListener('mouseleave', () => {
    clearTimeout(hoverTimer)
    hideEventPopup()
  })

  el.addEventListener('touchstart', (e) => {
    touchStartPos = { x: e.touches[0].clientX, y: e.touches[0].clientY }
    clearTimeout(longPressTimer)
    longPressTimer = setTimeout(() => {
      showEventPopupAt(el, props)
      suppressNextClick = true
    }, LONG_PRESS_MS)
  }, { passive: true })

  el.addEventListener('touchmove', (e) => {
    if (!touchStartPos) return
    const dx = Math.abs(e.touches[0].clientX - touchStartPos.x)
    const dy = Math.abs(e.touches[0].clientY - touchStartPos.y)
    if (dx > TOUCH_MOVE_CANCEL_PX || dy > TOUCH_MOVE_CANCEL_PX) clearTimeout(longPressTimer)
  }, { passive: true })

  el.addEventListener('touchend', (e) => {
    clearTimeout(longPressTimer)
    if (suppressNextClick) e.preventDefault() // best-effort; the flag check in handleEventClick is the real guard
    touchStartPos = null
  }, { passive: false })
}

function openDatePicker() {
  const today = new Date()
  const dd   = String(today.getDate()).padStart(2,'0')
  const mm   = String(today.getMonth()+1).padStart(2,'0')
  const yyyy = today.getFullYear()
  selectedDateDisplay.value = `${dd}/${mm}/${yyyy}`
  selectedDate.value = today.toISOString().split('T')[0]
  showDatePicker.value = true
}

// Called when user picks from native calendar icon
function onNativeDateChange(e) {
  const val = e.target.value // YYYY-MM-DD
  if (!val) return
  const [yyyy, mm, dd] = val.split('-')
  selectedDateDisplay.value = `${dd}/${mm}/${yyyy}`
  selectedDate.value = val
}

function goToDate() {
  if (selectedDate.value && calendarRef.value) {
    calendarRef.value.getApi().changeView('timeGridDay', selectedDate.value)
    showDatePicker.value = false
  }
}

const calendarViews = [
  { value: 'dayGridMonth', label: 'Month' },
  { value: 'timeGridWeek', label: 'Week' },
  { value: 'timeGridDay',  label: 'Day' },
]

const calendarTitle = ref('')
// Dropdown open state for custom multi-select dropdowns
const openDropdown = ref(null) // 'status' | 'client' | 'clerk' | 'cal_status' | 'cal_client' | 'cal_clerk'
function toggleDropdown(name) {
  openDropdown.value = openDropdown.value === name ? null : name
}
function closeDropdowns() { openDropdown.value = null }

// Directive: v-click-outside — closes dropdowns when clicking outside filters-bar
const vClickOutside = {
  mounted(el, binding) {
    el._outsideClick = (e) => { if (!el.contains(e.target)) binding.value(e) }
    document.addEventListener('mousedown', el._outsideClick)
  },
  unmounted(el) { document.removeEventListener('mousedown', el._outsideClick) }
}

function switchCalView(view) {
  calendarView.value = view
  if (calendarRef.value) {
    calendarRef.value.getApi().changeView(view)
    calendarTitle.value = calendarRef.value.getApi().view.title
  }
  hideEventPopup()
}

function calNav(action) {
  if (!calendarRef.value) return
  const api = calendarRef.value.getApi()
  if (action === 'prev')  api.prev()
  if (action === 'next')  api.next()
  if (action === 'today') api.today()
  calendarTitle.value = api.view.title
  hideEventPopup()
}

// Update title after calendar mounts
function onCalendarMounted() {
  if (calendarRef.value) {
    calendarTitle.value = calendarRef.value.getApi().view.title
  }
}

async function fetchTemplates() {
  try {
    const res = await api.getTemplates()
    templates.value = res.data
  } catch (e) {
    console.error('Failed to fetch templates:', e)
  }
}

async function fetchInspections() {
  loading.value = true
  try {
    const response = await api.getInspections()
    inspections.value = response.data
  } catch (error) {
    const msg = error._friendlyMessage || 'Could not load inspections — please try again.'
    console.error('fetchInspections error:', error)
    toast.error(msg)
  } finally {
    loading.value = false
  }
}

// Properties are loaded one portfolio at a time (slim: id/client_id/address/bedrooms)
// and memoised per client, so re-picking a portfolio is instant and the dropdown
// never holds the whole property table. The memo holds the in-flight promise so a
// watcher and an explicit caller asking for the same client share one request.
const propertiesByClient = new Map()

function loadPropertiesForClient(clientId) {
  if (!clientId) return Promise.resolve([])
  if (!propertiesByClient.has(clientId)) {
    const p = api.getProperties({ slim: 1, client_id: clientId })
      .then(res => res.data)
      .catch(error => {
        console.error('Failed to fetch properties:', error)
        propertiesByClient.delete(clientId)  // allow a retry next time
        return []
      })
    propertiesByClient.set(clientId, p)
  }
  return propertiesByClient.get(clientId)
}

const propertiesLoading = ref(false)

watch(() => form.value.client_id, async (clientId) => {
  properties.value = []
  propertiesLoading.value = false
  if (!clientId) return
  propertiesLoading.value = true
  const list = await loadPropertiesForClient(clientId)
  // Ignore stale responses if the portfolio changed while this was in flight
  if (form.value.client_id === clientId) {
    properties.value = list
    propertiesLoading.value = false
  }
})

async function fetchClients() {
  try {
    // slim: id/name/company only — skips the base64 logo blobs this page never shows
    const response = await api.getClients({ slim: 1 })
    clients.value = response.data
  } catch (error) {
    console.error('Failed to fetch clients:', error)
  }
}

async function fetchUsers() {
  try {
    const response = await api.getUsers()
    users.value = response.data
  } catch (error) {
    console.error('Failed to fetch users:', error)
  }
}

let modalDataLoaded = false

async function ensureModalData() {
  // Templates are only needed for the Add Inspection modal. They're prefetched in
  // the background on mount (see onMounted) so the modal doesn't wait on them;
  // this guard makes any later call a no-op. Properties load per portfolio — see
  // loadPropertiesForClient().
  if (modalDataLoaded) return
  modalDataLoaded = true
  await fetchTemplates()
}

function openModal() {
  ensureModalData()  // not awaited — the modal opens immediately
  propertySearchQuery.value = ''
  conductDateDisplay.value = ''
  form.value = {
    client_id: authStore.isClient ? authStore.user.client_id : null,
    property_id: null,
    inspection_type: 'check_in',
    report_type_id: null,
    inspector_id: null,
    template_id: null,
    typist_id: null,
    tenant_email: '',
    reference_number: '',
    conduct_date: '',
    time_preference: 'anytime',
    time_hour: '09',
    time_minute: '00',
    source_inspection_id: null,
    include_photos: false
  }
  lifecycleSuggestion.value = null
  noCheckInFound.value = false
  sourceChosenByHand.value = false
  propertyHistory.value = []
  showModal.value = true
}

function onClientChange() {
  form.value.property_id = null
  propertySearchQuery.value = ''
  lifecycleSuggestion.value = null
  form.value.source_inspection_id = null
}

async function handleSubmit(overrideAvailability = false) {
  if (!form.value.property_id) {
    toast.warning('Please select a property')
    return
  }
  if (!authStore.isClient && !form.value.inspector_id) {
    toast.warning('Please assign a clerk')
    return
  }

  try {
    let timePreference = form.value.time_preference
    if (timePreference === 'specific') {
      timePreference = `specific:${form.value.time_hour}_${form.value.time_minute}`
    }

    const payload = {
      property_id: form.value.property_id,
      inspection_type: form.value.inspection_type,
      report_type_id: form.value.report_type_id || null,
      inspector_id: form.value.inspector_id,
      typist_id: form.value.typist_id,
      // Following a source inspection: let the server use the source's template
      template_id: (lifecycleSuggestion.value && form.value.source_inspection_id && !overrideTemplate.value) ? null : (form.value.template_id || null),
      tenant_email: form.value.tenant_email,
      reference_number: form.value.reference_number || null,
      conduct_time_preference: timePreference,
      source_inspection_id: form.value.source_inspection_id || null,
      include_photos: form.value.include_photos || false,
      create_heads_up: form.value.create_heads_up || false
    }

    if (form.value.conduct_date) {
      payload.conduct_date = form.value.conduct_date + 'T00:00:00'
    }

    if (overrideAvailability === true) payload.override_availability = true
    await api.createInspection(payload)

    toast.success(form.value.create_heads_up ? 'Inspection and Heads Up Report created' : 'Inspection created')
    showModal.value = false
    fetchInspections()
  } catch (error) {
    const body = error.response?.data
    if (error.response?.status === 422 && body?.code === 'clerk_unavailable') {
      if (body.can_override && window.confirm(`${body.error}

Override their availability and book anyway?`)) {
        return handleSubmit(true)
      }
      toast.warning(body.error)
      return
    }
    console.error('Failed to create inspection:', error)
    toast.error('Failed to create inspection')
  }
}

// ── Delete confirmation ─────────────────────────────────────────────────────
const confirmDeleteId = ref(null)
const confirmDeleting = ref(false)

function promptDelete(id) {
  confirmDeleteId.value = id
}

async function confirmDelete() {
  if (!confirmDeleteId.value) return
  confirmDeleting.value = true
  try {
    await api.deleteInspection(confirmDeleteId.value)
    toast.success('Inspection deleted')
    confirmDeleteId.value = null
    fetchInspections()
  } catch (error) {
    console.error('Failed to delete inspection:', error)
    toast.error('Failed to delete inspection')
  } finally {
    confirmDeleting.value = false
  }
}

function viewInspection(id) {
  router.push(`/inspections/${id}`)
}

onMounted(async () => {
  api.getReportTypes().then(r => { reportTypes.value = r.data.types }).catch(() => {})
  if (activeTab.value === 'calendar') ensureCalendarPlugins()

  // Pre-apply status filter if navigated from a dashboard workflow card
  const statusParam = route.query.status
  if (statusParam) {
    const valid = ['created', 'assigned', 'active', 'processing', 'review', 'complete']
    const statuses = (Array.isArray(statusParam) ? statusParam : [statusParam])
      .filter(s => valid.includes(s))
    if (statuses.length) filters.value.statuses = statuses
  }

  fetchInspections()

  const doAutoOpen  = route.query.autoOpen === '1'
  const qClientId   = doAutoOpen && route.query.clientId   ? Number(route.query.clientId)   : null
  const qPropertyId = doAutoOpen && route.query.propertyId ? Number(route.query.propertyId) : null

  if (doAutoOpen) {
    // Wait for the data the modal needs before opening it
    await Promise.all([
      ensureModalData(),
      !authStore.isClient ? fetchClients()   : Promise.resolve(),
      !authStore.isClient ? fetchUsers()     : Promise.resolve(),
    ])
    openModal()
    if (qClientId) form.value.client_id = qClientId
    // Wait for that portfolio's properties so the preselected property exists in the dropdown
    const cid = form.value.client_id
    if (cid) await loadPropertiesForClient(cid)
    await nextTick()   // let the client_id watcher publish the list before setting property
    if (qPropertyId) form.value.property_id = qPropertyId
  } else if (!authStore.isClient) {
    fetchClients()
    fetchUsers()
  }
  // Prefetch templates in the background so the Add Inspection modal opens instantly
  if (authStore.isAdmin || authStore.isManager || authStore.isClient) ensureModalData()
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">Inspections</h1>
        <p class="page-sub">Manage and track property inspections</p>
      </div>
      <div class="header-actions">
        <button v-if="authStore.isAdmin || authStore.isManager" @click="openPdfImportModal" class="btn-secondary btn-pdf-import">📄 Create from PDF</button>
        <button v-if="authStore.isAdmin || authStore.isManager || authStore.isClient" @click="openModal" class="btn-primary">+ Add Inspection</button>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button @click="activeTab = 'list'" class="tab-button" :class="{ active: activeTab === 'list' }">
        List View
      </button>
      <button @click="activeTab = 'calendar'" class="tab-button" :class="{ active: activeTab === 'calendar' }">
        Calendar View
      </button>
    </div>

    <!-- List View -->
    <div v-if="activeTab === 'list'">
      <div class="filters-toolbar">
        <button class="btn-filters-toggle" :class="{ open: filtersOpen }" @click="filtersOpen = !filtersOpen">
          Filters <span class="ms-chevron">▾</span>
        </button>
        <div class="tab-toggle grid-cols-picker" title="Cards per row (target — still adapts to window width)">
          <button
            v-for="n in [4,5,6,7,8]" :key="n"
            :class="['toggle-btn', { active: gridCols === n }]"
            @click="setGridCols(n)"
          >{{ n }}</button>
        </div>
      </div>
      <div v-show="filtersOpen" class="filters-bar" v-click-outside="closeDropdowns">
        <div v-if="authStore.isAdmin || authStore.isManager" class="filter-group">
          <label>Client</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'client' }" @click="toggleDropdown('client')">
            <span class="ms-label">{{ clientFilterLabel(filters.client_ids) }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'client'" class="ms-menu">
            <label v-for="client in clients" :key="client.id" class="ms-item" @click.stop>
              <input type="checkbox" :checked="filters.client_ids.includes(client.id)" @change="toggleClientFilter(client.id)" />
              <span>{{ client.name }}</span>
            </label>
            <div v-if="!clients.length" class="ms-empty">No clients</div>
          </div>
        </div>
        <div class="filter-group">
          <label>Postcode / Address</label>
          <input v-model="filters.postcode" type="text" placeholder="Search postcode..." class="filter-input" />
        </div>
        <div class="filter-group">
          <label>Reference</label>
          <input v-model="filters.reference" type="text" placeholder="Search reference..." class="filter-input" />
        </div>
        <div class="filter-group">
          <label>Workflow Stage</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'status' }" @click="toggleDropdown('status')">
            <span class="ms-label">{{ filterLabel(filters.statuses, listStatusOptions, 'All Stages') }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'status'" class="ms-menu">
            <label v-for="option in listStatusOptions.filter(o => o.value)" :key="option.value" class="ms-item" @click.stop>
              <input type="checkbox" :checked="filters.statuses.includes(option.value)" @change="toggleStatus(option.value)" />
              <span class="ms-status-dot" :style="{ background: statusColors[option.value] }"></span>
              <span>{{ option.label }}</span>
            </label>
          </div>
        </div>
        <div v-if="authStore.isAdmin || authStore.isManager" class="filter-group">
          <label>Clerk</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'clerk' }" @click="toggleDropdown('clerk')">
            <span class="ms-label">{{ clerkFilterLabel(filters.clerk_ids) }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'clerk'" class="ms-menu">
            <label v-for="clerk in clerks" :key="clerk.id" class="ms-item" @click.stop>
              <input type="checkbox" :checked="filters.clerk_ids.includes(clerk.id)" @change="toggleClerkFilter(clerk.id)" />
              <span class="ms-clerk-dot" :style="{ background: clerk.color }"></span>
              <span>{{ clerk.name }}</span>
            </label>
            <div v-if="!clerks.length" class="ms-empty">No clerks</div>
          </div>
        </div>
        <div class="filter-group">
          <label>Inspection Type</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'type' }" @click="toggleDropdown('type')">
            <span class="ms-label">{{ filterLabel(filters.types, typeOptions, 'All Types') }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'type'" class="ms-menu">
            <label v-for="option in typeOptions" :key="option.value" class="ms-item" @click.stop>
              <input type="checkbox" :checked="filters.types.includes(option.value)" @change="toggleType(option.value)" />
              <span>{{ option.label }}</span>
            </label>
          </div>
        </div>
        <div class="filter-group">
          <label>Month</label>
          <input v-model="filters.month" type="month" class="filter-input" style="min-width:140px" />
        </div>
        <button @click="clearFilters" class="btn-clear-filters">Clear Filters</button>
      </div>


    <!-- Mobile FABs (shown on small screens only via media query) -->
    <button
      v-if="authStore.isAdmin || authStore.isManager"
      class="mobile-fab mobile-fab-pdf"
      @click="openPdfImportModal"
      title="Import from PDF"
    >📄</button>
    <button
      v-if="authStore.isAdmin || authStore.isManager || authStore.isClient"
      class="mobile-fab mobile-fab-add"
      @click="openModal"
      title="Add Inspection"
    >+</button>

    <!-- Skeleton loader -->
    <div v-if="loading" :class="['inspections-list', 'grid-cols-' + gridCols]">
      <div v-for="n in 6" :key="n" class="skeleton-card">
        <div class="sk-banner"></div>
        <div class="sk-body">
          <div class="sk-line sk-line--short"></div>
          <div class="sk-line sk-line--full"></div>
          <div class="sk-line sk-line--med"></div>
        </div>
        <div class="sk-footer"></div>
      </div>
    </div>

      <div v-else :class="['inspections-list', 'grid-cols-' + gridCols]">
        <div v-for="inspection in filteredInspections" :key="inspection.id" class="inspection-card" @click="viewInspection(inspection.id)">
          <!-- Date banner -->
          <div class="card-date-banner" v-if="inspection.conduct_date">
            <div class="card-date-day">{{ new Date(inspection.conduct_date).toLocaleDateString('en-GB',{day:'2-digit'}) }}</div>
            <div class="card-date-rest">
              <span class="card-date-month">{{ new Date(inspection.conduct_date).toLocaleDateString('en-GB',{month:'short',year:'numeric'}) }}</span>
            </div>
            <span class="card-date-weekday">{{ new Date(inspection.conduct_date).toLocaleDateString('en-GB',{weekday:'short'}) }}</span>
          </div>
          <div class="card-date-banner card-date-unset" v-else>
            <div class="card-date-day">—</div>
            <div class="card-date-rest"><span class="card-date-month">No date set</span></div>
          </div>

          <div class="card-body">
            <div class="card-top">
              <div class="card-type-badge">{{ jobTypeLabel(inspection) }}</div>
              <span class="status-badge" :style="{ backgroundColor: statusColors[inspection.status] }">{{ inspection.status }}</span>
            </div>
            <h3 class="card-address">{{ inspection.property_address }}</h3>
            <div v-if="inspection.client_name" class="card-client">{{ inspection.client_name }}</div>

            <div class="card-assignments">
              <div class="assign-left">
                <div v-if="inspection.inspector_name" class="assign-row">
                  <span class="assign-role">Clerk</span>
                  <span class="assign-name">{{ inspection.inspector_name }}</span>
                </div>
                <div v-if="inspection.typist_name" class="assign-row">
                  <span class="assign-role">Typist</span>
                  <span class="assign-name">{{ inspection.typist_name }}</span>
                </div>
              </div>
              <div class="assign-right">
                <div v-if="inspection.bedrooms || inspection.bathrooms" class="assign-row assign-specs">
                  <span v-if="inspection.bedrooms" class="spec-emoji-item">🛏️ {{ inspection.bedrooms }}</span>
                  <span v-if="inspection.bathrooms" class="spec-emoji-item">🚽 {{ inspection.bathrooms }}</span>
                </div>
                <div v-if="inspection.reference_number" class="assign-row assign-ref">
                  <span class="assign-role">Ref</span>
                  <span class="assign-name">{{ inspection.reference_number }}</span>
                </div>
              </div>
            </div>
          </div>

          <div class="card-footer">
            <span class="card-created">Created {{ new Date(inspection.created_at).toLocaleDateString('en-GB') }}</span>
            <button v-if="authStore.isAdmin || authStore.isManager" @click.stop="promptDelete(inspection.id)" class="btn-delete-sm">✕</button>
          </div>
        </div>
        <div v-if="filteredInspections.length === 0" class="empty-state">
          <svg class="empty-icon" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
            <rect x="8" y="10" width="48" height="44" rx="4" stroke="#cbd5e1" stroke-width="2.5"/>
            <path d="M20 10V6a2 2 0 0 1 2-2h20a2 2 0 0 1 2 2v4" stroke="#cbd5e1" stroke-width="2.5"/>
            <line x1="20" y1="28" x2="44" y2="28" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round"/>
            <line x1="20" y1="36" x2="38" y2="36" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round"/>
            <line x1="20" y1="44" x2="30" y2="44" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <p class="empty-title">
            {{ filters.client_ids.length || filters.postcode || filters.reference || filters.statuses.length || filters.clerk_ids.length
              ? 'No inspections match your filters'
              : 'No inspections yet' }}
          </p>
          <p class="empty-sub">
            {{ filters.client_ids.length || filters.postcode || filters.reference || filters.statuses.length || filters.clerk_ids.length
              ? 'Try adjusting or clearing the filters above.'
              : 'Get started by creating your first inspection.' }}
          </p>
          <button
            v-if="!filters.client_ids.length && !filters.postcode && !filters.reference && !filters.statuses.length && !filters.clerk_ids.length && (authStore.isAdmin || authStore.isManager || authStore.isClient)"
            class="btn-primary empty-cta"
            @click="openModal"
          >+ Add Inspection</button>
        </div>
      </div>
    </div>

    <!-- Calendar View -->
    <div v-if="activeTab === 'calendar'" class="calendar-view">
      <div class="filters-toolbar">
        <button class="btn-filters-toggle" :class="{ open: calFiltersOpen }" @click="calFiltersOpen = !calFiltersOpen">
          Filters <span class="ms-chevron">▾</span>
        </button>
      </div>
      <div v-show="calFiltersOpen" class="filters-bar calendar-filters" v-click-outside="closeDropdowns">
        <div v-if="authStore.isAdmin || authStore.isManager" class="filter-group">
          <label>Client</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'cal_client' }" @click="toggleDropdown('cal_client')">
            <span class="ms-label">{{ clientFilterLabel(calendarFilters.client_ids, true) }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'cal_client'" class="ms-menu">
            <label v-for="client in clients" :key="client.id" class="ms-item" @click.stop>
              <input type="checkbox" :checked="calendarFilters.client_ids.includes(client.id)" @change="toggleClientFilter(client.id, true)" />
              <span>{{ client.name }}</span>
            </label>
          </div>
        </div>
        <div class="filter-group">
          <label>Workflow Stage</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'cal_status' }" @click="toggleDropdown('cal_status')">
            <span class="ms-label">{{ filterLabel(calendarFilters.statuses, statusOptions, 'All Stages') }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'cal_status'" class="ms-menu">
            <label v-for="option in statusOptions.filter(o => o.value)" :key="option.value" class="ms-item" @click.stop>
              <input type="checkbox" :checked="calendarFilters.statuses.includes(option.value)" @change="toggleCalStatus(option.value)" />
              <span class="ms-status-dot" :style="{ background: statusColors[option.value] }"></span>
              <span>{{ option.label }}</span>
            </label>
          </div>
        </div>
        <div v-if="authStore.isAdmin || authStore.isManager" class="filter-group">
          <label>Clerk</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'cal_clerk' }" @click="toggleDropdown('cal_clerk')">
            <span class="ms-label">{{ clerkFilterLabel(calendarFilters.clerk_ids, true) }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'cal_clerk'" class="ms-menu">
            <label v-for="clerk in clerks" :key="clerk.id" class="ms-item" @click.stop>
              <input type="checkbox" :checked="calendarFilters.clerk_ids.includes(clerk.id)" @change="toggleClerkFilter(clerk.id, true)" />
              <span class="ms-clerk-dot" :style="{ background: clerk.color }"></span>
              <span>{{ clerk.name }}</span>
            </label>
          </div>
        </div>
        <div class="filter-group">
          <label>Inspection Type</label>
          <div class="ms-dropdown" :class="{ open: openDropdown === 'cal_type' }" @click="toggleDropdown('cal_type')">
            <span class="ms-label">{{ filterLabel(calendarFilters.types, typeOptions, 'All Types') }}</span>
            <span class="ms-chevron">▾</span>
          </div>
          <div v-show="openDropdown === 'cal_type'" class="ms-menu">
            <label v-for="option in typeOptions" :key="option.value" class="ms-item" @click.stop>
              <input type="checkbox" :checked="calendarFilters.types.includes(option.value)" @change="toggleType(option.value, true)" />
              <span>{{ option.label }}</span>
            </label>
          </div>
        </div>
        <button @click="clearCalendarFilters" class="btn-clear-filters">Clear Filters</button>
      </div>

      <div v-if="loading" class="calendar-skeleton">
        <div v-for="n in 3" :key="n" class="sk-cal-row"></div>
      </div>

      <div v-else class="calendar-container">
        <div class="calendar-toolbar">
          <div class="cal-toolbar-left">
            <button class="cal-nav-btn" @click="calNav('prev')">‹</button>
            <button class="cal-nav-btn" @click="calNav('next')">›</button>
            <button class="cal-nav-btn cal-today-btn" @click="calNav('today')">Today</button>
            <span class="cal-title">{{ calendarTitle }}</span>
          </div>
          <div class="cal-view-btns">
            <button
              v-for="v in calendarViews" :key="v.value"
              class="cal-view-btn" :class="{ active: calendarView === v.value }"
              @click="switchCalView(v.value)">{{ v.label }}</button>
            <button class="cal-view-btn cal-goto-btn" @click="openDatePicker">Go to Date</button>
          </div>
        </div>
        <FullCalendar v-if="calendarPlugins.length" ref="calendarRef" :options="calendarOptions" />
      </div>

      <!-- Hover (desktop) / long-press (mobile) preview for a calendar event —
           teleported to body so it's never clipped by the calendar's own overflow. -->
      <Teleport to="body">
        <div
          v-if="eventPopup.visible && eventPopup.data"
          class="event-popup"
          :style="{ left: eventPopup.x + 'px', top: eventPopup.y + 'px' }"
          v-click-outside="hideEventPopup"
        >
          <div class="ep-top">
            <span class="card-type-badge">{{ typeLabel(eventPopup.data.inspectionType) }}</span>
            <span class="status-badge" :style="{ backgroundColor: statusColors[eventPopup.data.status] }">{{ eventPopup.data.status }}</span>
          </div>
          <div class="ep-address">{{ eventPopup.data.fullAddress }}</div>
          <div v-if="eventPopup.data.clientName" class="ep-client">{{ eventPopup.data.clientName }}</div>
          <div v-if="eventPopup.data.clerkName" class="ep-row">
            <span class="assign-role">Clerk</span>
            <span class="assign-name">{{ eventPopup.data.clerkName }}</span>
          </div>
          <div v-if="eventPopup.data.bedrooms || eventPopup.data.bathrooms" class="ep-row ep-specs">
            <span v-if="eventPopup.data.bedrooms" class="spec-emoji-item">🛏️ {{ eventPopup.data.bedrooms }}</span>
            <span v-if="eventPopup.data.bathrooms" class="spec-emoji-item">🚽 {{ eventPopup.data.bathrooms }}</span>
          </div>
          <div v-if="eventPopup.data.referenceNumber" class="ep-row">
            <span class="assign-role">Ref</span>
            <span class="assign-name">{{ eventPopup.data.referenceNumber }}</span>
          </div>
          <div class="ep-time">{{ eventPopup.data.timeLabel }}</div>
        </div>
      </Teleport>

      <div class="calendar-legend">
        <h4>Clerk Legend:</h4>
        <div class="legend-items">
          <div v-for="clerk in clerks" :key="clerk.id" class="legend-item">
            <span class="legend-color" :style="{ background: clerk.color }"></span>
            <span>{{ clerk.name }}</span>
          </div>
          <div v-if="clerks.length === 0" class="empty-legend">No clerks assigned yet</div>
        </div>
      </div>
    </div>

    <!-- ══ Create Inspection Modal ══════════════════════════════════════ -->
    <div v-if="showModal" class="modal-overlay">
      <div class="modal modal-wide">
        <div class="modal-header">
          <h2>New Inspection</h2>
          <button @click="showModal = false" class="btn-close">✕</button>
        </div>

        <form @submit.prevent="handleSubmit" class="modal-body">

          <!-- ── 2-column grid ────────────────────────────────────────── -->
          <div class="modal-cols">

            <!-- ── Column 1: Location & Scheduling ───────────────────── -->
            <div class="modal-col">
              <div class="col-section-title">Location &amp; Scheduling</div>

              <!-- Portfolio — hidden for client role (auto-filled) -->
              <div v-if="!authStore.isClient" class="form-group">
                <label>Portfolio *</label>
                <select v-model="form.client_id" @change="onClientChange" required>
                  <option :value="null" disabled>Select a portfolio...</option>
                  <option v-for="client in clients" :key="client.id" :value="client.id">
                    {{ client.name }} {{ client.company ? `(${client.company})` : '' }}
                  </option>
                </select>
              </div>

              <!-- Property -->
              <div class="form-group">
                <label>Property *</label>
                <input
                  v-if="form.client_id"
                  v-model="propertySearchQuery"
                  type="text"
                  placeholder="Filter by address..."
                  class="prop-filter-input"
                  autocomplete="off"
                />
                <select v-model="form.property_id" required :disabled="!form.client_id">
                  <option :value="null" disabled>
                    {{ !form.client_id ? 'Select a portfolio first' : propertiesLoading ? 'Loading properties...' : 'Select a property...' }}
                  </option>
                  <option v-for="property in filteredProperties" :key="property.id" :value="property.id">
                    {{ property.address }}
                  </option>
                </select>
                <p v-if="form.client_id && !propertiesLoading && filteredProperties.length === 0" class="helper-text">
                  No properties found{{ propertySearchQuery ? ' matching your search' : ' for this portfolio' }}.
                </p>
              </div>

              <!-- Inspection Type -->
              <div class="form-group">
                <label>Inspection Type *</label>
                <select v-model="typeChoice" required>
                  <optgroup v-if="activeReportTypes.length" label="Your report types">
                    <option v-for="t in activeReportTypes" :key="t.id" :value="'rt:' + t.id">{{ t.name }}</option>
                  </optgroup>
                  <optgroup :label="activeReportTypes.length ? 'Standard types' : ''">
                    <option value="check_in">Check In</option>
                    <option value="check_out">Check Out</option>
                    <option value="midterm">Midterm Inspection</option>
                    <option value="interim">Interim Inspection</option>
                    <option value="inventory">Inventory</option>
                    <option value="damage_report">Damage Report</option>
                    <option value="heads_up">Heads Up Report</option>
                  </optgroup>
                </select>
              </div>

              <!-- Date -->
              <div class="form-group">
                <label>Conduct Date</label>
                <div class="date-input-row">
                  <input
                    :value="conductDateDisplay"
                    type="text"
                    placeholder="DD/MM/YYYY"
                    class="input-field date-text-input"
                    maxlength="10"
                    @input="onConductDateInput"
                  />
                  <DatePicker variant="icon" :model-value="form.conduct_date" @update:model-value="v => onConductNativeChange({ target: { value: v } })" />
                </div>
              </div>

              <!-- Time -->
              <div class="form-group">
                <label>Time Preference</label>
                <select v-model="form.time_preference">
                  <option v-for="opt in timePreferenceOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                </select>
                <div v-if="form.time_preference === 'specific'" class="time-row">
                  <select v-model="form.time_hour" class="time-select">
                    <option v-for="h in hourOptions" :key="h" :value="h">{{ h }}</option>
                  </select>
                  <span>:</span>
                  <select v-model="form.time_minute" class="time-select">
                    <option v-for="m in minuteOptions" :key="m" :value="m">{{ m }}</option>
                  </select>
                </div>
                <p v-if="schedulePreview" class="helper-text">{{ schedulePreview }}</p>
              </div>
            </div>

            <!-- ── Column 2: Assignment & Contact ────────────────────── -->
            <div class="modal-col">
              <div class="col-section-title">Assignment &amp; Contact</div>

              <!-- Template (admin/manager only) -->
              <template v-if="!authStore.isClient">
                <div class="form-group" v-if="form.inspection_type === 'midterm'">
                  <label>Template</label>
                  <p class="helper-text">Midterm reports use sections configured in <strong>Settings → Midterm Sections</strong>. No room template required.</p>
                </div>
                <div class="form-group" v-else-if="form.inspection_type === 'heads_up'">
                  <label>Template</label>
                  <p class="helper-text">Heads Up Reports use sections configured in <strong>Settings → Heads-Up Sections</strong>. No room template required.</p>
                </div>
                <div class="form-group" v-else-if="lifecycleSuggestion && form.source_inspection_id && !overrideTemplate">
                  <label>Template</label>
                  <p class="helper-text">
                    Follows the {{ lifecycleSuggestion.label }} layout ({{ lifecycleSuggestion.sourceDateStr }}),
                    including any rooms and items added, renamed or removed.
                    <a href="#" @click.prevent="overrideTemplate = true; form.template_id = null">Choose a different template</a>
                  </p>
                </div>
                <div class="form-group" v-else>
                  <label>Template</label>
                  <select v-model="form.template_id">
                    <option :value="null">Use default for this type</option>
                    <option v-for="t in filteredTemplates" :key="t.id" :value="t.id">
                      {{ t.name }}{{ t.is_default ? ' ★ Default' : '' }}
                    </option>
                  </select>
                  <p v-if="filteredTemplates.length === 0" class="helper-text warning">
                    No templates for this type. Create one in Settings → Templates.
                  </p>
                  <p v-else class="helper-text">
                    {{ filteredTemplates.length }} template{{ filteredTemplates.length !== 1 ? 's' : '' }} available.
                  </p>
                </div>

                <!-- Clerk -->
                <div class="form-group">
                  <label>Clerk (Inspector) *</label>
                  <select v-model="form.inspector_id" required>
                    <option :value="null" disabled>Select a clerk...</option>
                    <option v-for="clerk in assignableClerks" :key="clerk.id" :value="clerk.id">
                      {{ clerk.name }} ({{ clerk.email }})
                    </option>
                  </select>
                  <p v-if="clerks.length === 0" class="helper-text warning">
                    No clerks available. Create clerk users first.
                  </p>
                  <p v-else-if="assignableClerks.length === 0" class="helper-text warning">
                    All clerks are unavailable on this date/time.
                  </p>
                </div>

                <!-- Typist -->
                <div class="form-group">
                  <label>Typist (Optional)</label>
                  <select v-model="form.typist_id">
                    <option :value="null">None — assign later</option>
                    <option v-for="typist in typists" :key="typist.id" :value="typist.id">
                      {{ typist.name }} ({{ typist.email }})
                    </option>
                  </select>
                  <p class="helper-text">Can be assigned at the Processing stage.</p>
                </div>
              </template>

              <!-- Tenant contact -->
              <div class="form-group">
                <label>Tenant Email(s)</label>
                <input v-model="form.tenant_email" type="text" placeholder="tenant@example.com, tenant2@example.com" />
                <p class="helper-text">💡 Separate multiple addresses with commas</p>
              </div>

              <!-- Heads-Up Report -->
              <div class="form-group">
                <label class="lc-checkbox">
                  <input type="checkbox" v-model="form.create_heads_up" />
                  <span>Create Heads Up Report</span>
                </label>
                <p class="helper-text">Automatically creates a linked Heads-Up Report for this property</p>
              </div>

              <!-- Reference Number -->
              <div class="form-group">
                <label>Reference Number</label>
                <input v-model="form.reference_number" type="text" placeholder="e.g. INS-2024-001" />
                <p class="helper-text">Optional — auto-generated if left blank</p>
              </div>
            </div>

          </div>
          <!-- ── End columns ─────────────────────────────────────────── -->

          <!-- ── Lifecycle suggestion banner (full-width below cols) ─── -->
          <div v-if="historyLoading && form.property_id && !['damage_report','midterm','heads_up'].includes(form.inspection_type)" class="lc-loading">
            <span class="lc-spinner"></span> Checking property history…
          </div>

          <div v-else-if="lifecycleSuggestion" class="lc-banner">
            <div class="lc-banner-icon">🔗</div>
            <div class="lc-banner-body">
              <strong class="lc-banner-title" v-if="lifecycleSuggestion.noCheckOut">
                No Check Out found — continue from the previous Check In instead
              </strong>
              <strong class="lc-banner-title" v-else>
                Completed {{ lifecycleSuggestion.label }} found for this property
              </strong>
              <p class="lc-banner-desc" v-if="lifecycleSuggestion.noCheckOut">
                This property has no Check Out on record, so there's nothing to base a fresh
                move-out condition on. You can instead pre-fill this Check In with conditions from
                the previous Check In ({{ lifecycleSuggestion.sourceDateStr }}) and note what's changed.
              </p>
              <p class="lc-banner-desc" v-else>
                Pre-fill this {{ form.inspection_type === 'check_out' ? 'Check Out' : 'Check In' }}
                with conditions from the
                {{ lifecycleSuggestion.label }} ({{ lifecycleSuggestion.sourceDateStr }}).
                You'll only need to note what changed.
              </p>
              <label class="lc-pick" v-if="sourceCandidates.length > 1">
                <span>Work from</span>
                <select :value="lifecycleSuggestion.sourceId" @change="pickSource(Number($event.target.value))">
                  <option v-for="c in sourceCandidates" :key="c.id" :value="c.id">{{ candidateLabel(c) }}</option>
                </select>
              </label>
              <label class="lc-checkbox">
                <input
                  type="checkbox"
                  :checked="form.source_inspection_id === lifecycleSuggestion.sourceId"
                  @change="sourceChosenByHand = true; form.source_inspection_id = $event.target.checked ? lifecycleSuggestion.sourceId : null"
                />
                <span>
                  Work from {{ lifecycleSuggestion.label }} report
                  <span class="lc-date-chip">{{ lifecycleSuggestion.sourceDateStr }}</span>
                </span>
              </label>
              <label class="lc-checkbox" v-if="form.source_inspection_id">
                <input type="checkbox" v-model="form.include_photos" />
                <span>
                  Include photos from {{ lifecycleSuggestion.label }}
                  <span class="lc-photo-hint">Room item photos will carry through to the new report</span>
                </span>
              </label>
            </div>
          </div>

          <!-- ── No Check In found — auto-switched to Damage Report ─── -->
          <div
            v-else-if="noCheckInFound && !historyLoading"
            class="lc-warning-banner lc-info-banner"
          >
            <div class="lc-banner-icon">ℹ️</div>
            <div class="lc-banner-body">
              <strong class="lc-banner-title">No previous Check In found — switched to Damage Report</strong>
              <p class="lc-banner-desc">
                No Check In exists for this property, so the inspection type has been set to
                <strong>Damage Report</strong> automatically. To use a Check Out instead, select it
                manually above, or create a backdated Check In via the
                <strong>Create from PDF</strong> button on the Inspections page.
              </p>
            </div>
          </div>

          <div class="modal-footer">
            <button type="button" @click="showModal = false" class="btn-secondary">Cancel</button>
            <button type="submit" class="btn-primary">Create Inspection</button>
          </div>
        </form>
      </div>
    </div>

    <!-- ══ Create Inspection from PDF Modal ════════════════════════════ -->
    <PdfImportModal
      v-if="showPdfImportModal"
      :clients="clients"
      :templates="templates"
      :is-client="authStore.isClient"
      :user-client-id="authStore.user?.client_id ?? null"
      @close="showPdfImportModal = false"
      @saved="showPdfImportModal = false; fetchInspections()"
    />

    <!-- ══ Delete Confirmation Modal ═══════════════════════════════════ -->
    <div v-if="confirmDeleteId" class="modal-overlay">
      <div class="modal modal-small confirm-modal">
        <div class="confirm-icon">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#ef4444" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>
        </div>
        <h3 class="confirm-title">Delete inspection?</h3>
        <p class="confirm-body">This cannot be undone. All data for this inspection will be permanently removed.</p>
        <div class="confirm-actions">
          <button class="btn-secondary" @click="confirmDeleteId = null">Cancel</button>
          <button class="btn-danger" :disabled="confirmDeleting" @click="confirmDelete">
            {{ confirmDeleting ? 'Deleting…' : 'Delete' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Date Picker Modal -->
    <div v-if="showDatePicker" class="modal-overlay">
      <div class="modal modal-small">
        <div class="modal-header">
          <h2>Go to Date</h2>
          <button @click="showDatePicker = false" class="btn-close">✕</button>
        </div>
        <div class="modal-body">
          <div class="form-group">
            <label>Select a date</label>
            <div class="date-input-row">
              <input
                v-model="selectedDateDisplay"
                type="text"
                placeholder="DD/MM/YYYY"
                class="input-field date-text-input"
                maxlength="10"
                @input="onDateDisplayInput"
              />
              <DatePicker variant="icon" :model-value="selectedDate" @update:model-value="v => onNativeDateChange({ target: { value: v } })" />
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button @click="showDatePicker = false" class="btn-secondary">Cancel</button>
          <button @click="goToDate" class="btn-primary">Go to Date</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page {
  max-width: 1400px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 24px;
}
.page-title { font-size: 22px; font-weight: 700; color: #1e293b; margin: 0 0 4px; }
.page-sub   { font-size: 13px; color: #94a3b8; margin: 0; }

.btn-primary {
  padding: 12px 24px;
  background: #6366f1;
  color: white;
  border: none;
  border-radius: 8px;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
}
.btn-primary:hover { background: #4f46e5; }

.btn-secondary {
  padding: 10px 20px;
  background: white;
  color: #475569;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
}
.btn-secondary:hover { background: #f8fafc; }

/* Multi-select status pills */
.filter-group-multi { min-width: 200px; }
.multi-status-pills { display: flex; flex-wrap: wrap; gap: 5px; padding-top: 2px; }
.status-pill {
  padding: 4px 10px; border-radius: 12px; font-size: 11px; font-weight: 700;
  border: 1.5px solid #e2e8f0; background: #f8fafc; color: #64748b;
  cursor: pointer; transition: all 0.12s; white-space: nowrap;
}
.status-pill:hover { border-color: #cbd5e1; color: #1e293b; }
.status-pill-active { color: #fff !important; border-color: transparent !important; }

/* Calendar toolbar */
.calendar-toolbar {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 12px; gap: 10px; flex-wrap: wrap;
}
.cal-toolbar-left { display: flex; align-items: center; gap: 4px; }
.cal-nav-btn {
  padding: 6px 12px; border-radius: 6px; font-size: 13px; font-weight: 600;
  border: 1.5px solid #e2e8f0; background: #fff; color: #64748b; cursor: pointer;
  transition: all 0.12s; line-height: 1;
}
.cal-nav-btn:hover { background: #f1f5f9; border-color: #c7d2fe; color: #1e293b; }
.cal-today-btn { font-size: 12px; padding: 6px 14px; }
.cal-title { font-size: 15px; font-weight: 700; color: #1e293b; margin-left: 8px; white-space: nowrap; }
.cal-view-btns { display: flex; gap: 4px; flex-wrap: wrap; }
.cal-view-btn {
  padding: 6px 14px; border-radius: 6px; font-size: 12px; font-weight: 600;
  border: 1.5px solid #e2e8f0; background: #fff; color: #64748b; cursor: pointer;
  transition: all 0.12s;
}
.cal-view-btn:hover { background: #f1f5f9; border-color: #c7d2fe; color: #1e293b; }
.cal-view-btn.active { background: #6366f1; border-color: #6366f1; color: #fff; }
.cal-goto-btn { border-color: #c7d2fe; color: #6366f1; }
.cal-goto-btn:hover { background: #eef2ff; }
/* Client pill active colour */
.status-pill-client { background: #0f172a !important; }

/* btn-primary uniform style */
.btn-primary {
  background: #6366f1; color: #fff; border: none;
  padding: 9px 18px; border-radius: 8px;
  font-size: 13px; font-weight: 700; cursor: pointer; transition: background 0.12s;
  white-space: nowrap;
}
.btn-primary:hover { background: #4f46e5; }

.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 24px;
  border-bottom: 2px solid #e2e8f0;
}

.tab-button {
  padding: 10px 20px;
  background: none;
  border: none;
  border-bottom: 2px solid transparent;
  margin-bottom: -2px;
  font-size: 14px;
  font-weight: 600;
  color: #64748b;
  cursor: pointer;
  transition: all 0.15s;
}
.tab-button:hover { color: #1e293b; }
.tab-button.active { color: #6366f1; border-bottom-color: #6366f1; }

/* Filters */
.filters-bar {
  display: flex;
  align-items: flex-end;
  gap: 16px;
  margin-bottom: 24px;
  flex-wrap: wrap;
}

.filter-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 160px;
}

.filter-group label {
  font-size: 12px;
  font-weight: 700;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.filter-select,
.filter-input {
  padding: 8px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 14px;
  background: white;
  color: #1e293b;
  font-family: inherit;
  height: 36px;
  box-sizing: border-box;
}
/* Normalise month picker height to match other filter controls */
.filter-input[type="month"] {
  height: 36px;
  padding: 0 10px;
  line-height: 36px;
}

.btn-clear-filters,
.btn-date-picker {
  padding: 8px 16px;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #475569;
  cursor: pointer;
  align-self: flex-end;
}
.btn-clear-filters:hover, .btn-date-picker:hover { background: #e2e8f0; }

.filters-toolbar {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
}
.btn-filters-toggle {
  padding: 8px 16px;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #475569;
  cursor: pointer;
}
.btn-filters-toggle:hover { background: #e2e8f0; }
.btn-filters-toggle .ms-chevron { display: inline-block; transition: transform 0.15s; }
.btn-filters-toggle.open .ms-chevron { transform: rotate(180deg); }

.tab-toggle { display: flex; border: 1px solid #e2e8f0; border-radius: 7px; overflow: hidden; margin-left: auto; align-self: flex-end; }
.toggle-btn { padding: 6px 12px; font-size: 11px; font-weight: 600; background: white; border: none; color: #64748b; cursor: pointer; }
.toggle-btn.active { background: #6366f1; color: white; }

/* Inspections list */
.inspections-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
/* Grid density picker — sets the auto-fill floor (a target at the current width, not a
   hard lock); the grid still reflows responsively as the window resizes. Floors are a
   little larger than PropertiesView's since inspection cards carry more text. */
.inspections-list.grid-cols-4 { grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); }
.inspections-list.grid-cols-5 { grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.inspections-list.grid-cols-6 { grid-template-columns: repeat(auto-fill, minmax(215px, 1fr)); }
.inspections-list.grid-cols-7 { grid-template-columns: repeat(auto-fill, minmax(185px, 1fr)); }
.inspections-list.grid-cols-8 { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); }

.inspection-card {
  background: white;
  border: 1px solid #e8ecf1;
  border-radius: 12px;
  overflow: hidden;
  transition: box-shadow 0.15s, transform 0.12s;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  container-type: inline-size;
}
.inspection-card:hover {
  box-shadow: 0 4px 14px rgba(0,0,0,0.08);
  transform: translateY(-1px);
}

/* Date banner — card content scales continuously with the card's own rendered width
   (container query units), not in discrete size tiers, whether the card got narrower
   from a denser picker choice or from the window itself narrowing. */
.card-date-banner {
  display: flex;
  align-items: center;
  gap: clamp(5px, 3cqw, 10px);
  padding: clamp(5px, 2.5cqw, 10px) clamp(7px, 3.5cqw, 14px);
  background: linear-gradient(135deg, #1e3a5f 0%, #1e293b 100%);
  color: white;
}
.card-date-unset { background: #f1f5f9; }
.card-date-unset .card-date-day { color: #94a3b8; }
.card-date-unset .card-date-month { color: #94a3b8; }

.card-date-day {
  font-size: clamp(15px, 7cqw, 26px);
  font-weight: 800;
  line-height: 1;
  color: white;
  min-width: clamp(18px, 8cqw, 32px);
}
.card-date-rest { display: flex; flex-direction: column; gap: 1px; }
.card-date-month { font-size: clamp(8px, 2.8cqw, 11px); font-weight: 600; color: rgba(255,255,255,0.75); text-transform: uppercase; letter-spacing: 0.4px; }
.card-date-weekday { margin-left: auto; font-size: clamp(8px, 2.8cqw, 11px); font-weight: 600; color: rgba(255,255,255,0.75); text-transform: uppercase; letter-spacing: 0.4px; }

.card-body { padding: clamp(6px, 3cqw, 12px) clamp(7px, 3.5cqw, 14px) clamp(4px, 2cqw, 8px); flex: 1; }

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: clamp(4px, 2cqw, 8px);
  margin-bottom: clamp(3px, 1.8cqw, 7px);
}

.card-type-badge {
  font-size: clamp(7px, 2.5cqw, 10px);
  font-weight: 700;
  background: #eef2ff;
  color: #6366f1;
  padding: clamp(1px, 0.5cqw, 2px) clamp(4px, 2cqw, 8px);
  border-radius: 5px;
  letter-spacing: 0.3px;
}

.status-badge {
  padding: clamp(1px, 0.5cqw, 2px) clamp(4px, 2.2cqw, 9px);
  border-radius: 20px;
  font-size: clamp(7px, 2.5cqw, 10px);
  font-weight: 700;
  color: white;
  white-space: nowrap;
  flex-shrink: 0;
}

.card-address {
  font-size: clamp(10px, 4.5cqw, 13px);
  font-weight: 700;
  color: #1e293b;
  line-height: 1.35;
  margin-bottom: clamp(1px, 0.8cqw, 3px);
}

.card-client {
  font-size: clamp(9px, 3.5cqw, 11px);
  color: #6366f1;
  font-weight: 600;
  margin-bottom: clamp(3px, 2cqw, 8px);
}

.card-assignments {
  display: flex;
  flex-direction: row;
  justify-content: space-between;
  align-items: center;
  gap: clamp(3px, 1.5cqw, 6px);
}

.assign-left {
  display: flex;
  flex-direction: column;
  gap: clamp(1px, 0.8cqw, 3px);
}

.assign-row {
  display: flex;
  align-items: center;
  gap: clamp(3px, 1.5cqw, 6px);
}

.assign-role {
  font-size: clamp(7px, 2.5cqw, 10px);
  font-weight: 700;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  min-width: clamp(26px, 10cqw, 38px);
}

.assign-name {
  font-size: clamp(9px, 3cqw, 12px);
  color: #475569;
}

.assign-right {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: clamp(1px, 0.8cqw, 3px);
}

.assign-specs {
  gap: clamp(5px, 2.2cqw, 9px);
}

.spec-emoji-item {
  font-size: clamp(9px, 3cqw, 12px);
  color: #475569;
  white-space: nowrap;
}

.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: clamp(4px, 2cqw, 8px) clamp(7px, 3.5cqw, 14px);
  border-top: 1px solid #f1f5f9;
  background: #fafbfc;
}

.card-created { font-size: clamp(8px, 2.5cqw, 10px); color: #cbd5e1; }

.btn-delete-sm {
  background: none;
  border: none;
  color: #fca5a5;
  font-size: clamp(9px, 3cqw, 12px);
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 4px;
  line-height: 1;
}
.btn-delete-sm:hover { background: #fef2f2; color: #ef4444; }

/* ── Empty state ─────────────────────────────────────────────────────────── */
.empty-state {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 72px 20px 56px;
  gap: 8px;
}
.empty-icon { width: 64px; height: 64px; margin-bottom: 8px; }
.empty-title { font-size: 16px; font-weight: 700; color: #475569; margin: 0; }
.empty-sub   { font-size: 13px; color: #94a3b8; margin: 0; text-align: center; }
.empty-cta   { margin-top: 12px; }

/* ── Skeleton loader ─────────────────────────────────────────────────────── */
@keyframes shimmer {
  0%   { background-position: -400px 0; }
  100% { background-position: 400px 0; }
}
.skeleton-card {
  background: white;
  border: 1px solid #e8ecf1;
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.sk-banner {
  height: 54px;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 800px 100%;
  animation: shimmer 1.4s infinite linear;
}
.sk-body {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
}
.sk-line {
  height: 12px;
  border-radius: 6px;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 800px 100%;
  animation: shimmer 1.4s infinite linear;
}
.sk-line--short { width: 40%; }
.sk-line--med   { width: 60%; }
.sk-line--full  { width: 90%; }
.sk-footer {
  height: 36px;
  border-top: 1px solid #f1f5f9;
  background: linear-gradient(90deg, #f8fafc 25%, #f1f5f9 50%, #f8fafc 75%);
  background-size: 800px 100%;
  animation: shimmer 1.4s infinite linear;
}

/* ── Delete confirmation modal ──────────────────────────────────────────── */
.confirm-modal {
  padding: 32px 28px 24px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.confirm-icon {
  width: 56px; height: 56px;
  background: #fef2f2;
  border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  margin-bottom: 4px;
}
.confirm-title { font-size: 17px; font-weight: 700; color: #0f172a; margin: 0; }
.confirm-body  { font-size: 13px; color: #64748b; margin: 0; line-height: 1.5; max-width: 280px; }
.confirm-actions { display: flex; gap: 10px; justify-content: center; margin-top: 8px; }
.btn-danger {
  padding: 9px 20px;
  background: #ef4444;
  color: white;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
}
.btn-danger:hover:not(:disabled) { background: #dc2626; }
.btn-danger:disabled { opacity: 0.6; cursor: not-allowed; }

/* Calendar */
.calendar-view { margin-top: 8px; }
.calendar-filters { background: #f8fafc; padding: 16px; border-radius: 8px; border: 1px solid #e2e8f0; }
.calendar-container { margin-top: 16px; }

.calendar-legend {
  margin-top: 20px;
  padding: 16px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.calendar-legend h4 { font-size: 13px; font-weight: 700; color: #475569; margin-bottom: 10px; }
.legend-items { display: flex; flex-wrap: wrap; gap: 12px; }
.legend-item { display: flex; align-items: center; gap: 7px; font-size: 13px; color: #475569; }
.legend-color { width: 12px; height: 12px; border-radius: 3px; flex-shrink: 0; }
.empty-legend { font-size: 13px; color: #94a3b8; font-style: italic; }

/* Modal */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 20px;
}

.modal {
  background: white;
  border-radius: 12px;
  width: 560px;
  max-width: 100%;
  max-height: 90vh;
  overflow-y: auto;
  box-shadow: 0 20px 60px rgba(0,0,0,0.2);
}

.modal-wide { width: 820px; }

/* 2-column modal layout */
.modal-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 28px;
}

.modal-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.col-section-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.6px;
  color: #94a3b8;
  padding-bottom: 6px;
  border-bottom: 1px solid #f1f5f9;
  margin-bottom: 2px;
}

@media (max-width: 700px) {
  .modal-cols { grid-template-columns: 1fr; }
  .modal-wide { width: 100%; }
}

.modal-large { width: 680px; }
.modal-small { width: 400px; }

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 24px;
  border-bottom: 1px solid #f1f5f9;
  position: sticky;
  top: 0;
  background: white;
  z-index: 1;
}
.modal-header h2 { font-size: 17px; font-weight: 700; color: #0f172a; }

.btn-close {
  background: none;
  border: none;
  font-size: 18px;
  color: #94a3b8;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  line-height: 1;
}
.btn-close:hover { background: #f1f5f9; color: #475569; }

.modal-body {
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 8px;
}

.form-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.form-group label {
  font-size: 13px;
  font-weight: 700;
  color: #374151;
}

.form-group select,
.form-group input {
  padding: 9px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  font-size: 14px;
  font-family: inherit;
  color: #1e293b;
  background: white;
  width: 100%;
  transition: border-color 0.15s;
}
.form-group select:focus,
.form-group input:focus {
  outline: none;
  border-color: #6366f1;
  box-shadow: 0 0 0 2px rgba(99,102,241,0.08);
}
.form-group select:disabled { background: #f8fafc; color: #94a3b8; cursor: not-allowed; }

.input-field { padding: 9px 12px; border: 1px solid #e2e8f0; border-radius: 7px; font-size: 14px; font-family: inherit; width: 100%; }

.helper-text { font-size: 12px; color: #64748b; }
.helper-text.warning { color: #f59e0b; font-weight: 600; }

.prop-filter-input {
  padding: 7px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 7px 7px 0 0;
  border-bottom: none;
  font-size: 13px;
  font-family: inherit;
  color: #1e293b;
  background: #f8fafc;
  width: 100%;
  box-sizing: border-box;
}
.prop-filter-input:focus {
  outline: none;
  border-color: #6366f1;
  background: #fff;
}
.prop-filter-input + select {
  border-radius: 0 0 7px 7px;
}

.time-row { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.time-select { width: 80px; padding: 7px 10px; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 14px; font-family: inherit; }

.date-picker { cursor: pointer; }
.date-picker-input { width: 100%; }

/* ── Lifecycle banner ──────────────────────────────────────────────── */
.lc-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #64748b;
  padding: 10px 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.lc-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid #e2e8f0;
  border-top-color: #6366f1;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
  flex-shrink: 0;
}

@keyframes spin { to { transform: rotate(360deg); } }

.lc-banner {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 14px 16px;
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  border-radius: 10px;
}

.lc-banner-icon {
  font-size: 20px;
  flex-shrink: 0;
  margin-top: 1px;
}

.lc-banner-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.lc-banner-title {
  font-size: 13px;
  font-weight: 700;
  color: #3730a3;
}

.lc-banner-desc {
  font-size: 12px;
  color: #4338ca;
  line-height: 1.5;
}

.lc-checkbox {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
  margin-top: 2px;
}

.lc-checkbox input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: #6366f1;
  cursor: pointer;
  flex-shrink: 0;
}

.lc-photo-hint{display:block;font-size:11px;color:#94a3b8;margin-top:2px}
.lc-date-chip {
  display: inline-block;
  padding: 1px 8px;
  background: #ddd6fe;
  color: #4c1d95;
  border-radius: 8px;
  font-size: 11px;
  font-weight: 700;
  margin-left: 4px;
}

/* ══════════════════════════════════════
   MOBILE  ≤ 768px
══════════════════════════════════════ */
@media (max-width: 768px) {

  /* FAB replaces the header Add button */
  .page-header .btn-primary,
  .page-header .btn-secondary.btn-pdf-import {
    display: none;
  }

  .mobile-fab {
    display: flex !important;
  }

  /* Filters: stack vertically, full-width inputs */
  .filters-bar {
    flex-direction: column;
    gap: 8px;
    padding: 10px 12px;
  }

  .filter-group {
    min-width: 100%;
  }

  /* Card grid: gap only here — column count is fixed by orientation below, not the
     picker (previously targeted a nonexistent .inspections-grid class — the real
     container is .inspections-list, so this rule never actually applied). */
  .inspections-list { gap: 8px; }
  .grid-cols-picker { display: none; }

  /* Tab bar: horizontal scroll, no wrap */
  .view-tabs {
    overflow-x: auto;
    flex-wrap: nowrap;
    gap: 4px;
    padding-bottom: 4px;
    scrollbar-width: none;
    -webkit-overflow-scrolling: touch;
  }
  .view-tabs::-webkit-scrollbar { display: none; }
  .tab-btn {
    white-space: nowrap;
    flex-shrink: 0;
    padding: 7px 12px;
    font-size: 12px;
  }

  /* Date banner: compact */
  .date-number { font-size: 18px !important; }
  .date-month, .date-day { font-size: 9px !important; }
  .date-banner { padding: 6px 8px !important; }

  /* Card body: slightly more padding for touch */
  .inspection-card .card-body {
    padding: 10px 12px !important;
  }

  /* Modal → full-height bottom sheet */
  .modal-overlay {
    align-items: flex-end;
    padding: 0;
  }
  .modal {
    border-radius: 20px 20px 0 0;
    max-width: 100%;
    max-height: 94vh;
  }
  .modal-cols {
    grid-template-columns: 1fr !important;
  }

  /* Status workflow buttons: 2 per row */
  .workflow-actions {
    flex-wrap: wrap;
  }
  .workflow-actions .btn-action {
    flex: 1 1 calc(50% - 6px);
    min-width: 0;
    font-size: 11px;
    padding: 9px 6px;
  }
}

/* Mobile grid density is fixed, not picker-driven: 2 columns portrait, 4 landscape.
   Landscape uses a wider bound (900px) than portrait (768px) since a phone turned
   sideways is physically wider — this still excludes real tablets/small laptops from
   being force-locked to 4 columns. Card-internal sizing needs no separate rule here —
   the clamp()/cqw scaling above is driven by each card's own rendered width regardless
   of why that width is what it is. */
@media (max-width: 768px) and (orientation: portrait) {
  .inspections-list { grid-template-columns: repeat(2, 1fr) !important; }
}
@media (max-width: 900px) and (orientation: landscape) {
  .inspections-list { grid-template-columns: repeat(4, 1fr) !important; }
}


.mobile-fab {
  display: none;
  position: fixed;
  right: 18px;
  width: 52px;
  height: 52px;
  color: white;
  border: none;
  border-radius: 50%;
  font-size: 24px;
  line-height: 1;
  cursor: pointer;
  z-index: 150;
  align-items: center;
  justify-content: center;
  transition: transform 0.15s;
}
.mobile-fab:hover { transform: scale(1.07); }

.mobile-fab-add {
  bottom: 76px;
  background: #6366f1;
  box-shadow: 0 4px 14px rgba(99,102,241,0.4);
  font-size: 28px;
}

.mobile-fab-pdf {
  bottom: 138px;
  background: #0ea5e9;
  box-shadow: 0 4px 14px rgba(14,165,233,0.35);
  font-size: 20px;
}


/* ── Calendar skeleton ──────────────────────────────────────────────────── */
.calendar-skeleton { display: flex; flex-direction: column; gap: 10px; margin-top: 16px; }
.sk-cal-row {
  height: 80px; border-radius: 8px;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 800px 100%;
  animation: shimmer 1.4s infinite linear;
}

/* ── Multi-select dropdown filters ─────────────────────────────────────── */
.filter-group { position: relative; }

.ms-dropdown {
  display: flex;
  align-items: center;
  justify-content: space-between;
  border: 1.5px solid #e2e8f0;
  border-radius: 7px;
  padding: 0 10px;
  height: 36px;
  box-sizing: border-box;
  background: #fff;
  cursor: pointer;
  font-size: 13px;
  color: #1e293b;
  min-width: 140px;
  user-select: none;
  white-space: nowrap;
  transition: border-color 0.12s;
}
.ms-dropdown:hover { border-color: #a5b4fc; }
.ms-dropdown.open {
  border-color: #6366f1;
  border-bottom-color: transparent;
  border-radius: 7px 7px 0 0;
}

.ms-label {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #1e293b;
  font-size: 13px;
}
.ms-chevron {
  font-size: 10px;
  color: #94a3b8;
  margin-left: 8px;
  flex-shrink: 0;
  transition: transform 0.15s;
}
.ms-dropdown.open .ms-chevron { transform: rotate(180deg); }

.ms-menu {
  position: absolute;
  top: 100%;
  left: 0;
  z-index: 400;
  background: #fff;
  border: 1.5px solid #6366f1;
  border-top: none;
  border-radius: 0 0 7px 7px;
  box-shadow: 0 6px 20px rgba(99,102,241,0.13);
  min-width: 100%;
  padding: 4px 0;
  max-height: 240px;
  overflow-y: auto;
}

.ms-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  cursor: pointer;
  font-size: 13px;
  color: #1e293b;
  white-space: nowrap;
  transition: background 0.08s;
}
.ms-item:hover { background: #f5f3ff; }
.ms-item input[type=checkbox] {
  accent-color: #6366f1;
  cursor: pointer;
  flex-shrink: 0;
  width: 14px;
  height: 14px;
}

.ms-status-dot {
  width: 8px; height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.ms-clerk-dot {
  width: 10px; height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}
.ms-empty {
  padding: 10px 12px;
  font-size: 12px;
  color: #94a3b8;
  font-style: italic;
}

/* ── FullCalendar event cursor ──────────────────────────────────────────── */
.calendar-container :deep(.fc-event) { cursor: pointer !important; }
.calendar-container :deep(.fc-event *) { cursor: pointer !important; }
.calendar-container :deep(.fc-daygrid-event) { cursor: pointer !important; }
.calendar-container :deep(.fc-timegrid-event) { cursor: pointer !important; }

/* ── Calendar event preview popup (hover on desktop, long-press on mobile) ─── */
.event-popup {
  position: fixed;
  width: 260px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.18);
  padding: 12px 14px;
  z-index: 2000;
  pointer-events: auto;
}
.ep-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.ep-address { font-size: 13px; font-weight: 700; color: #1e293b; line-height: 1.35; margin-bottom: 3px; }
.ep-client { font-size: 11px; color: #6366f1; font-weight: 600; margin-bottom: 6px; }
.ep-row { display: flex; align-items: center; gap: 6px; margin-top: 4px; }
.ep-specs { gap: 9px; }
.ep-time { margin-top: 8px; padding-top: 8px; border-top: 1px solid #f1f5f9; font-size: 11px; color: #94a3b8; font-weight: 600; }


/* Choosing which earlier report to work from */
.lc-pick { display: flex; align-items: center; gap: 10px; margin: 10px 0 6px; font-size: 13px; font-weight: 600; color: #475569; }
.lc-pick select { flex: 1; min-width: 0; padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; font: inherit; font-weight: 500; color: #1e293b; }

/* Date input with calendar icon */
.date-input-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.date-text-input {
  flex: 1;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.5px;
}
.date-cal-btn {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 1.5px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
  cursor: pointer;
  flex-shrink: 0;
  color: #64748b;
  transition: border-color 0.12s, background 0.12s;
  overflow: hidden;
}
.date-cal-btn:hover {
  border-color: #6366f1;
  background: #eef2ff;
  color: #6366f1;
}

/* ── Header action buttons ─────────────────────────────────────────────── */
.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.btn-pdf-import {
  font-size: 13px;
  font-weight: 600;
  padding: 9px 16px;
  border-radius: 8px;
  white-space: nowrap;
}

/* ── Warning banner (no check-in found) ────────────────────────────────── */
.lc-warning-banner {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 14px 16px;
  background: #fffbeb;
  border: 1px solid #fcd34d;
  border-radius: 10px;
}
.lc-warn-title { color: #92400e !important; }
.lc-warn-desc  { color: #78350f !important; }

/* Info variant (blue) — for auto-switch notification */
.lc-info-banner {
  background: #eff6ff;
  border-color: #93c5fd;
}
.lc-info-banner .lc-banner-title { color: #1e40af; }
.lc-info-banner .lc-banner-desc  { color: #1d4ed8; }
</style>
