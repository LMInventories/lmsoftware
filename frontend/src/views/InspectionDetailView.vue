<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useToast } from '../composables/useToast'
import { useConfirm } from '../composables/useConfirm'
import api from '../services/api'
import { useUnavailableUsers } from '../composables/useUnavailableUsers'
import TemplatePreviewModal from '../components/settings/TemplatePreviewModal.vue'
import PdfCheckInUploadModal from '../components/PdfCheckInUploadModal.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const toast = useToast()
const confirmDialog = useConfirm()

const inspection = ref(null)
const templates = ref([])
const users = ref([])
const loading = ref(true)

const showEditConductDate = ref(false)
const showEditTemplate = ref(false)
const showEditClerk = ref(false)
const showEditTypist = ref(false)
const showEditTypistMode = ref(false)
const showEditKeyLocation = ref(false)
const showEditKeyReturn = ref(false)
const showEditNotes = ref(false)
const showEditTenantEmail   = ref(false)
const showEditLandlordEmail = ref(false)
const showEditDeposit       = ref(false)
const showEditClientEmail   = ref(false)
const showPdfCheckInUpload = ref(false)
const showSourcePicker = ref(false)
const propertyHistory  = ref([])
const historyLoading   = ref(false)
const selectedSourceId = ref(null)
const applyingSource   = ref(false)
const showPreview = ref(false)
const showPhotoModal = ref(false)
const photoUploading = ref(false)
const localPhoto = ref(null)

// Signatures
const signatures = ref([])
const sendingLinks = ref(false)

// PDF export

// Share PDF modal
const showSharePdf      = ref(false)
const sharePdfEmails    = ref('')
const sharePdfNotes     = ref('')
const sharePdfSending   = ref(false)

// Save as Template modal
const showSaveAsTemplate   = ref(false)
const saveTemplateForm     = ref({ name: '', inspection_type: 'check_in' })
const saveTemplateSaving   = ref(false)

const editForms = ref({
  reference_number: '',
  conduct_date: '',
  time_preference: 'anytime',
  time_hour: '09',
  time_minute: '00',
  template_id: null,
  inspector_id: null,
  typist_id: null,
  typist_mode: null,
  key_location: '',
  key_return: '',
  internal_notes: '',
  tenant_name: '',
  tenant_email: '',
  landlord_email: '',
  client_email_override: '',
  deposit_amount: '',
  deposit_scheme: '',
  deposit_ref: ''
})

// Key location options
const keyLocationOptions = [
  'With Agent',
  'With Landlord',
  'With Tenant',
  'At Property',
  'At Concierge',
  'In Key Safe'
]

// Key return options
const keyReturnOptions = [
  'From where collected',
  'To Agent',
  'To Concierge',
  'To Key Safe',
  'Hand to Tenant',
  'Leave Inside Property'
]

// Time options
const timePreferenceOptions = [
  { value: 'anytime', label: 'Anytime' },
  { value: 'am', label: 'AM (Morning)' },
  { value: 'pm', label: 'PM (Afternoon)' },
  { value: 'specific', label: 'Specific Time' }
]

const hourOptions = ['09', '10', '11', '12', '13', '14', '15', '16', '17']
const minuteOptions = ['00', '15', '30', '45']

// ── Status steps ──────────────────────────────────────────────────────────
// Human reports: full pipeline — Created → Assigned → Active → Processing →
//                Review → Complete
// AI reports (ai_instant / ai_room / is_ai typist): skip Processing AND Review.
//   Clerk fills the report on-device and syncs directly to Complete.
// No mode set / no typist: skip Processing only; Review still available for
//   manual manager sign-off before marking complete.
const allStatusSteps = [
  { key: 'created',    label: 'Created'    },
  { key: 'assigned',   label: 'Assigned'   },
  { key: 'active',     label: 'Active'     },
  { key: 'processing', label: 'Processing' },
  { key: 'review',     label: 'Review'     },
  { key: 'complete',   label: 'Complete'   },
]

const statusSteps = computed(() => {
  const mode    = inspection.value?.typist_mode
  const isAi    = inspection.value?.typist_is_ai
  const isAiMode = isAi || mode === 'ai_instant' || mode === 'ai_room'
  const isHuman  = mode === 'human'
  if (isAiMode) {
    // AI reports: active → complete directly — no Processing, no Review
    return allStatusSteps.filter(s => s.key !== 'processing' && s.key !== 'review')
  }
  if (isHuman) {
    // Human typist: full pipeline
    return allStatusSteps
  }
  // No mode set: omit Processing (no typist typing queue) but keep Review
  return allStatusSteps.filter(s => s.key !== 'processing')
})

const currentStepIndex = computed(() => {
  if (!inspection.value) return 0
  return statusSteps.value.findIndex(s => s.key === inspection.value.status)
})

const canEdit = computed(() => authStore.isAdmin || authStore.isManager)
// Postpone = remove the date from a booked, not-yet-started job so it can be rescheduled later.
const isScheduledStatus = computed(() => ['created', 'assigned'].includes(inspection.value?.status))
const canPostpone = computed(() => canEdit.value && isScheduledStatus.value && !!inspection.value?.conduct_date)
const isPostponed = computed(() => isScheduledStatus.value && !inspection.value?.conduct_date)

async function postponeInspection() {
  const ok = await confirmDialog.ask(
    'Remove the date so this inspection waits, undated, until it is rescheduled? The clerk stays assigned.',
    { title: 'Postpone inspection', confirmText: 'Postpone' })
  if (!ok) return
  try {
    await saveInspection({
      conduct_date: null, conduct_time_preference: null, scheduled_date: null,
    })
    toast.success('Inspection postponed')
  } catch (error) {
    console.error('Failed to postpone:', error)
    toast.error('Failed to postpone')
  }
}

// Tenant arrangement only applies to dated, not-yet-started check ins/outs.
const showTenantConfirm = computed(() =>
  canEdit.value &&
  !!inspection.value?.conduct_date &&
  ['check_in', 'inventory', 'check_out'].includes(inspection.value?.inspection_type) &&
  ['created', 'assigned'].includes(inspection.value?.status))

const sourceCheckInCandidates = computed(() => {
  if (!inspection.value) return []
  return propertyHistory.value.filter(h =>
    h.inspection_type === 'check_in' &&
    h.has_report_data &&
    h.id !== inspection.value.id
  )
})

const canAdvance = computed(() => {
  if (!inspection.value) return false
  if (authStore.isClient) return false
  if (currentStepIndex.value >= statusSteps.value.length - 1) return false
  if (authStore.isAdmin || authStore.isManager) return true
  const clerkAllowed = ['assigned', 'active']
  return clerkAllowed.includes(inspection.value.status)
})

const canGoBack = computed(() => {
  if (!inspection.value) return false
  if (currentStepIndex.value === 0) return false
  return authStore.isAdmin || authStore.isManager
})

const nextStep = computed(() => statusSteps.value[currentStepIndex.value + 1] ?? null)
const prevStep = computed(() => statusSteps.value[currentStepIndex.value - 1] ?? null)

// Clients only see created → assigned → complete in the progress track
const clientVisibleStatuses = ['created', 'assigned', 'complete']
const displayStatusSteps = computed(() => {
  if (!authStore.isClient) return statusSteps.value
  return statusSteps.value.filter(s => clientVisibleStatuses.includes(s.key))
})
const displayStepIndex = computed(() => {
  if (!inspection.value) return 0
  const idx = displayStatusSteps.value.findIndex(s => s.key === inspection.value.status)
  // If current status is not in display set (e.g. active/processing for client),
  // find the last step that precedes the current real status
  if (idx !== -1) return idx
  const realIdx = statusSteps.value.findIndex(s => s.key === inspection.value.status)
  let closest = 0
  displayStatusSteps.value.forEach((s, i) => {
    if (statusSteps.value.findIndex(ss => ss.key === s.key) < realIdx) closest = i
  })
  return closest
})

// Status colour theming
const statusColors = {
  created:    { bg: '#f1f5f9', text: '#475569', dot: '#94a3b8' },
  assigned:   { bg: '#eff6ff', text: '#1d4ed8', dot: '#3b82f6' },
  active:     { bg: '#f0fdf4', text: '#16a34a', dot: '#22c55e' },
  processing: { bg: '#fffbeb', text: '#d97706', dot: '#f59e0b' },
  review:     { bg: '#fdf4ff', text: '#9333ea', dot: '#a855f7' },
  complete:   { bg: '#f0fdf4', text: '#15803d', dot: '#16a34a' }
}

const displayClientEmail = computed(() => {
  if (inspection.value?.client_email_override) {
    return inspection.value.client_email_override
  }
  return inspection.value?.client?.email || 'Not set'
})

