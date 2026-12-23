<script setup>
import DatePicker from '../components/ui/DatePicker.vue'
// Inspection overview. The page holds the data and every save; the cards in
// components/inspection/ only display it and call back to save.
// Saves go through saveInspection(), which updates the page from the server's
// reply — no reload, no "Loading…" flash.
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useToast } from '../composables/useToast'
import { useConfirm } from '../composables/useConfirm'
import api from '../services/api'
import { imageFileToDataUrl } from '../utils/image'
import { useUnavailableUsers } from '../composables/useUnavailableUsers'
import PdfCheckInUploadModal from '../components/PdfCheckInUploadModal.vue'
import { BaseModal, BaseButton } from '../components/ui'
import InspectionHeader from '../components/inspection/InspectionHeader.vue'
import BookingCard from '../components/inspection/BookingCard.vue'
import PeopleCard from '../components/inspection/PeopleCard.vue'
import AdditionalFeeCard from '../components/inspection/AdditionalFeeCard.vue'
import PropertyCard from '../components/inspection/PropertyCard.vue'
import ReportCard from '../components/inspection/ReportCard.vue'
import ActivityTabs from '../components/inspection/ActivityTabs.vue'
import OrphanPhotosModal from '../components/inspection/OrphanPhotosModal.vue'
import { formatUKDate, describeSchedule } from '../components/inspection/format'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const toast = useToast()
const confirmDialog = useConfirm()

const inspection = ref(null)
const templates = ref([])
const users = ref([])
const loading = ref(true)

const canEdit = computed(() => authStore.isAdmin || authStore.isManager)
const status = computed(() => inspection.value?.status)

// ── Loading & saving ────────────────────────────────────────────────