// Check In / Inventory: the specific time booked is the check-in time, and
// the clerk must arrive earlier based on job size (1hr for 1-2 beds, 2hr for
// 3+ beds). Check Out (and everything else): the specific time booked is the
// clerk's arrival time itself. Mirrors the calendar block logic in
// InspectionsView.vue.
const displayTimePreference = computed(() => {
  const insp = inspection.value
  if (!insp?.conduct_time_preference) return 'Anytime'
  const pref = insp.conduct_time_preference
  if (pref === 'anytime') return 'Anytime'
  if (pref === 'am') return 'AM (Morning)'
  if (pref === 'pm') return 'PM (Afternoon)'
  if (pref.startsWith('specific:')) {
    const [, time] = pref.split(':')
    const [hourStr, minuteStr] = time.split('_')
    const specificMins = Number(hourStr) * 60 + Number(minuteStr)
    const durationMins = Number(insp.property?.bedrooms) >= 3 ? 120 : 60
    const toHHMM = m => {
      const wrapped = ((m % 1440) + 1440) % 1440
      return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`
    }
    if (['check_in', 'inventory'].includes(insp.inspection_type)) {
      return `Arrive ${toHHMM(specificMins - durationMins)} — Check-In ${toHHMM(specificMins)}`
    }
    return `Arrive ${toHHMM(specificMins)}`
  }
  return 'Anytime'
})

// Same preview shown in the Edit Conduct Date & Time modal while the admin
// is actively choosing a specific time, before saving.
const editSchedulePreview = computed(() => {
  if (editForms.value.time_preference !== 'specific') return ''
  const specificMins = Number(editForms.value.time_hour) * 60 + Number(editForms.value.time_minute)
  const durationMins = Number(inspection.value?.property?.bedrooms) >= 3 ? 120 : 60
  const toHHMM = m => {
    const wrapped = ((m % 1440) + 1440) % 1440
    return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`
  }
  if (['check_in', 'inventory'].includes(inspection.value?.inspection_type)) {
    return `Clerk arrives ${toHHMM(specificMins - durationMins)} — check-in at ${toHHMM(specificMins)}`
  }
  return `Clerk arrives ${toHHMM(specificMins)} — job runs until ${toHHMM(specificMins + durationMins)}`
})

function convertDateToUKFormat(isoDate) {
  if (!isoDate) return ''
  const date = new Date(isoDate)
  const day = String(date.getDate()).padStart(2, '0')
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const year = date.getFullYear()
  return `${day}/${month}/${year}`
}

// Put a fresh inspection record on the page and rebuild the edit forms from it,
// without touching `loading` (which would blank the whole page).
function applyInspection(data) {
  inspection.value = data

  if (inspection.value.conduct_date) {
    editForms.value.conduct_date = inspection.value.conduct_date.split('T')[0]
  } else {
    editForms.value.conduct_date = ''
  }

  const timePref = inspection.value.conduct_time_preference || 'anytime'
  if (timePref.startsWith('specific:')) {
    editForms.value.time_preference = 'specific'
    const [, time] = timePref.split(':')
    const [hour, minute] = time.split('_')
    editForms.value.time_hour = hour
    editForms.value.time_minute = minute
  } else {
    editForms.value.time_preference = timePref
    editForms.value.time_hour = '09'
    editForms.value.time_minute = '00'
  }

  editForms.value.template_id = inspection.value.template_id
  editForms.value.inspector_id = inspection.value.inspector?.id || null
  editForms.value.typist_id   = inspection.value.typist?.id || null
  editForms.value.typist_mode = inspection.value.typist_mode || null
  editForms.value.key_location = inspection.value.key_location || ''
  editForms.value.key_return = inspection.value.key_return || ''
  editForms.value.reference_number = inspection.value.reference_number || ''
  editForms.value.internal_notes   = inspection.value.internal_notes   || ''
  editForms.value.tenant_name      = inspection.value.tenant_name      || ''
  editForms.value.tenant_email    = inspection.value.tenant_email  || ''
  editForms.value.deposit_amount  = inspection.value.deposit_amount != null ? String(inspection.value.deposit_amount) : ''
  editForms.value.deposit_scheme  = inspection.value.deposit_scheme || ''
  editForms.value.deposit_ref     = inspection.value.deposit_ref    || ''
  editForms.value.landlord_email  = inspection.value.landlord_email || ''
  editForms.value.client_email_override = inspection.value.client_email_override || inspection.value.client?.email || ''
  localPhoto.value = inspection.value.property?.overview_photo || null
}

// silent: refresh in place (no full-page "Loading…"), e.g. after an upload.
async function fetchInspection({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    const response = await api.getInspection(route.params.id)
    applyInspection(response.data)
    fetchSignatures()
    if (authStore.isAdmin) fetchActivityLog()
  } catch (error) {
    console.error('Failed to fetch inspection:', error)
    toast.error('Failed to load inspection')
    if (!silent) router.push('/inspections')
  } finally {
    if (!silent) loading.value = false
  }
}

// Save changes and update the page from the server's reply — no reload.
async function saveInspection(updates) {
  const res = await api.updateInspection(inspection.value.id, updates, { params: { return: 'detail' } })
  applyInspection(res.data)
  if (authStore.isAdmin) fetchActivityLog()
  return res
}

async function fetchTemplates() {
  try {
    const response = await api.getTemplates()
    templates.value = response.data
  } catch (error) {
    console.error('Failed to fetch templates:', error)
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

// Anyone who can carry out an inspection: clerks, plus managers and admins
const clerks  = computed(() => users.value.filter(u => ['clerk', 'manager', 'admin'].includes(u.role)))
// Hide clerks who are unavailable at this inspection's date/time (the currently assigned clerk stays listed)
const { unavailableIds } = useUnavailableUsers(
  () => inspection.value?.conduct_date,
  () => inspection.value?.conduct_time_preference,
)
const assignableClerks = computed(() =>
  clerks.value.filter(c => !unavailableIds.value.includes(c.id) || c.id === inspection.value?.inspector_id))
const typists = computed(() => users.value.filter(u => u.role === 'typist'))

async function updateField(field, value, extra = {}) {
  try {
    await saveInspection({ [field]: value, ...extra })
    toast.success('Saved')
    showEditConductDate.value = false
    showEditTemplate.value = false
    showEditClerk.value = false
    showEditTypist.value = false
    showEditTypistMode.value = false
    showEditKeyLocation.value = false
    showEditKeyReturn.value = false
    showEditNotes.value = false
    showEditTenantEmail.value   = false
    showEditLandlordEmail.value = false
    showEditClientEmail.value   = false
  } catch (error) {
    const body = error.response?.data
    if (error.response?.status === 422 && body?.code === 'clerk_unavailable') {
      if (body.can_override && window.confirm(`${body.error}

Override their availability and save anyway?`)) {
        return updateField(field, value, { ...extra, override_availability: true })
      }
      toast.warning(body.error)
      return
    }
    console.error('Failed to update:', error)
    toast.error('Failed to update')
  }
}

async function openSourcePicker() {
  showSourcePicker.value = true
  if (propertyHistory.value.length) return
  historyLoading.value = true
  try {
    const res = await api.getPropertyHistory(inspection.value.property_id)
    propertyHistory.value = res.data
  } catch {
    toast.error('Failed to load property history')
  } finally {
    historyLoading.value = false
  }
}

async function applySourceInspection() {
  if (!selectedSourceId.value) return
  applyingSource.value = true
  try {
    const res = await api.applySourceInspection(inspection.value.id, selectedSourceId.value)
    inspection.value = res.data
    showSourcePicker.value = false
    selectedSourceId.value = null
    toast.success('Template and report data copied from previous report')
  } catch (e) {
    toast.error(e?.response?.data?.error || 'Failed to apply source inspection')
  } finally {
    applyingSource.value = false
  }
}

async function saveRefNumber() {
  const newVal = (editForms.value.reference_number || '').trim() || null
  const oldVal = inspection.value.reference_number || null
  if (newVal === oldVal) return
  try {
    await api.updateInspection(inspection.value.id, { reference_number: newVal })
    inspection.value.reference_number = newVal
    toast.success('Reference number saved')
  } catch (e) {
    console.error('Failed to save reference number:', e)
    toast.error('Failed to save reference number')
    editForms.value.reference_number = oldVal || ''
  }
}

async function updateDepositDetails() {
  try {
    await saveInspection({
      deposit_amount: editForms.value.deposit_amount ? parseFloat(editForms.value.deposit_amount) : null,
      deposit_scheme: editForms.value.deposit_scheme || null,
      deposit_ref:    editForms.value.deposit_ref    || null,
    })
    toast.success('Deposit details updated')
    showEditDeposit.value = false
  } catch (error) {
    console.error('Failed to update deposit details:', error)
    toast.error('Failed to update')
  }
}

async function updateTenantDetails() {
  try {
    await saveInspection({
      tenant_name:  editForms.value.tenant_name,
      tenant_email: editForms.value.tenant_email,
    })
    toast.success('Tenant details updated')
    showEditTenantEmail.value = false
  } catch (error) {
    console.error('Failed to update tenant details:', error)
    toast.error('Failed to update')
  }
}

async function saveConductDateTime() {
  try {
    const updates = {}
    if (editForms.value.conduct_date) {
      updates.conduct_date = editForms.value.conduct_date + 'T00:00:00'
    }
    let timePreference = editForms.value.time_preference
    if (timePreference === 'specific') {
      timePreference = `specific:${editForms.value.time_hour}_${editForms.value.time_minute}`
    }
    updates.conduct_time_preference = timePreference
    await saveInspection(updates)
    toast.success('Date and time updated')
    showEditConductDate.value = false
  } catch (error) {
    console.error('Failed to update:', error)
    toast.error('Failed to update date and time')
  }
}

async function changeStatus(newStatus) {
  const label = statusSteps.value.find(s => s.key === newStatus)?.label
  const ok = await confirmDialog.ask(`Move inspection to "${label}"?`, { title: 'Change status', confirmText: 'Move' })
  if (!ok) return
  try {
    await api.updateInspection(inspection.value.id, { status: newStatus })
    inspection.value.status = newStatus
    toast.success(`Status updated to ${statusSteps.value.find(s => s.key === newStatus)?.label}`)
  } catch (error) {
    console.error('Failed to change status:', error)
    toast.error('Failed to update status')
  }
}

async function advanceStatus() {
  if (!nextStep.value) return
  await changeStatus(nextStep.value.key)
}

async function revertStatus() {
  if (!prevStep.value) return
  await changeStatus(prevStep.value.key)
}

function formatDate(dateString) {
  if (!dateString) return 'Not set'
  return convertDateToUKFormat(dateString)
}

// ── Activity Log ────────────────────────────────────────────────────
// Lifecycle timeline: created → details added (office) → fetched to phone →
// started (on-site) → synced (phone → server) → completed. See
// backend/services/activity_log.py for how each event actually gets logged.
const activityLog = ref([])
const activityLoading = ref(false)

async function fetchActivityLog() {
  if (!inspection.value?.id) return
  // Only show the loading state the first time; later refreshes swap the list in quietly.
  activityLoading.value = !activityLog.value.length
  try {
    const response = await api.getInspectionActivity(inspection.value.id)
    activityLog.value = response.data
  } catch (error) {
    console.error('Failed to fetch activity log:', error)
  } finally {
    activityLoading.value = false
  }
}

const ACTIVITY_META = {
  created:       { label: 'Created',            icon: '✦' },
  details_added: { label: 'Details added',      icon: '✎' },
  fetched:       { label: 'Fetched to app',     icon: '↓' },
  started:       { label: 'Started',            icon: '▶' },
  synced:        { label: 'Synced',             icon: '↻' },
  completed:     { label: 'Completed',          icon: '✓' },
  email_sent:    { label: 'Report emailed',     icon: '✉' },
  email_failed:  { label: 'Report email failed', icon: '⚠' },
}

function activityMeta(eventType) {
  return ACTIVITY_META[eventType] || { label: eventType, icon: '•' }
}

function formatActivityTime(dateString) {
  if (!dateString) return ''
  // created_at is stored as UTC but serialised without a zone suffix — without the 'Z'
  // the browser would read it as local time and the London conversion would be off.
  const utc = /(Z|[+-]\d{2}:?\d{2})$/.test(dateString) ? dateString : `${dateString}Z`
  return new Date(utc).toLocaleString('en-GB', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZone: 'Europe/London',
  })
}

// ── Transcription export ────────────────────────────────────────────
const transcriptCount = computed(() => {
  if (!inspection.value?.report_data) return 0
  try {
    const rd = JSON.parse(inspection.value.report_data)
    return (rd._transcriptionLog || []).length
  } catch { return 0 }
})

function exportTranscription() {
  let rd = {}
  try { rd = JSON.parse(inspection.value.report_data || '{}') } catch { rd = {} }

  const log  = rd._transcriptionLog || []
  const insp = inspection.value
  const addr = insp.property?.address || 'Unknown property'
  const ref  = insp.reference_number || `#${insp.id}`
  const type = (insp.inspection_type || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
  const date = formatDate(insp.conduct_date)
  const now  = new Date().toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' })
  const div  = '─'.repeat(52)

  const lines = [
    'TRANSCRIPTION LOG',
    div,
    `Property:  ${addr}`,
    `Reference: ${ref}`,
    `Type:      ${type}`,
    `Date:      ${date}`,
    `Exported:  ${now}`,
    div,
  ]

  if (!log.length) {
    lines.push('', 'No transcripts stored for this inspection.')
    lines.push('Transcripts are recorded when AI transcription is used on the mobile app.')
  } else {
    // Human-readable label for instant-mode command codes
    function fmtCommand(cmd, field) {
      const f = field === 'description' ? ' (description)' : field === 'condition' ? ' (condition)' : ''
      if (cmd === 'delete')    return 'PLEASE DELETE'
      if (cmd === 'add_sub')   return 'ADD SUB-ITEM'
      if (cmd === 'overwrite') return `AMEND${f}`
      if (cmd === 'append')    return `ADD TO${f}`
      return cmd.toUpperCase()
    }
    // Human-readable label for room-mode per-item action flags
    function fmtRoomActions(f) {
      const parts = []
      if (f._delete)                        parts.push('PLEASE DELETE')
      if (f._descAction === 'overwrite')    parts.push('AMEND DESCRIPTION')
      if (f._descAction === 'append')       parts.push('ADD TO DESCRIPTION')
      if (f._condAction === 'overwrite')    parts.push('AMEND CONDITION')
      if (f._condAction === 'append')       parts.push('ADD TO CONDITION')
      if (Array.isArray(f._subs) && f._subs.length) parts.push('ADD SUB-ITEM')
      return parts.join(' + ')
    }

    const SKIP_FIELDS = new Set(['_subs', '_sid', 'name', '_descAction', '_condAction', '_delete'])
    for (let i = 0; i < log.length; i++) {
      const entry = log[i]
      const modeLabel = entry.mode === 'room' ? 'Room Mode' : 'Instant Mode'
      const ts = entry.timestamp
        ? new Date(entry.timestamp).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
        : ''

      lines.push(
        '',
        `Entry ${i + 1} of ${log.length} — ${modeLabel}`,
        `Room:  ${entry.room || 'Unknown'}`,
        ...(entry.item    ? [`Item:  ${entry.item}`]                            : []),
        ...(ts            ? [`Time:  ${ts}`]                                    : []),
        ...(entry.command ? [`Command: ${fmtCommand(entry.command, entry.commandField)}`] : []),
        div,
        'TRANSCRIPT (Whisper):',
        entry.transcript || '(empty)',
        '',
        'AI RESULT (Claude):',
      )

      if (entry.mode === 'room' && entry.filled && typeof entry.filled === 'object') {
        for (const [itemId, fields] of Object.entries(entry.filled)) {
          const f = fields
          const name    = f.name || itemId
          const actions = fmtRoomActions(f)
          lines.push(`  [${name}]${actions ? `  ← ${actions}` : ''}`)
          if (f._delete) {
            lines.push('    (item deleted)')
            continue
          }
          for (const [key, val] of Object.entries(f)) {
            if (SKIP_FIELDS.has(key) || val == null || val === '') continue
            const label = key.replace(/([A-Z])/g, ' $1').replace(/^./, s => s.toUpperCase()).trim()
            const text  = String(val).replace(/\\n/g, '\n' + ' '.repeat(18))
            lines.push(`    ${label.padEnd(13)}: ${text}`)
          }
          const subs = f._subs || []
          for (let j = 0; j < subs.length; j++) {
            const s = subs[j]
            lines.push(`    Sub-item ${j + 1}:`)
            if (s.description) lines.push(`      Description : ${s.description.replace(/\\n/g, '\n                    ')}`)
            if (s.condition)   lines.push(`      Condition   : ${s.condition.replace(/\\n/g, '\n                    ')}`)
          }
        }
        // Flags from the deterministic detectors (unmatched delete, missing item, sub-item
        // shortfall, cross-item duplicate) that survived the server's one automatic retry —
        // surfaced here so a reviewer can tell "confirmed empty" apart from "model forgot",
        // which the AI RESULT block above cannot show on its own.
        if (Array.isArray(entry.ambiguous) && entry.ambiguous.length > 0) {
          lines.push('', '  ⚠ NEEDS REVIEW:')
          for (const a of entry.ambiguous) {
            lines.push(`    - ${a.item_name}: ${a.detail}`)
          }
        }
      } else if (entry.command === 'delete') {
        lines.push('  (item deleted)')
      } else if (entry.command === 'add_sub' && entry.filled?._subs) {
        const subs = entry.filled._subs
        for (let j = 0; j < subs.length; j++) {
          const s = subs[j]
          lines.push(`  Sub-item ${j + 1}:`)
          if (s.description) lines.push(`    Description : ${s.description.replace(/\\n/g, '\n                  ')}`)
          if (s.condition)   lines.push(`    Condition   : ${s.condition.replace(/\\n/g, '\n                  ')}`)
        }
      } else if (entry.filled && typeof entry.filled === 'object') {
        for (const [key, val] of Object.entries(entry.filled)) {
          if (SKIP_FIELDS.has(key) || val == null || val === '') continue
          const label = key.replace(/([A-Z])/g, ' $1').replace(/^./, s => s.toUpperCase()).trim()
          const text  = String(val).replace(/\\n/g, '\n' + ' '.repeat(15))
          lines.push(`  ${label.padEnd(13)}: ${text}`)
        }
        const subs = (entry.filled || {})._subs || []
        for (let j = 0; j < subs.length; j++) {
          const s = subs[j]
          lines.push(`  Sub-item ${j + 1}:`)
          if (s.description) lines.push(`    Description : ${s.description.replace(/\\n/g, '\n                  ')}`)
          if (s.condition)   lines.push(`    Condition   : ${s.condition.replace(/\\n/g, '\n                  ')}`)
        }
      } else {
        lines.push('  (no AI result recorded)')
      }

      lines.push(div)
    }
  }

  const blob = new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' })
  const url  = URL.createObjectURL(blob)
  const a    = document.createElement('a')
  a.href     = url
  a.download = `transcription-${ref.replace(/[^a-z0-9]/gi, '-').toLowerCase()}-${insp.id}.txt`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

// ── Property photo ──────────────────────────────────────────────────
function onPhotoFileChange(e) {
  const file = e.target.files[0]
  if (!file) return
  if (file.size > 8 * 1024 * 1024) { toast.error('Photo must be under 8MB'); return }
  const reader = new FileReader()
  reader.onload = (ev) => { localPhoto.value = ev.target.result }
  reader.readAsDataURL(file)
}

async function savePhoto() {
  if (!inspection.value?.property_id) return
  photoUploading.value = true
  try {
    await api.updateProperty(inspection.value.property_id, { overview_photo: localPhoto.value })
    if (inspection.value.property) inspection.value.property.overview_photo = localPhoto.value
    toast.success('Property photo saved')
    showPhotoModal.value = false
  } catch {
    toast.error('Failed to save photo')
  } finally {
    photoUploading.value = false
  }
}


// ── Share PDF — send to user-supplied addresses ─────────────────────
async function sendSharedPdf() {
  const raw    = sharePdfEmails.value.trim()
  const emails = raw.split(',').map(e => e.trim()).filter(Boolean)
  if (!emails.length) { toast.error('Please enter at least one email address'); return }

  sharePdfSending.value = true
  try {
    await api.sharePdf(inspection.value.id, emails, sharePdfNotes.value.trim())
    toast.success(`Report is being sent to ${emails.join(', ')} — allow a minute for delivery`)
    showSharePdf.value   = false
    sharePdfEmails.value = ''
    sharePdfNotes.value  = ''
  } catch (err) {
    toast.error(err.response?.data?.error || 'Failed to queue report — check your connection and try again')
  } finally {
    sharePdfSending.value = false
  }
}

// ── Save as Template ─────────────────────────────────────────────────
function openSaveAsTemplate() {
  saveTemplateForm.value = {
    name: inspection.value.property_address || '',
    inspection_type: inspection.value.inspection_type || 'check_in',
  }
  showSaveAsTemplate.value = true
}

async function submitSaveAsTemplate() {
  if (!saveTemplateForm.value.name.trim()) { toast.error('Please enter a template name'); return }
  saveTemplateSaving.value = true
  try {
    const res = await api.saveAsTemplate(inspection.value.id, {
      name: saveTemplateForm.value.name.trim(),
      inspection_type: saveTemplateForm.value.inspection_type,
    })
    const { name, room_count, item_count } = res.data
    toast.success(`Template "${name}" saved — ${room_count} rooms, ${item_count} items`)
    showSaveAsTemplate.value = false
  } catch (err) {
    toast.error(err.response?.data?.error || 'Failed to save template')
  } finally {
    saveTemplateSaving.value = false
  }
}

// ── Orphaned photo recovery ───────────────────────────────────────────
// Lists S3 photos still in storage but no longer referenced by report_data —
// e.g. a stale mobile sync overwrote the pointer with an old local file:// path.
const orphanedLoading = ref(false)
const orphanedModal   = ref(false)
const orphanedResult  = ref(null)

// Multi-select + reassign target — attaches selected photos directly onto a
// room item's _photos array (no download/re-upload round-trip needed, since
// the photo is already hosted and valid).
const selectedOrphanKeys = ref(new Set())
const reassignRoomKey    = ref('')
const reassignItemId     = ref('')
const reassigning        = ref(false)

// Room/item options sourced from the inspection's own template, applying the
// same renamed/hidden/custom-room overrides the report editor uses.
const orphanRooms = computed(() => {
  if (!previewTemplate.value) return []
  let rd = {}
  try { rd = JSON.parse(inspection.value?.report_data || '{}') } catch { rd = {} }
  const roomNames   = rd._roomNames   || {}
  const hiddenRooms = rd._hiddenRooms || []

  const rooms = []
  for (const sec of (previewTemplate.value.sections || [])) {
    if (sec.section_type !== 'room') continue
    const key = String(sec.id)
    if (hiddenRooms.includes(key)) continue
    rooms.push({
      key,
      name: roomNames[key] || sec.name,
      // Room Overview is a valid attach target too (report_data[key]._overview._photos) —
      // list it first so it's always reachable, not just individual items.
      items: [
        { id: '_overview', name: 'Room Overview' },
        ...(sec.items || []).map(i => ({ id: String(i.id), name: i.name })),
      ],
    })
  }
  for (const cr of (rd._customRooms || [])) {
    if (hiddenRooms.includes(cr.key)) continue
    rooms.push({
      key: cr.key,
      name: roomNames[cr.key] || cr.name || 'Room',
      items: [{ id: '_overview', name: 'Room Overview' }],
    })
  }
  return rooms
})

const orphanItemOptions = computed(() =>
  orphanRooms.value.find(r => r.key === reassignRoomKey.value)?.items || []
)

function onOrphanRoomChange() {
  reassignItemId.value = ''
}

function toggleOrphanKey(key) {
  const next = new Set(selectedOrphanKeys.value)
  next.has(key) ? next.delete(key) : next.add(key)
  selectedOrphanKeys.value = next
}
function selectAllOrphans() {
  selectedOrphanKeys.value = new Set((orphanedResult.value?.orphaned || []).map(o => o.key))
}
function clearOrphanSelection() {
  selectedOrphanKeys.value = new Set()
}

async function openOrphanedPhotos() {
  if (orphanedLoading.value) return
  orphanedLoading.value = true
  try {
    const res = await api.getOrphanedPhotos(inspection.value.id)
    orphanedResult.value = res.data
    clearOrphanSelection()
    reassignRoomKey.value = ''
    reassignItemId.value  = ''
    orphanedModal.value   = true
  } catch (err) {
    console.error('Orphaned photo lookup error:', err)
    toast.error(err.response?.data?.error || 'Could not check for orphaned photos')
  } finally {
    orphanedLoading.value = false
  }
}

async function attachSelectedOrphans() {
  if (!selectedOrphanKeys.value.size || !reassignRoomKey.value || !reassignItemId.value || reassigning.value) return
  reassigning.value = true
  try {
    const keys = Array.from(selectedOrphanKeys.value)
    await api.reassignOrphanedPhotos(inspection.value.id, keys, reassignRoomKey.value, reassignItemId.value)
    toast.success(`${keys.length} photo${keys.length !== 1 ? 's' : ''} attached`)
    orphanedResult.value.orphaned = orphanedResult.value.orphaned.filter(o => !selectedOrphanKeys.value.has(o.key))
    orphanedResult.value.still_referenced += keys.length
    clearOrphanSelection()
  } catch (err) {
    console.error('Reassign error:', err)
    toast.error(err.response?.data?.error || 'Could not attach photos')
  } finally {
    reassigning.value = false
  }
}

// ── Server-side PDF export ───────────────────────────────────────────
const pdfPreviewing = ref(false)
async function previewServerPdf() {
  if (pdfPreviewing.value) return
  pdfPreviewing.value = true
  try {
    const resp = await api.previewPdf(inspection.value.id)
    // When the server returns an error (4xx/5xx with responseType:'blob'),
    // the blob MIME type will be 'application/json' — decode it to get the message.
    if (resp.data.type === 'application/json') {
      const text   = await resp.data.text()
      const parsed = JSON.parse(text)
      throw new Error(parsed.error || 'Server error')
    }
    // Derive filename from Content-Disposition header (set by the backend).
    const disposition = resp.headers?.['content-disposition'] || ''
    const match = disposition.match(/filename="?([^";\n]+)"?/)
    const fname = match ? match[1] : `report_${inspection.value.id}.pdf`

    // Use a.download (not target='_blank') — browsers block window.open() and
    // _blank anchor clicks that happen after an async gap (user gesture is lost).
    // Downloads are never subject to popup blocking.
    const url = URL.createObjectURL(resp.data)
    const a   = document.createElement('a')
    a.href     = url
    a.download = fname
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    setTimeout(() => URL.revokeObjectURL(url), 5_000)
  } catch (err) {
    console.error('PDF export error:', err)
    toast.error(err.message || 'PDF generation failed — check the console for details')
  } finally {
    pdfPreviewing.value = false
  }
}

// ── Preview branding ────────────────────────────────────────────────
const previewTemplate = computed(() => {
  if (!inspection.value?.template_id) return null
  return templates.value.find(t => t.id === inspection.value.template_id) || null
})

const previewBranding = computed(() => ({
  primaryColor:    inspection.value?.client?.primary_color || '#1E3A8A',
  reportColor:     inspection.value?.client?.report_color_override || inspection.value?.client?.primary_color || '#1E3A8A',
  headerTextColor: inspection.value?.client?.report_header_text_color || '#FFFFFF',
  bodyTextColor:   inspection.value?.client?.report_body_text_color   || '#1e293b',
  clientName:      inspection.value?.client?.name || 'Client',
  logoText:        (inspection.value?.client?.name || 'CL').split(' ').map(w => w[0]).join('').slice(0,2).toUpperCase(),
  logoUrl:         inspection.value?.client?.logo || null,
  photoUrl:        localPhoto.value || inspection.value?.property?.overview_photo || null,
  disclaimer:      inspection.value?.client?.report_disclaimer || null,
}))

async function fetchSignatures() {
  if (!inspection.value?.id) return
  try {
    const res = await api.get(`/inspections/${inspection.value.id}/signatures`)
    signatures.value = res.data
  } catch (e) {
    console.error('Failed to load signatures:', e)
  }
}

function sigForRole(role) {
  return signatures.value.find(s => s.role === role) || null
}

async function sendSigningLinks(roles) {
  sendingLinks.value = true
  try {
    const res = await api.post(`/inspections/${inspection.value.id}/signing-links`, { roles })
    const results = res.data
    const failed = Object.entries(results).filter(([, v]) => !v.sent)
    if (failed.length === 0) {
      toast.success('Signing link(s) sent successfully')
    } else {
      failed.forEach(([role, v]) => toast.error(`${role}: ${v.error || 'Failed to send'}`))
    }
    await fetchSignatures()
  } catch (e) {
    toast.error('Failed to send signing links')
  } finally {
    sendingLinks.value = false
  }
}

onMounted(() => {
  fetchInspection()
  fetchTemplates()
  fetchUsers()
})
</script>

<template>
  <div class="inspection-detail">
    <div v-if="loading" class="loading">Loading inspection...</div>

    <div v-else-if="inspection">
      <!-- Header -->
      <div class="detail-header">
        <button @click="router.push('/inspections')" class="btn-back">← Inspections</button>
        <div class="header-center">
          <div class="inspection-id-badge">#{{ inspection.id }}</div>
          <div class="header-title-row">
            <h1>{{ inspection.inspection_type?.replace(/_/g, ' ').toUpperCase() }}</h1>
            <div v-if="inspection.conduct_date" class="header-date-chip">
              {{ new Date(inspection.conduct_date).toLocaleDateString('en-GB', { weekday:'short', day:'2-digit', month:'short', year:'numeric' }) }}
            </div>
          </div>
          <div class="header-address">{{ inspection.property_address }}</div>
        </div>
        <div class="header-branding">
          <!-- Reference number — inline editable, saves on blur / Enter -->
          <div class="ref-number-box">
            <span class="ref-pencil">✎</span>
            <input
              v-if="canEdit"
              type="text"
              class="ref-number-input"
              v-model="editForms.reference_number"
              placeholder="Reference"
              maxlength="100"
              @blur="saveRefNumber"
              @keyup.enter="$event.target.blur()"
            />
            <span v-else class="ref-number-display">{{ inspection.reference_number || '' }}</span>
          </div>

          <!-- Logo + client name stacked -->
          <div class="header-branding-logo">
            <div v-if="previewBranding.logoUrl" class="client-logo-wrap">
              <img :src="previewBranding.logoUrl" class="client-logo-img" :alt="previewBranding.clientName" />
            </div>
            <div v-else class="client-logo-initials" :style="{ background: previewBranding.primaryColor }">
              {{ previewBranding.logoText }}
            </div>
            <div class="client-name-header">{{ previewBranding.clientName }}</div>
          </div>
        </div>
      </div>

      <!-- Status + Workflow Action Bar -->
      <div class="workflow-bar">
        <!-- Progress track — clients only see created/assigned/complete -->
        <div class="status-track">
          <div
            v-for="(step, index) in displayStatusSteps"
            :key="step.key"
            class="status-step"
            :class="{
              'status-step--completed': index < displayStepIndex,
              'status-step--active': index === displayStepIndex,
              'status-step--pending': index > displayStepIndex
            }"
          >
            <div class="step-bubble">
              <svg v-if="index < displayStepIndex" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
              <span v-else class="step-num">{{ index + 1 }}</span>
            </div>
            <span class="step-label">{{ step.label }}</span>
            <div v-if="index < displayStatusSteps.length - 1" class="step-connector" :class="{ 'step-connector--done': index < displayStepIndex }"></div>
          </div>
        </div>

        <!-- Action buttons -->
        <div class="workflow-actions">
          <!-- Current status badge — clients see 'In Progress' for active/processing/review -->
          <div
            class="current-status-badge"
            :style="{
              background: statusColors[inspection.status]?.bg,
              color: statusColors[inspection.status]?.text
            }"
          >
            <div class="status-dot" :style="{ background: statusColors[inspection.status]?.dot }"></div>
            {{ authStore.isClient && !clientVisibleStatuses.includes(inspection.status)
                ? 'In Progress'
                : statusSteps.find(s => s.key === inspection.status)?.label }}
          </div>

          <!-- Back button (managers only) -->
          <button
            v-if="canGoBack"
            @click="revertStatus"
            class="btn-status-back"
            :title="`Move back to ${prevStep?.label}`"
          >
            ← {{ prevStep?.label }}
          </button>

          <!-- Advance button -->
          <button
            v-if="canAdvance"
            @click="advanceStatus"
            class="btn-status-advance"
            :style="{ background: statusColors[nextStep?.key]?.dot }"
          >
            Advance to {{ nextStep?.label }} →
          </button>

          <!-- Edit Report button — visible to admin/manager always; clerks/typists in active/processing/review; never to clients -->
          <button
            v-if="!authStore.isClient && (authStore.isAdmin || authStore.isManager || ['active', 'processing', 'review'].includes(inspection.status))"
            @click="router.push(`/inspections/${inspection.id}/report`)"
            class="btn-edit-report"
          >
            Edit Report
          </button>

          <!-- Complete state -->
          <div v-if="inspection.status === 'complete'" class="complete-badge">
            Inspection Complete
          </div>

          <!-- Export PDF — server-generated, opens in new tab (same output as Share PDF) -->
          <button
            v-if="inspection.status === 'complete'"
            @click="previewServerPdf"
            :disabled="pdfPreviewing"
            class="btn-export-pdf"
          >
            {{ pdfPreviewing ? 'Generating…' : '📄 Export PDF' }}
          </button>

          <!-- Recover Orphaned Photos — admin/manager only. Lists S3 photos that
               uploaded successfully at some point but are no longer referenced
               by report_data (e.g. a stale mobile sync overwrote the pointer). -->
          <button
            v-if="authStore.isAdmin || authStore.isManager"
            @click="openOrphanedPhotos"
            :disabled="orphanedLoading"
            class="btn-recover-photos"
          >
            {{ orphanedLoading ? 'Checking…' : '🔍 Recover Photos' }}
          </button>

          <!-- Share PDF — email to specified addresses -->
          <button
            v-if="inspection.status === 'complete'"
            @click="showSharePdf = true"
            class="btn-share-pdf"
          >
            📤 Share PDF
          </button>

          <!-- Save as Template — admin/manager only, complete inspections only -->
          <button
            v-if="inspection.status === 'complete' && (authStore.isAdmin || authStore.isManager)"
            @click="openSaveAsTemplate"
            class="btn-save-template"
          >
            🗂 Save as Template
          </button>

        </div>
      </div>

      <!-- Main Content -->
      <div class="content-grid">

        <!-- ── Left column ── -->
        <div class="left-col">

          <!-- OVERVIEW -->
          <div class="info-card photo-card">
            <div class="card-header">
              <h3>Property Overview</h3>
              <button class="btn-edit" @click="showPhotoModal = true">
                {{ localPhoto ? 'Edit Photo' : '+ Add Photo' }}
              </button>
            </div>
            <div class="photo-card-body">
              <img v-if="localPhoto" :src="localPhoto" alt="Property overview" class="property-photo-img" />
              <div v-else class="photo-placeholder">
                <span class="photo-icon">◻</span>
                <p>No overview photo yet</p>
                <p style="font-size:12px;opacity:0.7;">Appears on the report cover page</p>
              </div>
            </div>
          </div>

          <!-- PROPERTY INFO -->
          <div class="info-card" v-if="inspection.property">
            <div class="card-header">
              <h3>Property Information</h3>
            </div>
            <div class="card-content">
              <div class="address-container">
                <a
                  :href="`https://maps.google.com/?q=${encodeURIComponent(inspection.property.address)}`"
                  target="_blank"
                  class="map-button"
                  title="Open in Google Maps"
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
                </a>
                <p class="address-text">{{ inspection.property.address }}</p>
              </div>
              <div class="detail-row" v-if="inspection.property.property_type">
                <strong>Type:</strong>
                <span>{{ inspection.property.property_type }}</span>
              </div>
              <div class="detail-row" v-if="inspection.property.bedrooms">
                <strong>Bedrooms:</strong>
                <span>{{ inspection.property.bedrooms }}</span>
              </div>
              <div class="detail-row" v-if="inspection.property.bathrooms">
                <strong>Bathrooms:</strong>
                <span>{{ inspection.property.bathrooms }}</span>
              </div>
            </div>
          </div>

          <!-- CLIENT -->
          <div class="info-card" v-if="inspection.client">
            <div class="card-header">
              <h3>Client</h3>
            </div>
            <div class="card-content">
              <h4>{{ inspection.client.name }}</h4>
              <p v-if="inspection.client.company" class="company">{{ inspection.client.company }}</p>
            </div>
          </div>

          <!-- TEMPLATE -->
          <div class="info-card" v-if="!authStore.isClient">
            <div class="card-header">
              <h3>Template</h3>
              <div style="display:flex;gap:6px;align-items:center;">
                <button v-if="canEdit && inspection.client_booked" @click="showPdfCheckInUpload = true" class="btn-edit btn-edit-pdf">Upload PDF Check In</button>
                <button v-if="canEdit" @click="showEditTemplate = true" class="btn-edit">Edit</button>
              </div>
            </div>
            <div class="card-content">
              <p>{{ inspection.template_name || 'No template assigned' }}</p>
              <span class="badge">{{ inspection.inspection_type.replace('_', ' ').toUpperCase() }}</span>

              <!-- Previous report picker -->
              <div v-if="canEdit" class="source-report-row">
                <button
                  v-if="!showSourcePicker"
                  class="btn-source-report"
                  @click="openSourcePicker"
                >
                  Use previous report
                </button>

                <div v-else class="source-picker">
                  <div class="source-picker-header">
                    <span class="source-picker-label">Select a previous Check In</span>
                    <button class="source-picker-close" @click="showSourcePicker = false; selectedSourceId = null">✕</button>
                  </div>

                  <div v-if="historyLoading" class="source-picker-loading">Loading…</div>
                  <template v-else-if="sourceCheckInCandidates.length">
                    <select v-model="selectedSourceId" class="source-picker-select">
                      <option :value="null" disabled>Select a report…</option>
                      <option
                        v-for="h in sourceCheckInCandidates"
                        :key="h.id"
                        :value="h.id"
                      >
                        {{ h.reference_number || `#${h.id}` }}
                        <template v-if="h.conduct_date"> · {{ new Date(h.conduct_date).toLocaleDateString('en-GB') }}</template>
                        <template v-if="h.template_name"> · {{ h.template_name }}</template>
                      </option>
                    </select>
                    <button
                      class="btn-source-apply"
                      :disabled="!selectedSourceId || applyingSource"
                      @click="applySourceInspection"
                    >
                      {{ applyingSource ? 'Applying…' : 'Apply' }}
                    </button>
                  </template>
                  <p v-else class="source-picker-empty">No completed Check In reports found for this property.</p>
                </div>
              </div>
            </div>
          </div>

          <!-- INTERNAL NOTES -->
          <div class="info-card">
            <div class="card-header">
              <h3>Internal Notes</h3>
              <button v-if="canEdit" @click="showEditNotes = true" class="btn-edit">Edit</button>
            </div>
            <div class="card-content">
              <p class="notes-text">{{ inspection.internal_notes || 'No notes added yet' }}</p>
            </div>
          </div>

          <!-- TRANSCRIPTION LOG — admin only -->
          <div class="info-card" v-if="authStore.isAdmin">
            <div class="card-header">
              <h3>Transcription Log</h3>
            </div>
            <div class="card-content">
              <p class="notes-text" style="margin-bottom:10px;">
                {{ transcriptCount ? `${transcriptCount} transcript${transcriptCount !== 1 ? 's' : ''} stored` : 'No transcripts stored for this inspection.' }}
              </p>
              <button class="btn-secondary" :disabled="!transcriptCount" @click="exportTranscription">
                Export Transcription
              </button>
            </div>
          </div>

          <!-- ACTIVITY LOG — admin only -->
          <div class="info-card" v-if="authStore.isAdmin">
            <div class="card-header">
              <h3>Activity Log</h3>
            </div>
            <div class="card-content">
              <p v-if="activityLoading" class="notes-text">Loading…</p>
              <p v-else-if="!activityLog.length" class="notes-text">No activity recorded yet.</p>
              <ul v-else class="activity-list">
                <li v-for="event in activityLog" :key="event.id" class="activity-item">
                  <div class="activity-row">
                    <span class="activity-icon" :class="`activity-icon--${event.event_type}`">{{ activityMeta(event.event_type).icon }}</span>
                    <span class="activity-label">{{ activityMeta(event.event_type).label }}</span>
                    <span v-if="event.user_name" class="activity-user">— {{ event.user_name }}</span>
                    <span class="activity-time">{{ formatActivityTime(event.created_at) }}</span>
                  </div>
                  <div v-if="event.detail" class="activity-detail" :class="{ 'activity-detail--failed': event.event_type === 'email_failed' }">{{ event.detail }}</div>
                </li>
              </ul>
            </div>
          </div>

        </div><!-- /left-col -->

        <!-- ── Right column ── -->
        <div class="right-col">

          <!-- BOOKING CONFIRMATION + INVOICE PAID (split card) -->
          <div class="info-card split-card" v-if="authStore.isAdmin">

            <!-- Left: Booking Confirmation -->
            <div class="split-pane">
              <div class="card-header"><h3>Booking Confirmation</h3></div>
              <div class="card-content">
                <div class="confirmation-toggle-row">
                  <button
                    class="confirmation-toggle"
                    :class="inspection.confirmed ? 'confirmed' : 'unconfirmed'"
                    :disabled="!inspection.inspector_id"
                    :title="!inspection.inspector_id ? 'Assign a clerk before confirming' : ''"
                    @click="updateField('confirmed', !inspection.confirmed)"
                  >
                    <span class="toggle-dot"></span>
                    <span>{{ inspection.confirmed ? 'Confirmed' : 'Unconfirmed' }}</span>
                  </button>
                  <span v-if="!inspection.inspector_id" class="helper-text" style="margin-left:10px;">Requires a clerk</span>
                  <span v-else-if="inspection.confirmed_at" class="helper-text" style="margin-left:10px;">{{ formatDate(inspection.confirmed_at) }}</span>
                </div>
                <p class="helper-text" style="margin-top:8px;">
                  Confirming will send a booking confirmation email to the client.
                </p>
              </div>
            </div>

            <!-- Right: Invoice Paid -->
            <div class="split-pane split-pane-divider">
              <div class="card-header"><h3>Invoice</h3></div>
              <div class="card-content">
                <div class="confirmation-toggle-row">
                  <button
                    class="confirmation-toggle"
                    :class="inspection.invoice_paid ? 'confirmed' : 'unconfirmed'"
                    @click="updateField('invoice_paid', !inspection.invoice_paid)"
                  >
                    <span class="toggle-dot"></span>
                    <span>{{ inspection.invoice_paid ? 'Invoice Paid' : 'Invoice Unpaid' }}</span>
                  </button>
                </div>
              </div>
            </div>

          </div>

          <!-- CONDUCT DATE & TIME -->
          <div class="info-card">
            <div class="card-header">
              <h3>Conduct Date & Time</h3>
              <div v-if="canEdit" style="display:flex;gap:8px;">
                <button v-if="canPostpone" @click="postponeInspection" class="btn-edit">Postpone</button>
                <button @click="showEditConductDate = true" class="btn-edit">{{ isPostponed ? 'Set date' : 'Edit' }}</button>
              </div>
            </div>
            <div class="card-content">
              <template v-if="isPostponed">
                <p class="date-display">Postponed — no date</p>
                <p class="helper-text">Waiting to be rescheduled. Use "Set date" to book it in again.</p>
              </template>
              <template v-else>
                <p class="date-display">{{ formatDate(inspection.conduct_date) }}</p>
                <p class="time-display">🕐 {{ displayTimePreference }}</p>
              </template>
              <!-- Check In/Out arranged with the tenant — clears it from the "Admin tasks" on the job sheet -->
              <div v-if="showTenantConfirm" style="margin-top:12px;">
                <div class="confirmation-toggle-row">
                  <button
                    class="confirmation-toggle"
                    :class="inspection.tenant_confirmed ? 'confirmed' : 'unconfirmed'"
                    @click="updateField('tenant_confirmed', !inspection.tenant_confirmed)"
                  >
                    <span class="toggle-dot"></span>
                    <span>{{ inspection.tenant_confirmed ? 'Confirmed with Tenant' : 'Not Yet Confirmed with Tenant' }}</span>
                  </button>
                  <span v-if="inspection.tenant_confirmed && inspection.tenant_confirmed_at" class="helper-text" style="margin-left:10px;">{{ formatDate(inspection.tenant_confirmed_at) }}</span>
                </div>
                <p class="helper-text" style="margin-top:8px;">
                  Until confirmed, this stays on the assigned admin/manager's job sheet as a reminder to arrange it. Changing the date resets it.
                </p>
              </div>
            </div>
          </div>

          <!-- KEY INFORMATION -->
          <div class="info-card">
            <div class="card-header">
              <h3>Key Information</h3>
            </div>
            <div class="card-content">
              <div class="key-section">
                <div class="key-header">
                  <strong>Key Location</strong>
                  <button v-if="canEdit" @click="showEditKeyLocation = true" class="btn-edit-inline">✎</button>
                </div>
                <p>{{ inspection.key_location || 'Not specified' }}</p>
              </div>
              <div class="key-section">
                <div class="key-header">
                  <strong>Key Return</strong>
                  <button v-if="canEdit" @click="showEditKeyReturn = true" class="btn-edit-inline">✎</button>
                </div>
                <p>{{ inspection.key_return || 'Not specified' }}</p>
              </div>
            </div>
          </div>

          <!-- CONTACT INFORMATION -->
          <div class="info-card">
            <div class="card-header">
              <h3>Contact Information</h3>
            </div>
            <div class="card-content">
              <div class="contact-row">
                <strong>Email:</strong>
                <span>{{ displayClientEmail }}</span>
                <button v-if="canEdit" @click="showEditClientEmail = true" class="btn-edit-inline">✎</button>
              </div>
              <div class="contact-row" v-if="inspection.client?.phone">
                <strong>Phone:</strong>
                <span>{{ inspection.client.phone }}</span>
              </div>
              <div class="contact-row">
                <strong>Tenant:</strong>
                <span :style="!inspection.tenant_name && !inspection.tenant_email ? 'color:#94a3b8' : ''">
                  <template v-if="inspection.tenant_name || inspection.tenant_email">
                    <span v-if="inspection.tenant_name">{{ inspection.tenant_name }}</span>
                    <span v-if="inspection.tenant_name && inspection.tenant_email" style="color:#94a3b8"> · </span>
                    <span v-if="inspection.tenant_email" style="font-size:13px;color:#64748b">{{ inspection.tenant_email }}</span>
                  </template>
                  <template v-else>Not set</template>
                </span>
                <button v-if="canEdit" @click="showEditTenantEmail = true" class="btn-edit-inline">✎</button>
              </div>
              <div class="contact-row">
                <strong>Landlord:</strong>
                <span :style="!inspection.landlord_email ? 'color:#94a3b8' : ''">
                  {{ inspection.landlord_email || 'Not set' }}
                </span>
                <button v-if="canEdit" @click="showEditLandlordEmail = true" class="btn-edit-inline">✎</button>
              </div>
            </div>
          </div>

          <!-- ASSIGNMENTS -->
          <div class="info-card" v-if="!authStore.isClient">
            <div class="card-header">
              <h3>Assignments</h3>
            </div>
            <div class="card-content">
              <div class="assignment-row">
                <strong>Clerk:</strong>
                <span>{{ inspection.inspector?.name || 'Not assigned' }}</span>
                <button v-if="canEdit" @click="showEditClerk = true" class="btn-edit-inline">✎</button>
              </div>
              <div class="assignment-row">
                <strong>Typist:</strong>
                <span>{{ inspection.typist?.name || 'Not assigned' }}</span>
                <button v-if="canEdit" @click="showEditTypist = true" class="btn-edit-inline">✎</button>
              </div>
              <div class="assignment-row" style="align-items:center;gap:8px;">
                <strong>Mode:</strong>
                <span
                  class="typist-mode-pill"
                  :class="'tm-' + (inspection.typist_mode || 'none')"
                >
                  {{
                    { ai_instant: 'AI Instant', ai_room: 'AI by Room', human: 'Human Typist' }[inspection.typist_mode]
                    || '— Not set'
                  }}
                </span>
                <button v-if="canEdit" @click="showEditTypistMode = true" class="btn-edit-inline">✎</button>
              </div>
              <p style="margin-top:8px;font-size:12px;color:#94a3b8;">
                <template v-if="inspection.typist_mode === 'ai_instant' || inspection.typist_mode === 'ai_room' || inspection.typist_is_ai">
                  AI report — syncs directly to Complete (no Processing or Review)
                </template>
                <template v-else-if="inspection.typist_mode === 'human'">
                  Human typist — full pipeline: Active → Processing → Review → Complete
                </template>
                <template v-else>
                  No mode set — inspection goes Active → Review → Complete (no Processing)
                </template>
              </p>
            </div>
          </div>

          <!-- DEPOSIT — check_out only -->
          <div class="info-card" v-if="inspection.inspection_type === 'check_out'">
            <div class="card-header">
              <h3>Deposit</h3>
            </div>
            <div class="card-content">
              <div class="contact-row">
                <strong>Amount:</strong>
                <span :style="!inspection.deposit_amount ? 'color:#94a3b8' : ''">
                  {{ inspection.deposit_amount ? '£' + Number(inspection.deposit_amount).toFixed(2) : 'Not set' }}
                </span>
                <button v-if="canEdit" @click="showEditDeposit = true" class="btn-edit-inline">✎</button>
              </div>
              <div class="contact-row">
                <strong>Scheme:</strong>
                <span :style="!inspection.deposit_scheme ? 'color:#94a3b8' : ''">
                  {{ inspection.deposit_scheme || 'Not set' }}
                </span>
              </div>
              <div class="contact-row">
                <strong>Ref:</strong>
                <span :style="!inspection.deposit_ref ? 'color:#94a3b8' : ''">
                  {{ inspection.deposit_ref || 'Not set' }}
                </span>
              </div>
            </div>
          </div>


          <!-- SIGNATURES -->
          <div class="info-card" v-if="!authStore.isClient">
            <div class="card-header">
              <h3>Signatures</h3>
            </div>
            <div class="card-content">

              <!-- Clerk -->
              <div class="sig-row">
                <div class="sig-role-label">Inspector / Clerk</div>
                <div v-if="sigForRole('clerk')" class="sig-status signed">
                  ✓ Signed in person
                  <span class="sig-date">{{ new Date(sigForRole('clerk').signed_at).toLocaleDateString('en-GB', { day:'numeric', month:'short', year:'numeric' }) }}</span>
                  <span class="sig-name" v-if="sigForRole('clerk').signer_name"> · {{ sigForRole('clerk').signer_name }}</span>
                </div>
                <div v-else class="sig-status pending">Awaiting signature</div>
              </div>

              <!-- Tenant -->
              <div class="sig-row">
                <div class="sig-role-label">Tenant</div>
                <div v-if="sigForRole('tenant') && sigForRole('tenant').signed_at" class="sig-status signed">
                  ✓ Signed
                  <span class="sig-date">{{ new Date(sigForRole('tenant').signed_at).toLocaleDateString('en-GB', { day:'numeric', month:'short', year:'numeric' }) }}</span>
                  <span class="sig-name" v-if="sigForRole('tenant').signer_name"> · {{ sigForRole('tenant').signer_name }}</span>
                  <span class="sig-method">({{ sigForRole('tenant').method === 'in_person' ? 'in person' : 'remote' }})</span>
                </div>
                <div v-else-if="sigForRole('tenant')" class="sig-status link-sent">
                  Link sent — awaiting signature
                  <button v-if="canEdit" class="btn-resend" @click="sendSigningLinks(['tenant'])" :disabled="sendingLinks">Resend</button>
                </div>
                <div v-else class="sig-status pending">
                  Not sent
                  <button v-if="canEdit && inspection.tenant_email" class="btn-send-link" @click="sendSigningLinks(['tenant'])" :disabled="sendingLinks">
                    {{ sendingLinks ? 'Sending…' : 'Send Link' }}
                  </button>
                  <span v-else-if="canEdit && !inspection.tenant_email" class="sig-no-email">No email on record</span>
                </div>
              </div>

              <!-- Landlord / Agent -->
              <div class="sig-row">
                <div class="sig-role-label">Landlord / Agent</div>
                <div v-if="sigForRole('landlord_agent') && sigForRole('landlord_agent').signed_at" class="sig-status signed">
                  ✓ Signed
                  <span class="sig-date">{{ new Date(sigForRole('landlord_agent').signed_at).toLocaleDateString('en-GB', { day:'numeric', month:'short', year:'numeric' }) }}</span>
                  <span class="sig-name" v-if="sigForRole('landlord_agent').signer_name"> · {{ sigForRole('landlord_agent').signer_name }}</span>
                  <span class="sig-method">({{ sigForRole('landlord_agent').method === 'in_person' ? 'in person' : 'remote' }})</span>
                </div>
                <div v-else-if="sigForRole('landlord_agent')" class="sig-status link-sent">
                  Link sent — awaiting signature
                  <button v-if="canEdit" class="btn-resend" @click="sendSigningLinks(['landlord_agent'])" :disabled="sendingLinks">Resend</button>
                </div>
                <div v-else class="sig-status pending">
                  Not sent
                  <button v-if="canEdit && inspection.landlord_email" class="btn-send-link" @click="sendSigningLinks(['landlord_agent'])" :disabled="sendingLinks">
                    {{ sendingLinks ? 'Sending…' : 'Send Link' }}
                  </button>
                  <span v-else-if="canEdit && !inspection.landlord_email" class="sig-no-email">No email on record</span>
                </div>
              </div>

              <!-- Send all -->
              <div v-if="canEdit" class="sig-send-all">
                <button class="btn-sig-all" :disabled="sendingLinks" @click="sendSigningLinks(['tenant', 'landlord_agent'])">
                  {{ sendingLinks ? 'Sending…' : '✉ Send / Resend All Links' }}
                </button>
              </div>

            </div>
          </div>

        </div><!-- /right-col -->

      </div>

      <!-- ═══════════ MODALS ═══════════ -->

      <!-- Edit Reference Number -->
      <!-- Edit Conduct Date & Time -->
      <div v-if="showEditConductDate" class="modal-overlay" @click.self="showEditConductDate = false">
        <div class="modal modal-large">
          <div class="modal-header">
            <h2>Edit Conduct Date & Time</h2>
            <button @click="showEditConductDate = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <div class="form-group">
              <label>Date</label>
              <input
                v-model="editForms.conduct_date"
                type="date"
                class="input-field date-picker"
              />
              <p class="helper-text">Selected: {{ editForms.conduct_date ? convertDateToUKFormat(editForms.conduct_date) : 'None' }}</p>
            </div>
            <div class="form-group">
              <label>Time Preference</label>
              <select v-model="editForms.time_preference" class="input-field">
                <option v-for="opt in timePreferenceOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
              </select>
            </div>
            <div v-if="editForms.time_preference === 'specific'" class="form-group">
              <label>Specific Time</label>
              <div class="time-selection">
                <div class="form-row">
                  <div class="form-group">
                    <label>Hour</label>
                    <select v-model="editForms.time_hour" class="input-field">
                      <option v-for="h in hourOptions" :key="h" :value="h">{{ h }}</option>
                    </select>
                  </div>
                  <div class="form-group">
                    <label>Minute</label>
                    <select v-model="editForms.time_minute" class="input-field">
                      <option v-for="m in minuteOptions" :key="m" :value="m">{{ m }}</option>
                    </select>
                  </div>
                </div>
              </div>
              <p v-if="editSchedulePreview" class="helper-text">{{ editSchedulePreview }}</p>
            </div>
          </div>
          <div class="modal-footer">
            <button @click="showEditConductDate = false" class="btn-secondary">Cancel</button>
            <button @click="saveConductDateTime" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Template -->
      <div v-if="showEditTemplate" class="modal-overlay" @click.self="showEditTemplate = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Assign Template</h2>
            <button @click="showEditTemplate = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.template_id" class="input-field">
              <option :value="null">No template</option>
              <option v-for="template in templates" :key="template.id" :value="template.id">
                {{ template.name }}
              </option>
            </select>
          </div>
          <div class="modal-footer">
            <button @click="showEditTemplate = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('template_id', editForms.template_id)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Clerk -->
      <div v-if="showEditClerk" class="modal-overlay" @click.self="showEditClerk = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Assign Clerk</h2>
            <button @click="showEditClerk = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.inspector_id" class="input-field">
              <option :value="null">Not assigned</option>
              <option v-for="clerk in assignableClerks" :key="clerk.id" :value="clerk.id">
                {{ clerk.name }} ({{ clerk.email }})
              </option>
            </select>
            <p class="helper-text" style="margin-top: 12px;">
              ℹ️ Removing clerk assignment will automatically revert status to "Created"
            </p>
          </div>
          <div class="modal-footer">
            <button @click="showEditClerk = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('inspector_id', editForms.inspector_id)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Typist -->
      <div v-if="showEditTypist" class="modal-overlay" @click.self="showEditTypist = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Assign Typist</h2>
            <button @click="showEditTypist = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.typist_id" class="input-field">
              <option :value="null">Not assigned</option>
              <option v-for="typist in typists" :key="typist.id" :value="typist.id">
                {{ typist.name }} ({{ typist.email }})
              </option>
            </select>
            <p class="helper-text" style="margin-top: 12px;">
              ℹ️ Set the typist who will type this report. Use the Mode selector to control AI vs human workflow.
            </p>
          </div>
          <div class="modal-footer">
            <button @click="showEditTypist = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('typist_id', editForms.typist_id)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Typist Mode -->
      <div v-if="showEditTypistMode" class="modal-overlay" @click.self="showEditTypistMode = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Set Typist Mode</h2>
            <button @click="showEditTypistMode = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.typist_mode" class="input-field">
              <option :value="null">— Inherit from clerk profile</option>
              <option value="ai_instant">AI Instant — clerk's per-item mic fills fields on device</option>
              <option value="ai_room">AI by Room — whole-room recorder, AI transcribes on device</option>
              <option value="human">Human Typist — audio synced to server; typist types the report</option>
            </select>
            <div style="margin-top:14px;padding:10px;background:#f8fafc;border-radius:8px;font-size:12px;color:#475569;line-height:1.6;">
              <strong>AI Instant / AI by Room:</strong> report is completed on device.
              Syncing moves the inspection straight to <strong>Complete</strong> — PDF is generated and sent automatically.<br><br>
              <strong>Human Typist:</strong> audio clips are sent to the typist queue.
              Full pipeline: Active → Processing → Review → Complete.
            </div>
          </div>
          <div class="modal-footer">
            <button @click="showEditTypistMode = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('typist_mode', editForms.typist_mode)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Key Location -->
      <div v-if="showEditKeyLocation" class="modal-overlay" @click.self="showEditKeyLocation = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Key Location</h2>
            <button @click="showEditKeyLocation = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.key_location" class="input-field">
              <option value="">Not specified</option>
              <option v-for="opt in keyLocationOptions" :key="opt" :value="opt">{{ opt }}</option>
            </select>
          </div>
          <div class="modal-footer">
            <button @click="showEditKeyLocation = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('key_location', editForms.key_location)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Key Return -->
      <div v-if="showEditKeyReturn" class="modal-overlay" @click.self="showEditKeyReturn = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Key Return</h2>
            <button @click="showEditKeyReturn = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <select v-model="editForms.key_return" class="input-field">
              <option value="">Not specified</option>
              <option v-for="opt in keyReturnOptions" :key="opt" :value="opt">{{ opt }}</option>
            </select>
          </div>
          <div class="modal-footer">
            <button @click="showEditKeyReturn = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('key_return', editForms.key_return)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Internal Notes -->
      <div v-if="showEditNotes" class="modal-overlay" @click.self="showEditNotes = false">
        <div class="modal modal-large">
          <div class="modal-header">
            <h2>Internal Notes</h2>
            <button @click="showEditNotes = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <textarea v-model="editForms.internal_notes" class="input-field" rows="6" placeholder="Internal notes…"></textarea>
          </div>
          <div class="modal-footer">
            <button @click="showEditNotes = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('internal_notes', editForms.internal_notes)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Tenant Details -->
      <div v-if="showEditTenantEmail" class="modal-overlay" @click.self="showEditTenantEmail = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Tenant Details</h2>
            <button @click="showEditTenantEmail = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body" style="display:flex;flex-direction:column;gap:12px;">
            <div>
              <label style="font-size:13px;font-weight:600;color:#374151;display:block;margin-bottom:6px;">Full Name</label>
              <input v-model="editForms.tenant_name" type="text" class="input-field" placeholder="e.g. John Smith" />
            </div>
            <div>
              <label style="font-size:13px;font-weight:600;color:#374151;display:block;margin-bottom:6px;">Email Address</label>
              <input v-model="editForms.tenant_email" type="email" class="input-field" placeholder="tenant@example.com" />
            </div>
          </div>
          <div class="modal-footer">
            <button @click="showEditTenantEmail = false" class="btn-secondary">Cancel</button>
            <button @click="updateTenantDetails" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Landlord Email -->
      <div v-if="showEditLandlordEmail" class="modal-overlay" @click.self="showEditLandlordEmail = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Landlord Email</h2>
            <button @click="showEditLandlordEmail = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <input v-model="editForms.landlord_email" type="email" class="input-field" placeholder="landlord@example.com" />
          </div>
          <div class="modal-footer">
            <button @click="showEditLandlordEmail = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('landlord_email', editForms.landlord_email)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Deposit Details -->
      <div v-if="showEditDeposit" class="modal-overlay" @click.self="showEditDeposit = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Deposit Details</h2>
            <button @click="showEditDeposit = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body" style="display:flex;flex-direction:column;gap:12px;">
            <div>
              <label style="font-size:13px;font-weight:600;color:#374151;display:block;margin-bottom:6px;">Deposit Amount (£)</label>
              <input v-model="editForms.deposit_amount" type="number" step="0.01" min="0" class="input-field" placeholder="e.g. 1250.00" />
            </div>
            <div>
              <label style="font-size:13px;font-weight:600;color:#374151;display:block;margin-bottom:6px;">Protection Scheme</label>
              <select v-model="editForms.deposit_scheme" class="input-field">
                <option value="">— Not set —</option>
                <option value="TDS">TDS (Tenancy Deposit Scheme)</option>
                <option value="mydeposits">mydeposits</option>
                <option value="DPS">DPS (Deposit Protection Service)</option>
              </select>
            </div>
            <div>
              <label style="font-size:13px;font-weight:600;color:#374151;display:block;margin-bottom:6px;">Certificate / Registration Ref</label>
              <input v-model="editForms.deposit_ref" type="text" class="input-field" placeholder="e.g. TDS123456789" />
            </div>
          </div>
          <div class="modal-footer">
            <button @click="showEditDeposit = false" class="btn-secondary">Cancel</button>
            <button @click="updateDepositDetails" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Edit Client Email -->
      <div v-if="showEditClientEmail" class="modal-overlay" @click.self="showEditClientEmail = false">
        <div class="modal">
          <div class="modal-header">
            <h2>Client Email</h2>
            <button @click="showEditClientEmail = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <input v-model="editForms.client_email_override" type="email" class="input-field" placeholder="client@example.com" />
            <p class="helper-text" style="margin-top:8px;">Override the client's default email for this inspection.</p>
          </div>
          <div class="modal-footer">
            <button @click="showEditClientEmail = false" class="btn-secondary">Cancel</button>
            <button @click="updateField('client_email_override', editForms.client_email_override)" class="btn-primary">Save</button>
          </div>
        </div>
      </div>

      <!-- Property Photo Modal -->
      <div v-if="showPhotoModal" class="modal-overlay" @click.self="showPhotoModal = false">
        <div class="photo-modal">
          <div class="modal-header">
            <h2>Property Photo</h2>
            <button @click="showPhotoModal = false" class="btn-close">✕</button>
          </div>
          <div class="modal-body">
            <div v-if="localPhoto" class="photo-preview">
              <img :src="localPhoto" alt="Preview" class="photo-preview-img" />
              <button @click="localPhoto = null" class="photo-remove-btn">✕ Remove</button>
            </div>
            <label class="btn-primary" style="display:inline-block;cursor:pointer;padding:10px 20px;">
              {{ localPhoto ? '📷 Replace photo' : '📷 Upload photo' }}
              <input type="file" accept="image/*" style="display:none" @change="onPhotoFileChange" />
            </label>
            <p style="font-size:12px;color:#94a3b8;margin-top:6px;">JPG, PNG, WEBP — max 8MB</p>
          </div>
          <div class="modal-footer">
            <button @click="showPhotoModal = false" class="btn-secondary">Cancel</button>
            <button @click="savePhoto" :disabled="photoUploading || !localPhoto" class="btn-primary">
              {{ photoUploading ? 'Saving…' : 'Save Photo' }}
            </button>
          </div>
        </div>
      </div>

      <!-- Orphaned Photo Recovery Modal -->
      <div v-if="orphanedModal" class="orphan-overlay" @click.self="orphanedModal = false">
        <div class="orphan-modal">
          <div class="orphan-hd">
            <h3>Recover Orphaned Photos</h3>
            <button class="orphan-close" @click="orphanedModal = false">✕</button>
          </div>
          <div class="orphan-body" v-if="orphanedResult">
            <p class="orphan-summary">
              {{ orphanedResult.total_in_s3 }} photo(s) found in storage for this inspection —
              {{ orphanedResult.still_referenced }} still referenced in the report,
              <strong>{{ orphanedResult.orphaned.length }} orphaned</strong>.
            </p>
            <p v-if="orphanedResult.orphaned.length === 0" class="orphan-empty">
              No orphaned photos — every photo in storage is still referenced by the report.
              If a photo won't display, the underlying upload likely never reached S3 at all.
            </p>
            <template v-else>
            <p class="orphan-order-note">
              Sorted oldest → newest by upload time, to roughly match the order they were taken in.
            </p>
            <div class="orphan-grid">
              <div
                v-for="(o, idx) in orphanedResult.orphaned"
                :key="o.key"
                class="orphan-card"
                :class="{ 'orphan-card-selected': selectedOrphanKeys.has(o.key) }"
                @click="toggleOrphanKey(o.key)"
              >
                <input
                  type="checkbox"
                  class="orphan-checkbox"
                  :checked="selectedOrphanKeys.has(o.key)"
                  @click.stop
                  @change="toggleOrphanKey(o.key)"
                />
                <a :href="o.public_url" target="_blank" rel="noopener" class="orphan-view-link" @click.stop title="View full size">↗</a>
                <span class="orphan-order">#{{ idx + 1 }}</span>
                <img :src="o.public_url" class="orphan-thumb" loading="lazy" />
                <div class="orphan-meta">
                  <span>{{ (o.size / 1024).toFixed(0) }} KB</span>
                  <span>{{ new Date(o.last_modified).toLocaleString('en-GB') }}</span>
                </div>
              </div>
            </div>

            <!-- Reassign selected photos directly to a room/item — no download/re-upload needed -->
            <div class="orphan-reassign-bar">
              <div class="orphan-reassign-row">
                <button class="orphan-select-btn" @click="selectAllOrphans">Select All</button>
                <button class="orphan-select-btn" @click="clearOrphanSelection" :disabled="!selectedOrphanKeys.size">Clear</button>
                <span class="orphan-selected-count">{{ selectedOrphanKeys.size }} selected</span>
              </div>
              <div class="orphan-reassign-row">
                <select v-model="reassignRoomKey" @change="onOrphanRoomChange" class="orphan-select">
                  <option value="">Choose room…</option>
                  <option v-for="r in orphanRooms" :key="r.key" :value="r.key">{{ r.name }}</option>
                </select>
                <select v-model="reassignItemId" class="orphan-select" :disabled="!reassignRoomKey">
                  <option value="">Choose item…</option>
                  <option v-for="i in orphanItemOptions" :key="i.id" :value="i.id">{{ i.name }}</option>
                </select>
                <button
                  class="orphan-attach-btn"
                  :disabled="!selectedOrphanKeys.size || !reassignRoomKey || !reassignItemId || reassigning"
                  @click="attachSelectedOrphans"
                >
                  {{ reassigning ? 'Attaching…' : `Attach Selected (${selectedOrphanKeys.size})` }}
                </button>
              </div>
            </div>
            </template>
          </div>
        </div>
      </div>

      <!-- Template Preview Modal -->
      <TemplatePreviewModal
        v-if="showPreview && previewTemplate"
        :template="previewTemplate"
        :branding="previewBranding"
        @close="showPreview = false"
      />

      <PdfCheckInUploadModal
        v-if="showPdfCheckInUpload"
        :inspection="inspection"
        :templates="templates"
        @close="showPdfCheckInUpload = false"
        @saved="showPdfCheckInUpload = false; fetchInspection({ silent: true })"
      />

      <!-- Share PDF Modal -->
      <div v-if="showSharePdf" class="modal-overlay" @click.self="showSharePdf = false; sharePdfNotes = ''">
        <div class="share-pdf-modal">
          <div class="share-pdf-header">
            <h3>📤 Share Report PDF</h3>
            <button class="share-pdf-close" @click="showSharePdf = false; sharePdfNotes = ''">✕</button>
          </div>
          <div class="share-pdf-body">
            <p class="share-pdf-desc">
              The completed inspection report PDF will be emailed to the addresses below.
              Separate multiple addresses with commas.
            </p>
            <label class="share-pdf-label">Email addresses</label>
            <textarea
              v-model="sharePdfEmails"
              class="share-pdf-input"
              placeholder="e.g. landlord@example.com, tenant@example.com"
              rows="3"
            />
            <label class="share-pdf-label" style="margin-top:14px;">Notes <span class="share-pdf-optional">(optional)</span></label>
            <textarea
              v-model="sharePdfNotes"
              class="share-pdf-input"
              placeholder="Any notes to include in the email to the recipient…"
              rows="3"
            />
          </div>
          <div class="share-pdf-footer">
            <button class="btn-cancel" @click="showSharePdf = false; sharePdfNotes = ''">Cancel</button>
            <button
              class="btn-send-pdf"
              :disabled="sharePdfSending || !sharePdfEmails.trim()"
              @click="sendSharedPdf"
            >
              {{ sharePdfSending ? 'Sending…' : 'Send Report' }}
            </button>
          </div>
        </div>
      </div>

      <!-- Save as Template Modal -->
      <div v-if="showSaveAsTemplate" class="modal-overlay" @click.self="showSaveAsTemplate = false">
        <div class="sat-modal">
          <div class="sat-header">
            <h3>🗂 Save Report as Template</h3>
            <button class="share-pdf-close" @click="showSaveAsTemplate = false">✕</button>
          </div>
          <div class="sat-body">
            <p class="sat-desc">
              All rooms and items from this completed report will be saved as a new template,
              with current conditions pre-filled as descriptions. Clerks can then update
              only what has changed on the next inspection.
            </p>
            <div class="sat-field">
              <label>Template Name</label>
              <input
                v-model="saveTemplateForm.name"
                type="text"
                placeholder="e.g. 12 Acacia Avenue — Check In"
                class="sat-input"
                @keydown.enter.prevent="submitSaveAsTemplate"
              />
            </div>
            <div class="sat-field">
              <label>Inspection Type</label>
              <select v-model="saveTemplateForm.inspection_type" class="sat-input">
                <option value="check_in">Check In</option>
                <option value="check_out">Check Out</option>
                <option value="midterm">Midterm Inspection</option>
                <option value="inventory">Inventory</option>
                <option value="damage_report">Damage Report</option>
              </select>
            </div>
          </div>
          <div class="sat-footer">
            <button class="btn-cancel" @click="showSaveAsTemplate = false">Cancel</button>
            <button
              class="btn-save-tpl"
              :disabled="saveTemplateSaving || !saveTemplateForm.name.trim()"
              @click="submitSaveAsTemplate"
            >
              {{ saveTemplateSaving ? 'Saving…' : 'Save Template' }}
            </button>
          </div>
        </div>
      </div>


    </div>
  </div>
</template>

<style scoped>
.inspection-detail {
  max-width: 1600px;
  margin: 0 auto;
}

.loading {
  text-align: center;
  padding: 60px;
  color: #64748b;
  font-size: 18px;
}

.detail-header {
  display: flex;
  align-items: center;
  gap: 20px;
  margin-bottom: 32px;
}

.btn-back {
  padding: 10px 16px;
  background: white;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s;
}
.btn-back:hover { background: #f8fafc; }

.detail-header h1 {
  font-size: 32px;
  font-weight: 700;
  color: #1e293b;
}

/* ─── Workflow / Status Bar ──────────────────────────── */
.workflow-bar {
  background: white;
  border-radius: 12px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  margin-bottom: 28px;
  overflow: hidden;
}

.status-track {
  display: flex;
  align-items: center;
  padding: 20px 28px 16px;
  gap: 0;
  overflow-x: auto;
}

.status-step {
  display: flex;
  flex-direction: column;
  align-items: center;
  position: relative;
  flex: 1;
  min-width: 80px;
}

.step-bubble {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  transition: all 0.2s;
  position: relative;
  z-index: 1;
}

.status-step--completed .step-bubble { background: #10b981; color: white; }
.status-step--active .step-bubble {
  background: #6366f1;
  color: white;
  box-shadow: 0 0 0 5px rgba(99, 102, 241, 0.15);
}
.status-step--pending .step-bubble {
  background: #f1f5f9;
  color: #94a3b8;
  border: 2px solid #e5e7eb;
}

.step-num { font-size: 11px; font-weight: 700; }

.step-label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  margin-top: 6px;
  text-align: center;
  white-space: nowrap;
}
.status-step--active .step-label    { color: #6366f1; }
.status-step--completed .step-label { color: #10b981; }

.step-connector {
  position: absolute;
  top: 16px;
  left: calc(50% + 16px);
  right: calc(-50% + 16px);
  height: 2px;
  background: #e5e7eb;
  z-index: 0;
}
.step-connector--done { background: #10b981; }

/* Action row */
.workflow-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 28px;
  border-top: 1px solid #f1f5f9;
  background: #fafafa;
  flex-wrap: wrap;
}

.current-status-badge {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 14px;
  border-radius: 20px;
  font-size: 13px;
  font-weight: 700;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.btn-status-back {
  padding: 8px 16px;
  background: white;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #64748b;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-status-back:hover {
  background: #f8fafc;
  border-color: #cbd5e1;
  color: #1e293b;
}

.btn-status-advance {
  padding: 9px 20px;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
  margin-left: auto;
}
.btn-status-advance:hover { filter: brightness(1.1); }

.btn-preview-report {
  padding: 9px 18px;
  background: #0f172a;
  border: 1.5px solid #334155;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: #94a3b8;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-preview-report:hover {
  background: #1e293b;
  color: #e2e8f0;
  border-color: #475569;
}

.btn-edit-report {
  padding: 9px 18px;
  background: white;
  border: 1.5px solid #6366f1;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: #6366f1;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-edit-report:hover {
  background: #eff6ff;
  border-color: #4f46e5;
  color: #4f46e5;
}

.complete-badge {
  font-size: 14px;
  font-weight: 700;
  color: #16a34a;
}

.btn-export-pdf {
  padding: 9px 18px;
  background: #065f46;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
  margin-left: auto;
}
.btn-export-pdf:hover { filter: brightness(1.15); }

.btn-recover-photos {
  padding: 9px 18px;
  background: #92400e;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-recover-photos:hover { filter: brightness(1.15); }
.btn-recover-photos:disabled { opacity: 0.6; cursor: not-allowed; }

/* Orphaned Photo Recovery modal */
.orphan-overlay {
  position: fixed; inset: 0; background: rgba(15,23,42,0.6);
  display: flex; align-items: center; justify-content: center;
  z-index: 2000; padding: 20px;
}
.orphan-modal {
  background: white; border-radius: 12px; width: 100%; max-width: 720px;
  max-height: 85vh; overflow-y: auto; box-shadow: 0 20px 50px rgba(0,0,0,0.3);
}
.orphan-hd {
  display: flex; align-items: center; justify-content: space-between;
  padding: 16px 20px; border-bottom: 1px solid #e2e8f0; position: sticky; top: 0;
  background: white; border-radius: 12px 12px 0 0;
}
.orphan-hd h3 { margin: 0; font-size: 16px; color: #1e293b; }
.orphan-close {
  background: #f1f5f9; border: none; border-radius: 50%; width: 28px; height: 28px;
  cursor: pointer; font-size: 13px; color: #64748b;
}
.orphan-body { padding: 16px 20px; }
.orphan-summary { font-size: 13px; color: #475569; margin: 0 0 12px; line-height: 1.5; }
.orphan-empty { font-size: 13px; color: #64748b; font-style: italic; }
.orphan-order-note { font-size: 12px; color: #64748b; font-style: italic; margin: 0 0 10px; }
.orphan-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px;
}
.orphan-card {
  display: block; position: relative; border: 2px solid #e2e8f0; border-radius: 8px;
  overflow: hidden; cursor: pointer; transition: box-shadow 0.15s, border-color 0.15s;
}
.orphan-card:hover { box-shadow: 0 4px 12px rgba(0,0,0,0.12); }
.orphan-card-selected { border-color: #6366f1; box-shadow: 0 0 0 2px rgba(99,102,241,0.25); }
.orphan-checkbox {
  position: absolute; top: 6px; right: 6px; z-index: 1; width: 18px; height: 18px; cursor: pointer;
}
.orphan-view-link {
  position: absolute; bottom: 30px; right: 6px; z-index: 1;
  background: rgba(15,23,42,0.75); color: white !important; text-decoration: none;
  width: 22px; height: 22px; border-radius: 6px; display: flex; align-items: center; justify-content: center;
  font-size: 13px;
}
.orphan-order {
  position: absolute; top: 6px; left: 6px; z-index: 1;
  background: rgba(15,23,42,0.75); color: white; font-size: 11px; font-weight: 700;
  padding: 2px 7px; border-radius: 999px;
}
.orphan-thumb { width: 100%; height: 100px; object-fit: cover; display: block; background: #f1f5f9; }
.orphan-meta {
  display: flex; flex-direction: column; gap: 2px; padding: 6px 8px;
  font-size: 10.5px; color: #64748b;
}

.orphan-reassign-bar {
  margin-top: 16px; padding: 14px; background: #f8fafc; border: 1px solid #e2e8f0;
  border-radius: 8px; display: flex; flex-direction: column; gap: 10px;
}
.orphan-reassign-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.orphan-selected-count { font-size: 12px; color: #64748b; margin-left: 4px; }
.orphan-select-btn {
  padding: 5px 10px; background: white; border: 1px solid #cbd5e1; border-radius: 6px;
  font-size: 12px; font-weight: 600; color: #475569; cursor: pointer;
}
.orphan-select-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.orphan-select {
  padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px;
  color: #1e293b; background: white; flex: 1; min-width: 140px;
}
.orphan-attach-btn {
  padding: 8px 16px; background: #4f46e5; border: none; border-radius: 6px;
  color: white; font-size: 13px; font-weight: 700; cursor: pointer; white-space: nowrap;
}
.orphan-attach-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.orphan-attach-btn:not(:disabled):hover { filter: brightness(1.1); }

.btn-share-pdf {
  padding: 9px 18px;
  background: #0e7490;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-share-pdf:hover { filter: brightness(1.15); }

/* Share PDF modal */
.share-pdf-modal {
  background: white;
  border-radius: 14px;
  width: 480px;
  max-width: 96vw;
  box-shadow: 0 20px 60px rgba(0,0,0,0.18);
  overflow: hidden;
}
.share-pdf-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px 16px;
  border-bottom: 1px solid #e2e8f0;
}
.share-pdf-header h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: #1e293b;
}
.share-pdf-close {
  background: none;
  border: none;
  font-size: 16px;
  cursor: pointer;
  color: #94a3b8;
  line-height: 1;
}
.share-pdf-close:hover { color: #1e293b; }
.share-pdf-body {
  padding: 20px 22px;
}
.share-pdf-desc {
  margin: 0 0 14px;
  font-size: 13px;
  color: #475569;
  line-height: 1.55;
}
.share-pdf-label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 6px;
}
.share-pdf-input {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
  color: #1e293b;
  resize: vertical;
  font-family: inherit;
  outline: none;
  transition: border-color 0.15s;
}
.share-pdf-input:focus { border-color: #0e7490; }
.share-pdf-optional { font-weight: 400; color: #94a3b8; text-transform: none; letter-spacing: 0; font-size: 11px; }
.share-pdf-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 22px 18px;
  border-top: 1px solid #f1f5f9;
}
.btn-send-pdf {
  padding: 9px 20px;
  background: #0e7490;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-send-pdf:hover:not(:disabled) { filter: brightness(1.12); }
.btn-send-pdf:disabled { opacity: 0.55; cursor: not-allowed; }

/* Save as Template button */
.btn-save-template {
  padding: 9px 18px;
  background: #7c3aed;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-save-template:hover { filter: brightness(1.15); }

/* Save as Template modal */
.sat-modal {
  background: white;
  border-radius: 14px;
  width: 480px;
  max-width: 96vw;
  box-shadow: 0 20px 60px rgba(0,0,0,0.18);
  overflow: hidden;
}
.sat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px 16px;
  border-bottom: 1px solid #e2e8f0;
}
.sat-header h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: #1e293b;
}
.sat-body { padding: 20px 22px; }
.sat-desc {
  margin: 0 0 18px;
  font-size: 13px;
  color: #475569;
  line-height: 1.55;
}
.sat-field { margin-bottom: 14px; }
.sat-field label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 6px;
}
.sat-input {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font-size: 13px;
  color: #1e293b;
  font-family: inherit;
  outline: none;
  transition: border-color 0.15s;
}
.sat-input:focus { border-color: #7c3aed; }
.sat-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 22px 18px;
  border-top: 1px solid #f1f5f9;
}
.btn-save-tpl {
  padding: 9px 20px;
  background: #7c3aed;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-save-tpl:hover:not(:disabled) { filter: brightness(1.12); }
.btn-save-tpl:disabled { opacity: 0.55; cursor: not-allowed; }

.btn-preview-pdf {
  padding: 9px 18px;
  background: #1e40af;
  border: none;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 700;
  color: white;
  cursor: pointer;
  transition: filter 0.15s;
}
.btn-preview-pdf:hover  { filter: brightness(1.15); }
.btn-preview-pdf:disabled { opacity: 0.6; cursor: not-allowed; }

/* Typist mode pill */
.typist-mode-pill { display: inline-block; padding: 2px 9px; border-radius: 10px; font-size: 11px; font-weight: 700; }
.tm-ai_instant  { background: #eef2ff; color: #4338ca; }
.tm-ai_room     { background: #f0fdf4; color: #166534; }
.tm-human       { background: #fef3c7; color: #92400e; }
.tm-none        { background: #f1f5f9; color: #94a3b8; }

/* Content Grid */
.content-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  align-items: start;
}
.left-col, .right-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* Info Cards */
.info-card {
  background: white;
  border-radius: 12px;
  border: 1px solid #e8ecf1;
  box-shadow: 0 1px 3px rgba(0,0,0,0.05);
  overflow: hidden;
  transition: box-shadow 0.2s;
}
.info-card:hover {
  box-shadow: 0 4px 14px rgba(0,0,0,0.08);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 20px;
  border-bottom: 1px solid #f1f5f9;
}

.card-header h3 {
  font-size: 11px;
  font-weight: 700;
  color: #94a3b8;
  letter-spacing: 0.07em;
  text-transform: uppercase;
}

.btn-edit {
  padding: 4px 10px;
  background: transparent;
  color: #6366f1;
  border: 1px solid #e0e7ff;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-edit:hover {
  background: #eef2ff;
  border-color: #a5b4fc;
}
.btn-edit-pdf {
  color: #0369a1;
  border-color: #bae6fd;
}
.btn-edit-pdf:hover {
  background: #e0f2fe;
  border-color: #7dd3fc;
}

.source-report-row {
  margin-top: 12px;
  border-top: 1px solid #f1f5f9;
  padding-top: 10px;
}
.btn-source-report {
  font-size: 12px;
  font-weight: 600;
  color: #6366f1;
  background: none;
  border: 1px dashed #c7d2fe;
  border-radius: 6px;
  padding: 5px 12px;
  cursor: pointer;
  transition: all 0.15s;
  width: 100%;
}
.btn-source-report:hover {
  background: #eef2ff;
  border-color: #a5b4fc;
}
.source-picker {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.source-picker-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.source-picker-label {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}
.source-picker-close {
  width: 22px; height: 22px;
  border: none; background: #f1f5f9;
  border-radius: 4px; cursor: pointer;
  font-size: 11px; color: #64748b;
  display: flex; align-items: center; justify-content: center;
}
.source-picker-close:hover { background: #e2e8f0; }
.source-picker-loading {
  font-size: 12px;
  color: #94a3b8;
  padding: 4px 0;
}
.source-picker-select {
  width: 100%;
  padding: 6px 8px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 12px;
  color: #1e293b;
  background: #fff;
}
.source-picker-select:focus {
  outline: none;
  border-color: #6366f1;
}
.btn-source-apply {
  padding: 6px 14px;
  background: #6366f1;
  color: #fff;
  border: none;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
  align-self: flex-end;
}
.btn-source-apply:hover:not(:disabled) { background: #4f46e5; }
.btn-source-apply:disabled { opacity: 0.5; cursor: not-allowed; }
.source-picker-empty {
  font-size: 12px;
  color: #94a3b8;
  margin: 0;
}

.confirmation-toggle-row {
  display: flex;
  align-items: center;
}
.confirmation-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px 6px 10px;
  border-radius: 20px;
  border: none;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s, color 0.2s;
}
.confirmation-toggle.unconfirmed {
  background: #fef3c7;
  color: #92400e;
}
.confirmation-toggle.unconfirmed:hover:not(:disabled) {
  background: #fde68a;
}
.confirmation-toggle.confirmed {
  background: #dcfce7;
  color: #166534;
}
.confirmation-toggle.confirmed:hover:not(:disabled) {
  background: #bbf7d0;
}
.confirmation-toggle:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.toggle-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
  background: currentColor;
  opacity: 0.7;
}

.btn-edit-inline {
  flex-shrink: 0;
  padding: 2px 6px;
  background: transparent;
  color: #cbd5e1;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  font-size: 11px;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-edit-inline:hover { color: #6366f1; border-color: #a5b4fc; background: #eef2ff; }

.card-content { padding: 16px 20px; }

.split-card { display: flex; }
.split-pane { flex: 1; min-width: 0; }
.split-pane-divider { border-left: 1px solid #f1f5f9; }

/* Photo Card */
.photo-card .card-content { padding: 0; }
.photo-card-body { position: relative; }

.property-photo-img {
  width: 100%;
  height: auto;
  max-height: 280px;
  object-fit: cover;
  display: block;
}

.photo-placeholder {
  height: 180px;
  background: linear-gradient(135deg, #1e3a5f 0%, #0f172a 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: rgba(255,255,255,0.7);
  gap: 6px;
}

.photo-icon { font-size: 32px; opacity: 0.5; }
.photo-placeholder p { font-size: 13px; font-weight: 500; }

.photo-modal {
  background: white;
  border-radius: 12px;
  width: 500px;
  max-width: 95vw;
  box-shadow: 0 20px 60px rgba(0,0,0,0.25);
  overflow: hidden;
}
.photo-preview { display: flex; flex-direction: column; gap: 10px; margin-bottom: 12px; }
.photo-preview-img { width: 100%; max-height: 260px; object-fit: cover; border-radius: 8px; border: 1px solid #e2e8f0; }
.photo-remove-btn { background: #fee2e2; color: #dc2626; border: none; border-radius: 6px; padding: 6px 12px; font-size: 13px; font-weight: 600; cursor: pointer; }
.photo-remove-btn:hover { background: #fecaca; }

/* Date & time */
.date-display { font-size: 18px; font-weight: 600; color: #1e293b; margin-bottom: 4px; }
.time-display { font-size: 13px; color: #64748b; }

/* Badge */
.badge {
  display: inline-block;
  margin-top: 8px;
  padding: 4px 12px;
  background: #e0e7ff;
  color: #4338ca;
  border-radius: 12px;
  font-size: 12px;
  font-weight: 600;
}

/* Assignment */
.assignment-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid #f8fafc;
  font-size: 13.5px;
}
.assignment-row:last-of-type { border-bottom: none; }
.assignment-row strong { color: #94a3b8; min-width: 52px; font-weight: 500; }
.assignment-row span { flex: 1; color: #1e293b; }

/* Key */
.key-section { margin-bottom: 14px; }
.key-section:last-child { margin-bottom: 0; }
.key-header { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; }
.key-header strong { font-size: 11px; font-weight: 700; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.06em; }
.key-section p { font-size: 14px; color: #334155; margin-top: 4px; }

/* Client */
.info-card .card-content h4 { font-size: 17px; font-weight: 600; color: #1e293b; margin-bottom: 2px; }
.company { font-size: 13px; color: #64748b; margin-top: 2px; }

/* Contact Row */
.contact-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid #f8fafc;
  font-size: 13.5px;
}
.contact-row:last-child { border-bottom: none; }
.contact-row strong { color: #94a3b8; min-width: 68px; font-weight: 500; flex-shrink: 0; }
.contact-row span { flex: 1; color: #1e293b; word-break: break-word; }
.contact-row a { color: #6366f1; text-decoration: none; flex: 1; }
.contact-row a:hover { text-decoration: underline; }

/* Address */
.address-container { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 10px; }
.map-button {
  flex-shrink: 0;
  width: 34px; height: 34px;
  display: flex; align-items: center; justify-content: center;
  background: #eff6ff; border-radius: 8px; color: #2563eb;
  transition: all 0.2s; text-decoration: none;
}
.map-button:hover { background: #dbeafe; transform: scale(1.05); }
.address-container .address-text { flex: 1; margin: 0; }
.address-text { font-size: 14px; line-height: 1.6; color: #1e293b; font-weight: 500; }

/* Detail Row */
.detail-row {
  display: flex;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid #f8fafc;
  font-size: 13.5px;
}
.detail-row:last-child { border-bottom: none; }
.detail-row strong { color: #94a3b8; min-width: 90px; font-weight: 500; }
.detail-row span { color: #1e293b; text-transform: capitalize; }

/* Notes */
.notes-text { font-size: 13.5px; line-height: 1.7; color: #475569; white-space: pre-wrap; }

/* Activity Log */
.activity-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.activity-item { display: flex; flex-direction: column; gap: 3px; }
.activity-row { display: flex; align-items: baseline; gap: 8px; font-size: 13px; }
.activity-icon {
  flex-shrink: 0; width: 20px; height: 20px; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: 11px; background: #eef2ff; color: #4f46e5;
}
.activity-icon--completed    { background: #f0fdf4; color: #16a34a; }
.activity-icon--started      { background: #eff6ff; color: #2563eb; }
.activity-icon--synced       { background: #fdf4ff; color: #a21caf; }
.activity-icon--email_sent   { background: #f0fdf4; color: #16a34a; }
.activity-icon--email_failed { background: #fef2f2; color: #dc2626; }
.activity-label { font-weight: 600; color: #1e293b; }
.activity-user  { color: #64748b; }
.activity-time  { margin-left: auto; color: #94a3b8; font-size: 12px; white-space: nowrap; }
.activity-detail { margin-left: 28px; font-size: 12.5px; color: #64748b; }
.activity-detail--failed { color: #dc2626; }

/* Modals */
.modal-overlay {
  position: fixed;
  top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

.modal {
  background: white;
  border-radius: 12px;
  width: 100%;
  max-width: 500px;
}
.modal-large { max-width: 600px; }

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 24px;
  border-bottom: 1px solid #e5e7eb;
}
.modal-header h2 { font-size: 20px; font-weight: 600; }

.btn-close {
  background: none;
  border: none;
  font-size: 24px;
  cursor: pointer;
  width: 32px; height: 32px;
  display: flex; align-items: center; justify-content: center;
  border-radius: 4px;
}
.btn-close:hover { background: #f1f5f9; }

.modal-body { padding: 24px; }

.form-group { margin-bottom: 20px; }
.form-group label {
  display: block;
  margin-bottom: 8px;
  font-weight: 600;
  color: #475569;
  font-size: 14px;
}
.input-field {
  width: 100%;
  padding: 10px 14px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 14px;
  font-family: inherit;
}
.input-field:focus { outline: none; border-color: #6366f1; }
select.input-field { background: white; }
textarea.input-field { resize: vertical; }
.date-picker { cursor: pointer; }
.date-picker::-webkit-calendar-picker-indicator { cursor: pointer; font-size: 18px; }

.form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }

.time-selection {
  background: #f8fafc;
  padding: 16px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
}

.helper-text { font-size: 12px; color: #64748b; line-height: 1.5; margin-top: 6px; }
.field-hint   { font-size: 12px; color: #94a3b8; line-height: 1.5; margin-top: 6px; }

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 20px 24px;
  border-top: 1px solid #e5e7eb;
  background: #f8fafc;
}

.btn-secondary {
  padding: 10px 20px;
  background: white;
  color: #64748b;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  cursor: pointer;
  font-weight: 600;
}
.btn-primary {
  padding: 10px 20px;
  background: #6366f1;
  color: white;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  font-weight: 600;
}
.btn-primary:hover { background: #4f46e5; }

.detail-header {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 16px;
  background: white;
  border: 1px solid #e9ecef;
  border-radius: 12px;
  padding: 14px 18px;
}
.btn-back {
  padding: 6px 12px; background: #f8fafc; color: #475569;
  border: 1px solid #e2e8f0; border-radius: 6px; font-size: 12px;
  font-weight: 600; cursor: pointer; white-space: nowrap;
  transition: all 0.15s; align-self: flex-start; margin-top: 3px;
}
.btn-back:hover { background: #f1f5f9; }
.header-center { flex: 1; min-width: 0; }
.inspection-id-badge {
  display: inline-block; font-size: 10px; font-weight: 700; color: #94a3b8;
  background: #f1f5f9; padding: 2px 7px; border-radius: 4px;
  margin-bottom: 4px; letter-spacing: 0.5px;
}
.header-title-row { display: flex; align-items: center; gap: 9px; margin-bottom: 3px; flex-wrap: wrap; }
.detail-header h1 { font-size: 17px; font-weight: 800; color: #0f172a; letter-spacing: -0.2px; }
.header-date-chip {
  font-size: 11px; font-weight: 600; background: #eef2ff; color: #4338ca;
  padding: 3px 10px; border-radius: 20px;
}
.header-address { font-size: 12px; color: #64748b; font-weight: 500; }
.header-branding { display: flex; flex-direction: row; align-items: center; gap: 16px; flex-shrink: 0; }

/* Reference number box — inline editable, sits to the left of the client logo */
.ref-number-box {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 6px;
  background: #f8fafc;
  border: 1.5px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 10px;
  min-width: 110px;
  transition: border-color 0.15s, background 0.15s;
}
.ref-number-box:focus-within {
  border-color: #6366f1;
  background: #eef2ff;
}
.ref-pencil {
  font-size: 13px;
  color: #94a3b8;
  flex-shrink: 0;
  user-select: none;
}
.ref-number-input {
  border: none;
  background: transparent;
  outline: none;
  font-size: 13px;
  font-weight: 500;
  color: #1e293b;
  width: 100px;
  min-width: 0;
}
.ref-number-input::placeholder {
  color: #94a3b8;
  font-weight: 400;
}
.ref-number-display {
  font-size: 13px;
  font-weight: 500;
  color: #1e293b;
}

/* Logo + name: keep stacked as before */
.header-branding > .client-logo-wrap,
.header-branding > .client-logo-initials {
  flex-shrink: 0;
}
.header-branding-logo {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.client-logo-wrap { width: 48px; height: 48px; border-radius: 8px; overflow: hidden; border: 1px solid #e2e8f0; background: white; }
.client-logo-img { width: 100%; height: 100%; object-fit: contain; display: block; }
.client-logo-initials {
  width: 48px; height: 48px; border-radius: 8px;
  display: flex; align-items: center; justify-content: center;
  font-size: 17px; font-weight: 800; color: white; letter-spacing: -1px;
}
.client-name-header {
  font-size: 10px; font-weight: 600; color: #94a3b8;
  text-align: center; max-width: 64px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}

/* Responsive */
@media (max-width: 1024px) {
  .content-grid {
    grid-template-columns: 1fr;
  }
  .workflow-bar { overflow-x: auto; }
}

/* ══════════════════════════════════════
   MOBILE  ≤ 768px
══════════════════════════════════════ */
@media (max-width: 768px) {

  /* Page title + back button: compact */
  .detail-header {
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
    margin-bottom: 12px;
  }

  /* Content grid: already 1-col from 1024px */
  .content-grid {
    grid-template-columns: 1fr;
    gap: 10px;
  }

  /* Workflow status track: horizontal scroll */
  .workflow-bar {
    border-radius: 10px;
    margin-bottom: 12px;
  }
  .status-track {
    padding: 14px 16px 10px;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
  }
  .status-track::-webkit-scrollbar { display: none; }
  .status-step {
    min-width: 60px;
  }
  .step-label {
    font-size: 9px !important;
    white-space: nowrap;
  }

  /* Workflow action buttons: sticky bottom bar on mobile */
  .workflow-actions {
    position: fixed;
    bottom: 60px;
    left: 0; right: 0;
    background: white;
    border-top: 1px solid #e2e8f0;
    padding: 10px 14px;
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    z-index: 150;
    box-shadow: 0 -2px 12px rgba(0,0,0,0.06);
  }

  .workflow-actions .btn-action,
  .workflow-actions .btn-primary,
  .workflow-actions .btn-secondary {
    flex: 1 1 calc(50% - 4px);
    font-size: 12px;
    padding: 10px 8px;
    text-align: center;
    justify-content: center;
  }

  /* Extra bottom pad so content clears the sticky actions bar + bottom nav */
  .inspection-detail {
    padding-bottom: 140px;
  }

  /* Info panels: compact */
  .info-card {
    border-radius: 10px;
    margin-bottom: 10px;
  }

  .info-card-header {
    padding: 10px 14px;
  }

  .info-card-body {
    padding: 10px 14px;
  }

  .info-grid {
    grid-template-columns: 1fr 1fr !important;
    gap: 10px;
  }

  /* Form rows: single column */
  .form-row {
    grid-template-columns: 1fr !important;
  }

  /* Modals → bottom sheets */
  .modal-overlay {
    align-items: flex-end;
    padding: 0;
  }
  .modal {
    border-radius: 20px 20px 0 0;
    max-width: 100%;
    max-height: 92vh;
  }

  /* Report edit button: full width */
  .btn-edit-report {
    width: 100%;
    text-align: center;
    justify-content: center;
    padding: 12px !important;
    font-size: 14px !important;
  }
}

/* ── Signatures card ─────────────────────────────────────────────────────── */
.sig-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid #f1f5f9;
  flex-wrap: wrap;
}
.sig-row:last-of-type { border-bottom: none; }
.sig-role-label { font-size: 13px; font-weight: 600; color: #94a3b8; min-width: 130px; flex-shrink: 0; }
.sig-status { display: flex; align-items: center; gap: 6px; font-size: 13px; flex-wrap: wrap; }
.sig-status.signed    { color: #16a34a; font-weight: 600; }
.sig-status.pending   { color: #94a3b8; }
.sig-status.link-sent { color: #d97706; }
.sig-date   { font-size: 12px; color: #64748b; font-weight: 400; }
.sig-name   { font-size: 12px; color: #64748b; }
.sig-method { font-size: 11px; color: #94a3b8; }
.sig-no-email { font-size: 12px; color: #94a3b8; font-style: italic; }
.btn-send-link, .btn-resend {
  padding: 3px 10px; font-size: 12px; font-weight: 700;
  border-radius: 5px; cursor: pointer;
  border: 1.5px solid #1e3a8a; background: #eff6ff; color: #1e3a8a;
  transition: background 0.15s; white-space: nowrap;
}
.btn-send-link:hover, .btn-resend:hover { background: #dbeafe; }
.btn-send-link:disabled, .btn-resend:disabled { opacity: 0.5; cursor: not-allowed; }
.sig-send-all { padding-top: 12px; }
.btn-sig-all {
  width: 100%; padding: 9px 0; font-size: 13px; font-weight: 600;
  border: 1.5px solid #1e3a8a; border-radius: 7px;
  background: #1e3a8a; color: #fff; cursor: pointer; transition: background 0.15s;
}
.btn-sig-all:hover { background: #1e40af; }
</style>