// Put a fresh record on the page without touching `loading` (which would
// blank the whole page).
function applyInspection(data) {
  inspection.value = data
  localPhoto.value = data.property?.overview_photo || null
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

// Save with the usual error handling. Throws on failure so an inline field
// stays open with what was typed. If the clerk is unavailable, offers to
// override and save anyway.
async function save(updates) {
  try {
    await saveInspection(updates)
  } catch (error) {
    const body = error.response?.data
    if (error.response?.status === 422 && body?.code === 'clerk_unavailable') {
      if (body.can_override) {
        const ok = await confirmDialog.ask(`${body.error}\n\nOverride their availability and save anyway?`,
          { title: 'Clerk unavailable', confirmText: 'Save anyway' })
        if (ok) return save({ ...updates, override_availability: true })
      }
      toast.warning(body.error)
      throw error
    }
    console.error('Failed to save:', error)
    toast.error(body?.error || 'Failed to save — check your connection and try again')
    throw error
  }
}
const saveField = (field, value) => save({ [field]: value })

const TOGGLE_MESSAGES = {
  tenant_confirmed: ['Access confirmed', 'Access marked as not confirmed'],
  confirmed:        ['Booking confirmed — confirmation email sent to the client', 'Booking marked unconfirmed'],
  invoice_paid:     ['Invoice marked paid', 'Invoice marked unpaid'],
}
async function toggleField(field) {
  const next = !inspection.value[field]
  try {
    await save({ [field]: next })
    const [on, off] = TOGGLE_MESSAGES[field] || ['Saved', 'Saved']
    toast.success(next ? on : off)
  } catch { /* save() already told the user */ }
}

async function fetchTemplates() {
  try { templates.value = (await api.getTemplates()).data } catch (e) { console.error('Failed to fetch templates:', e) }
}
async function fetchUsers() {
  try { users.value = (await api.getUsers()).data } catch (e) { console.error('Failed to fetch users:', e) }
}

// Anyone who can carry out an inspection: clerks, plus managers and admins.
// Clerks unavailable at this date/time are hidden (the assigned one stays listed).
const { unavailableIds } = useUnavailableUsers(
  () => inspection.value?.conduct_date,
  () => inspection.value?.conduct_time_preference,
)
const assignableClerks = computed(() => users.value
  .filter(u => ['clerk', 'manager', 'admin'].includes(u.role))
  .filter(c => !unavailableIds.value.includes(c.id) || c.id === inspection.value?.inspector_id))
const typists = computed(() => users.value.filter(u => u.role === 'typist'))

// ── Workflow ────────────────────────────────────────────────────────
// Human typist: full pipeline. AI reports (ai_instant / ai_room / AI typist):
// skip Processing and Review — the phone syncs straight to Complete.
// No mode set: skip Processing, keep Review for a manager's sign-off.
const ALL_STEPS = [
  { key: 'created', label: 'Created' },
  { key: 'assigned', label: 'Assigned' },
  { key: 'active', label: 'Active' },
  { key: 'processing', label: 'Processing' },
  { key: 'review', label: 'Review' },
  { key: 'complete', label: 'Complete' },
]
// The mode that actually applies: this inspection's choice, else the clerk's
// profile ("inherit"), else the assigned typist's.
const effectiveMode = computed(() => {
  const i = inspection.value
  if (!i) return null
  return i.typist_mode_override || i.inspector?.typist_mode || i.typist_mode || null
})
const statusSteps = computed(() => {
  const mode = effectiveMode.value
  if (inspection.value?.typist_is_ai || mode === 'ai_instant' || mode === 'ai_room') {
    return ALL_STEPS.filter(s => s.key !== 'processing' && s.key !== 'review')
  }
  if (mode === 'human') return ALL_STEPS
  return ALL_STEPS.filter(s => s.key !== 'processing')
})
const stepIndex = computed(() => statusSteps.value.findIndex(s => s.key === status.value))
const nextStep = computed(() => statusSteps.value[stepIndex.value + 1] ?? null)
const prevStep = computed(() => statusSteps.value[stepIndex.value - 1] ?? null)

const canAdvance = computed(() => {
  if (!inspection.value || authStore.isClient || !nextStep.value) return false
  if (canEdit.value) return true
  return ['assigned', 'active'].includes(status.value)
})
const canGoBack = computed(() => canEdit.value && stepIndex.value > 0)

// Clients only see created → assigned → complete.
const CLIENT_STEPS = ['created', 'assigned', 'complete']
const displaySteps = computed(() => authStore.isClient
  ? statusSteps.value.filter(s => CLIENT_STEPS.includes(s.key))
  : statusSteps.value)
const displayStepIndex = computed(() => {
  const idx = displaySteps.value.findIndex(s => s.key === status.value)
  if (idx !== -1) return idx
  // Current status hidden (a client looking at active/processing/review):
  // show the last visible step before it.
  let closest = 0
  displaySteps.value.forEach((s, i) => { if (statusSteps.value.findIndex(ss => ss.key === s.key) < stepIndex.value) closest = i })
  return closest
})
const statusLabel = computed(() =>
  authStore.isClient && !CLIENT_STEPS.includes(status.value) ? 'In Progress' : '')

async function changeStatus(newStatus) {
  const label = statusSteps.value.find(s => s.key === newStatus)?.label
  const ok = await confirmDialog.ask(`Move inspection to "${label}"?`, { title: 'Change status', confirmText: 'Move' })
  if (!ok) return
  try {
    await save({ status: newStatus })
    toast.success(`Status updated to ${label}`)
  } catch { /* save() already told the user */ }
}

// Postpone = remove the date from a booked, not-yet-started job so it can be rescheduled later.
const isScheduledStatus = computed(() => ['created', 'assigned'].includes(status.value))
const canPostpone = computed(() => canEdit.value && isScheduledStatus.value && !!inspection.value?.conduct_date)
const isPostponed = computed(() => isScheduledStatus.value && !inspection.value?.conduct_date)

async function postponeInspection() {
  const ok = await confirmDialog.ask(
    'Remove the date so this inspection waits, undated, until it is rescheduled? The clerk stays assigned.',
    { title: 'Postpone inspection', confirmText: 'Postpone' })
  if (!ok) return
  try {
    await save({ conduct_date: null, conduct_time_preference: null, scheduled_date: null })
    toast.success('Inspection postponed')
  } catch { /* save() already told the user */ }
}

// Access confirmation (agent / landlord / tenant / keys) applies to dated, not-yet-started check ins/outs.
const showTenantConfirm = computed(() =>
  canEdit.value &&
  !!inspection.value?.conduct_date &&
  ['check_in', 'inventory', 'check_out'].includes(inspection.value?.inspection_type) &&
  isScheduledStatus.value)

// ── Header actions ──────────────────────────────────────────────────
const EDITING_STATUSES = ['active', 'processing', 'review']
const canOpenReport = computed(() => !authStore.isClient && (canEdit.value || EDITING_STATUSES.includes(status.value)))
const reportIsMainAction = computed(() => canOpenReport.value && EDITING_STATUSES.includes(status.value))
const openReport = () => router.push(`/inspections/${inspection.value.id}/report`)

const headerActions = computed(() => {
  const list = []
  if (reportIsMainAction.value) list.push({ label: 'Edit report', onClick: openReport })
  if (canAdvance.value) list.push({ label: `Advance to ${nextStep.value.label}`, variant: 'primary', onClick: () => changeStatus(nextStep.value.key) })
  if (status.value === 'complete') list.push({ label: 'Export PDF', variant: 'primary', loading: pdfPreviewing.value, onClick: previewServerPdf })
  return list
})

const menuItems = computed(() => [
  { label: 'Edit report', icon: '📝', hidden: !canOpenReport.value || reportIsMainAction.value, onClick: openReport },
  { label: `Back to ${prevStep.value?.label}`, icon: '↩', hidden: !canGoBack.value, onClick: () => changeStatus(prevStep.value.key) },
  { divider: true },
  { label: 'Email the report PDF', icon: '📤', hidden: status.value !== 'complete', onClick: () => { showSharePdf.value = true } },
  { label: 'Save as template', icon: '🗂', hidden: !(status.value === 'complete' && canEdit.value), onClick: openSaveAsTemplate },
  { label: 'Upload PDF Check In', icon: '📄', hidden: !(canEdit.value && inspection.value?.client_booked), onClick: () => { showPdfCheckInUpload.value = true } },
  { label: 'Recover photos', icon: '🔍', hidden: !canEdit.value, onClick: () => { showOrphans.value = true } },
])

const branding = computed(() => {
  const c = inspection.value?.client
  const name = c?.name || 'Client'
  return {
    clientName: name,
    primaryColor: c?.primary_color || '#1E3A8A',
    logoUrl: c?.logo || null,
    logoText: name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase(),
  }
})

// ── Date & time modal ───────────────────────────────────────────────
const showDateModal = ref(false)
const dateForm = ref({ date: '', pref: 'anytime', hour: '09', minute: '00' })
const savingDate = ref(false)
const TIME_OPTIONS = [
  { value: 'anytime', label: 'Anytime' },
  { value: 'am', label: 'AM (morning)' },
  { value: 'pm', label: 'PM (afternoon)' },
  { value: 'specific', label: 'Specific time' },
]
const HOURS = ['09', '10', '11', '12', '13', '14', '15', '16', '17']
const MINUTES = ['00', '15', '30', '45']

function openDateModal() {
  const i = inspection.value
  const pref = i.conduct_time_preference || 'anytime'
  const form = { date: i.conduct_date ? i.conduct_date.split('T')[0] : '', pref, hour: '09', minute: '00' }
  if (pref.startsWith('specific:')) {
    const [h, m] = pref.split(':')[1].split('_')
    Object.assign(form, { pref: 'specific', hour: h, minute: m })
  }
  dateForm.value = form
  showDateModal.value = true
}
const schedulePreview = computed(() => dateForm.value.pref === 'specific'
  ? describeSchedule(dateForm.value.hour, dateForm.value.minute, inspection.value?.inspection_type, inspection.value?.property?.bedrooms)
  : '')

async function saveDate() {
  const f = dateForm.value
  const updates = {
    conduct_time_preference: f.pref === 'specific' ? `specific:${f.hour}_${f.minute}` : f.pref,
  }
  if (f.date) updates.conduct_date = `${f.date}T00:00:00`
  savingDate.value = true
  try {
    await save(updates)
    toast.success('Date and time updated')
    showDateModal.value = false
  } catch { /* save() already told the user */ } finally {
    savingDate.value = false
  }
}

// ── Property photo ──────────────────────────────────────────────────
const showPhotoModal = ref(false)
const photoUploading = ref(false)
const localPhoto = ref(null)
const photoDraft = ref(null)

function openPhotoModal() { photoDraft.value = localPhoto.value; showPhotoModal.value = true }
async function onPhotoFileChange(e) {
  const file = e.target.files[0]
  e.target.value = ''
  if (!file) return
  if (file.size > 30 * 1024 * 1024) { toast.error('Photo must be under 30MB'); return }
  try { photoDraft.value = await imageFileToDataUrl(file) }
  catch { toast.error('Could not read that photo') }
}
async function savePhoto() {
  if (!inspection.value?.property_id) return
  photoUploading.value = true
  try {
    await api.updateProperty(inspection.value.property_id, { overview_photo: photoDraft.value })
    localPhoto.value = photoDraft.value
    if (inspection.value.property) inspection.value.property.overview_photo = photoDraft.value
    toast.success('Property photo saved')
    showPhotoModal.value = false
  } catch {
    toast.error('Failed to save photo')
  } finally {
    photoUploading.value = false
  }
}

// ── Activity log ────────────────────────────────────────────────────
// Lifecycle timeline: created → details added (office) → fetched to phone →
// started (on-site) → synced (phone → server) → completed. See
// backend/services/activity_log.py for how each event gets logged.
const activityLog = ref([])
const activityLoading = ref(false)
async function fetchActivityLog() {
  if (!inspection.value?.id) return
  // Only show the loading state the first time; later refreshes swap the list in quietly.
  activityLoading.value = !activityLog.value.length
  try {
    activityLog.value = (await api.getInspectionActivity(inspection.value.id)).data
  } catch (error) {
    console.error('Failed to fetch activity log:', error)
  } finally {
    activityLoading.value = false
  }
}

// ── Transcription export ────────────────────────────────────────────
const transcriptCount = computed(() => {
  if (!inspection.value?.report_data) return 0
  try { return (JSON.parse(inspection.value.report_data)._transcriptionLog || []).length } catch { return 0 }
})
const formatDate = d => formatUKDate(d) || 'Not set'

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

// ── Signatures ──────────────────────────────────────────────────────
const signatures = ref([])
const sendingLinks = ref(false)
async function fetchSignatures() {
  if (!inspection.value?.id) return
  try {
    signatures.value = (await api.get(`/api/inspections/${inspection.value.id}/signatures`)).data
  } catch (e) {
    console.error('Failed to load signatures:', e)
  }
}
async function sendSigningLinks(roles) {
  sendingLinks.value = true
  try {
    const results = (await api.post(`/api/inspections/${inspection.value.id}/signing-links`, { roles })).data
    const failed = Object.entries(results).filter(([, v]) => !v.sent)
    if (!failed.length) toast.success('Signing link(s) sent successfully')
    else failed.forEach(([role, v]) => toast.error(`${role}: ${v.error || 'Failed to send'}`))
    await fetchSignatures()
  } catch {
    toast.error('Failed to send signing links')
  } finally {
    sendingLinks.value = false
  }
}

// ── Server-side PDF export ──────────────────────────────────────────
const pdfPreviewing = ref(false)
async function previewServerPdf() {
  if (pdfPreviewing.value) return
  pdfPreviewing.value = true
  try {
    const resp = await api.previewPdf(inspection.value.id)
    // A server error comes back as a JSON blob — decode it for the message.
    if (resp.data.type === 'application/json') {
      const parsed = JSON.parse(await resp.data.text())
      throw new Error(parsed.error || 'Server error')
    }
    const disposition = resp.headers?.['content-disposition'] || ''
    const match = disposition.match(/filename="?([^";\n]+)"?/)
    const fname = match ? match[1] : `report_${inspection.value.id}.pdf`
    // a.download (not target=_blank): browsers block new tabs opened after an
    // async gap, but never block downloads.
    const url = URL.createObjectURL(resp.data)
    const a = document.createElement('a')
    a.href = url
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

// ── Email the PDF to chosen addresses ───────────────────────────────
const showSharePdf = ref(false)
const sharePdfEmails = ref('')
const sharePdfNotes = ref('')
const sharePdfSending = ref(false)
async function sendSharedPdf() {
  const emails = sharePdfEmails.value.split(',').map(e => e.trim()).filter(Boolean)
  if (!emails.length) { toast.error('Please enter at least one email address'); return }
  sharePdfSending.value = true
  try {
    await api.sharePdf(inspection.value.id, emails, sharePdfNotes.value.trim())
    toast.success(`Report is being sent to ${emails.join(', ')} — allow a minute for delivery`)
    showSharePdf.value = false
    sharePdfEmails.value = ''
    sharePdfNotes.value = ''
  } catch (err) {
    toast.error(err.response?.data?.error || 'Failed to queue report — check your connection and try again')
  } finally {
    sharePdfSending.value = false
  }
}

// ── Save as template ────────────────────────────────────────────────
const showSaveAsTemplate = ref(false)
const saveTemplateForm = ref({ name: '', inspection_type: 'check_in' })
const saveTemplateSaving = ref(false)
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

// ── Other modals ────────────────────────────────────────────────────
const showPdfCheckInUpload = ref(false)
const showOrphans = ref(false)
// Full template for the photo-recovery room list: the copy embedded in the
// inspection, else the one from the templates list.
const fullTemplate = computed(() => inspection.value?.template
  || templates.value.find(t => t.id === inspection.value?.template_id)
  || null)

onMounted(() => {
  fetchInspection()
  fetchTemplates()
  fetchUsers()
})
</script>

<template>
  <div class="idv">
    <div v-if="loading" class="idv-loading" aria-busy="true">
      <div class="idv-skel idv-skel--header"></div>
      <div class="idv-grid">
        <div class="idv-col"><div class="idv-skel"></div><div class="idv-skel"></div></div>
        <div class="idv-col"><div class="idv-skel"></div><div class="idv-skel"></div></div>
      </div>
    </div>

    <template v-else-if="inspection">
      <InspectionHeader
        :inspection="inspection"
        :branding="branding"
        :status-label="statusLabel"
        :steps="displaySteps"
        :step-index="displayStepIndex"
        :postponed="isPostponed"
        :actions="headerActions"
        :menu-items="menuItems"
        :can-edit-ref="canEdit"
        :save-ref="v => saveField('reference_number', v)"
        @back="router.push('/inspections')"
      />

      <div class="idv-grid">
        <div class="idv-col">
          <BookingCard
            :inspection="inspection"
            :can-edit="canEdit"
            :is-admin="authStore.isAdmin"
            :can-postpone="canPostpone"
            :is-postponed="isPostponed"
            :show-tenant-confirm="showTenantConfirm"
            :save-field="saveField"
            :toggle-field="toggleField"
            @edit-date="openDateModal"
            @postpone="postponeInspection"
          />
          <PeopleCard
            :inspection="inspection"
            :can-edit="canEdit"
            :show-staff="!authStore.isClient"
            :clerks="assignableClerks"
            :typists="typists"
            :effective-mode="effectiveMode"
            :save-field="saveField"
          />
          <AdditionalFeeCard v-if="canEdit && !authStore.isClient" :inspection-id="inspection.id" />
          <AdditionalFeeCard v-if="canEdit && !authStore.isClient" kind="clerk" :inspection-id="inspection.id" />
        </div>
        <div class="idv-col">
          <PropertyCard
            :inspection="inspection"
            :photo="localPhoto"
            :can-edit-photo="canEdit"
            @edit-photo="openPhotoModal"
          />
          <ReportCard
            v-if="!authStore.isClient"
            :inspection="inspection"
            :templates="templates"
            :can-edit="canEdit"
            :signatures="signatures"
            :sending-links="sendingLinks"
            :save-field="saveField"
            :send-links="sendSigningLinks"
            @applied="applyInspection"
          />
        </div>
      </div>

      <ActivityTabs
        v-if="!authStore.isClient"
        :inspection="inspection"
        :can-edit="canEdit"
        :is-admin="authStore.isAdmin"
        :activity-log="activityLog"
        :activity-loading="activityLoading"
        :transcript-count="transcriptCount"
        :save-field="saveField"
        @export-transcription="exportTranscription"
      />

      <!-- ═══════════ Modals ═══════════ -->

      <BaseModal v-model="showDateModal" title="Date & time">
        <div class="idv-form">
          <label class="idv-field">
            <span>Date</span>
            <DatePicker v-model="dateForm.date" class="input-field" />
          </label>
          <label class="idv-field">
            <span>Time</span>
            <select v-model="dateForm.pref" class="input-field">
              <option v-for="o in TIME_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
            </select>
          </label>
          <div v-if="dateForm.pref === 'specific'" class="idv-row">
            <label class="idv-field">
              <span>Hour</span>
              <select v-model="dateForm.hour" class="input-field"><option v-for="h in HOURS" :key="h" :value="h">{{ h }}</option></select>
            </label>
            <label class="idv-field">
              <span>Minute</span>
              <select v-model="dateForm.minute" class="input-field"><option v-for="m in MINUTES" :key="m" :value="m">{{ m }}</option></select>
            </label>
          </div>
          <p v-if="schedulePreview" class="idv-hint">{{ schedulePreview }}</p>
        </div>
        <template #footer>
          <BaseButton @click="showDateModal = false">Cancel</BaseButton>
          <BaseButton variant="primary" :loading="savingDate" @click="saveDate">Save</BaseButton>
        </template>
      </BaseModal>

      <BaseModal v-model="showPhotoModal" title="Cover photo">
        <div v-if="photoDraft" class="idv-photo">
          <img :src="photoDraft" alt="Preview" />
          <BaseButton size="sm" variant="danger" @click="photoDraft = null">Remove</BaseButton>
        </div>
        <label class="idv-upload">
          {{ photoDraft ? 'Choose a different photo' : 'Choose a photo' }}
          <input type="file" accept="image/*" @change="onPhotoFileChange" />
        </label>
        <p class="idv-hint">JPG, PNG or WEBP, up to 8MB. Appears on the report cover page.</p>
        <template #footer>
          <BaseButton @click="showPhotoModal = false">Cancel</BaseButton>
          <BaseButton variant="primary" :loading="photoUploading" :disabled="photoDraft === localPhoto" @click="savePhoto">Save photo</BaseButton>
        </template>
      </BaseModal>

      <BaseModal v-model="showSharePdf" title="Email the report PDF" @close="sharePdfNotes = ''">
        <div class="idv-form">
          <p class="idv-hint">The completed report PDF will be emailed to these addresses. Separate several with commas.</p>
          <label class="idv-field">
            <span>Email addresses</span>
            <textarea v-model="sharePdfEmails" class="input-field" rows="2" placeholder="landlord@example.com, tenant@example.com"></textarea>
          </label>
          <label class="idv-field">
            <span>Note <em>(optional)</em></span>
            <textarea v-model="sharePdfNotes" class="input-field" rows="3" placeholder="Anything to include in the email…"></textarea>
          </label>
        </div>
        <template #footer>
          <BaseButton @click="showSharePdf = false; sharePdfNotes = ''">Cancel</BaseButton>
          <BaseButton variant="primary" :loading="sharePdfSending" :disabled="!sharePdfEmails.trim()" @click="sendSharedPdf">Send report</BaseButton>
        </template>
      </BaseModal>

      <BaseModal v-model="showSaveAsTemplate" title="Save report as template">
        <div class="idv-form">
          <p class="idv-hint">
            Every room and item from this report becomes a new template, with today's conditions
            pre-filled as descriptions — so next time the clerk only updates what's changed.
          </p>
          <label class="idv-field">
            <span>Template name</span>
            <input v-model="saveTemplateForm.name" type="text" class="input-field" placeholder="e.g. 12 Acacia Avenue — Check In" @keydown.enter.prevent="submitSaveAsTemplate" />
          </label>
          <label class="idv-field">
            <span>Inspection type</span>
            <select v-model="saveTemplateForm.inspection_type" class="input-field">
              <option value="check_in">Check In</option>
              <option value="check_out">Check Out</option>
              <option value="midterm">Midterm Inspection</option>
              <option value="inventory">Inventory</option>
              <option value="damage_report">Damage Report</option>
            </select>
          </label>
        </div>
        <template #footer>
          <BaseButton @click="showSaveAsTemplate = false">Cancel</BaseButton>
          <BaseButton variant="primary" :loading="saveTemplateSaving" :disabled="!saveTemplateForm.name.trim()" @click="submitSaveAsTemplate">Save template</BaseButton>
        </template>
      </BaseModal>

      <OrphanPhotosModal v-model="showOrphans" :inspection="inspection" :template="fullTemplate" />

      <PdfCheckInUploadModal
        v-if="showPdfCheckInUpload"
        :inspection="inspection"
        :templates="templates"
        @close="showPdfCheckInUpload = false"
        @saved="showPdfCheckInUpload = false; fetchInspection({ silent: true })"
      />
    </template>
  </div>
</template>

<style scoped>
.idv { display: flex; flex-direction: column; gap: var(--space-4); max-width: 1200px; margin: 0 auto; }
.idv-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--space-4); align-items: start; }
.idv-col { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }

.idv-loading { display: flex; flex-direction: column; gap: var(--space-4); }
.idv-skel { height: 220px; border-radius: var(--radius-lg); background: linear-gradient(90deg, var(--border-light) 0%, var(--bg-subtle) 50%, var(--border-light) 100%); background-size: 200% 100%; animation: idv-shimmer 1.2s ease-in-out infinite; }
.idv-skel--header { height: 150px; }
@keyframes idv-shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }

/* Modal forms */
.idv-form { display: flex; flex-direction: column; gap: var(--space-4); }
.idv-field { display: flex; flex-direction: column; gap: 6px; flex: 1; }
.idv-field > span { font-size: var(--text-sm); font-weight: 600; color: var(--text-label); }
.idv-field em { font-weight: 400; color: var(--text-faint); }
.idv-row { display: flex; gap: var(--space-3); }
.idv-hint { margin: 0; font-size: var(--text-sm); color: var(--text-muted); line-height: 1.5; }
.idv-photo { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); margin-bottom: var(--space-4); }
.idv-photo img { width: 100%; max-height: 300px; object-fit: cover; border-radius: var(--radius); }
.idv-upload { display: inline-block; margin-bottom: var(--space-2); padding: 9px 16px; border: 1px dashed var(--border-input); border-radius: var(--radius); color: var(--primary); font-size: var(--text-base); font-weight: 600; cursor: pointer; }
.idv-upload:hover { border-color: var(--primary); background: var(--primary-soft); }
.idv-upload input { display: none; }

@media (max-width: 1024px) {
  .idv-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
