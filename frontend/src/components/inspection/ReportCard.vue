<script setup>
// Everything about the report itself: which template, starting from a
// previous Check In, the deposit (Check Outs), and signatures.
import { ref, computed } from 'vue'
import api from '../../services/api'
import { useToast } from '../../composables/useToast'
import { BaseCard, BaseButton, InlineField } from '../ui'
import { typeLabel, formatMoney } from './format'

const props = defineProps({
  inspection:   { type: Object, required: true },
  templates:    { type: Array, default: () => [] },
  canEdit:      { type: Boolean, default: false },
  signatures:   { type: Array, default: () => [] },
  sendingLinks: { type: Boolean, default: false },
  saveField:    { type: Function, required: true },
  sendLinks:    { type: Function, required: true }, // (roles) => void
})
const emit = defineEmits(['applied'])
const toast = useToast()

const templateOptions = computed(() => [
  { value: null, label: 'No template' },
  ...props.templates.map(t => ({ value: t.id, label: t.name })),
])

const SCHEME_OPTIONS = [
  { value: null, label: 'Not set' },
  { value: 'TDS', label: 'TDS (Tenancy Deposit Scheme)' },
  { value: 'mydeposits', label: 'mydeposits' },
  { value: 'DPS', label: 'DPS (Deposit Protection Service)' },
]

// ── Start from a previous Check In ──────────────────────────────────
const pickerOpen = ref(false)
const history = ref(null)
const historyLoading = ref(false)
const selectedSourceId = ref(null)
const applying = ref(false)

const candidates = computed(() => (history.value || []).filter(h =>
  h.inspection_type === 'check_in' && h.has_report_data && h.id !== props.inspection.id))

async function openPicker() {
  pickerOpen.value = true
  if (history.value) return
  historyLoading.value = true
  try {
    history.value = (await api.getPropertyHistory(props.inspection.property_id)).data
  } catch {
    toast.error('Failed to load property history')
  } finally {
    historyLoading.value = false
  }
}
function closePicker() { pickerOpen.value = false; selectedSourceId.value = null }

async function applySource() {
  if (!selectedSourceId.value) return
  applying.value = true
  try {
    const res = await api.applySourceInspection(props.inspection.id, selectedSourceId.value)
    emit('applied', res.data)
    closePicker()
    toast.success('Template and report data copied from previous report')
  } catch (e) {
    toast.error(e?.response?.data?.error || 'Failed to apply source inspection')
  } finally {
    applying.value = false
  }
}

// ── Signatures ──────────────────────────────────────────────────────
const shortDate = d => new Date(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const sig = role => props.signatures.find(s => s.role === role) || null

const signRows = computed(() => [
  { role: 'clerk', label: 'Clerk', remote: false },
  { role: 'tenant', label: 'Tenant', remote: true, email: props.inspection.tenant_email },
  { role: 'landlord_agent', label: 'Landlord / Agent', remote: true, email: props.inspection.landlord_email },
].map(r => {
  const s = sig(r.role)
  let state = 'none'
  if (s && (s.signed_at)) state = 'signed'
  else if (s && r.remote) state = 'sent'
  return { ...r, s, state }
}))
</script>

<template>
  <BaseCard title="Report">
    <!-- Template -->
    <div class="rc-row">
      <InlineField
        class="rc-grow"
        label="Template"
        type="select"
        :options="templateOptions"
        :model-value="inspection.template_id ?? null"
        :format="() => inspection.template_name || ''"
        placeholder="No template assigned"
        :readonly="!canEdit"
        :save="v => saveField('template_id', v)"
      />
      <span class="rc-type">{{ typeLabel(inspection.inspection_type) }}</span>
    </div>

    <div v-if="canEdit" class="rc-source">
      <button v-if="!pickerOpen" type="button" class="rc-textbtn" @click="openPicker">
        Start from a previous Check In…
      </button>
      <div v-else class="rc-picker">
        <div v-if="historyLoading" class="rc-muted">Loading…</div>
        <template v-else-if="candidates.length">
          <select v-model="selectedSourceId" class="rc-select" aria-label="Previous Check In">
            <option :value="null" disabled>Choose a previous Check In…</option>
            <option v-for="h in candidates" :key="h.id" :value="h.id">
              {{ h.reference_number || `#${h.id}` }}<template v-if="h.conduct_date"> · {{ new Date(h.conduct_date).toLocaleDateString('en-GB') }}</template><template v-if="h.template_name"> · {{ h.template_name }}</template>
            </option>
          </select>
          <BaseButton size="sm" variant="primary" :disabled="!selectedSourceId" :loading="applying" @click="applySource">Apply</BaseButton>
        </template>
        <span v-else class="rc-muted">No completed Check In reports for this property.</span>
        <BaseButton size="sm" variant="ghost" @click="closePicker">Cancel</BaseButton>
      </div>
    </div>

    <!-- Deposit (Check Out only) -->
    <section v-if="inspection.inspection_type === 'check_out'" class="rc-section">
      <h4 class="rc-heading">Deposit</h4>
      <div class="rc-grid">
        <InlineField
          label="Amount"
          type="number"
          :model-value="inspection.deposit_amount"
          :format="v => formatMoney(v)"
          :readonly="!canEdit"
          :input-attrs="{ step: '0.01', min: '0' }"
          :save="v => saveField('deposit_amount', v)"
        />
        <InlineField
          label="Scheme"
          type="select"
          :options="SCHEME_OPTIONS"
          :model-value="inspection.deposit_scheme || null"
          :readonly="!canEdit"
          :save="v => saveField('deposit_scheme', v)"
        />
        <InlineField
          label="Certificate ref"
          :model-value="inspection.deposit_ref"
          :readonly="!canEdit"
          :save="v => saveField('deposit_ref', v)"
        />
      </div>
    </section>

    <!-- Signatures -->
    <section class="rc-section">
      <div class="rc-heading-row">
        <h4 class="rc-heading">Signatures</h4>
        <BaseButton
          v-if="canEdit"
          size="sm"
          variant="ghost"
          :loading="sendingLinks"
          @click="sendLinks(['tenant', 'landlord_agent'])"
        >Send all links</BaseButton>
      </div>
      <ul class="rc-sigs">
        <li v-for="r in signRows" :key="r.role" class="rc-sig">
          <span :class="['rc-sig__dot', `is-${r.state}`]" aria-hidden="true"></span>
          <span class="rc-sig__who">{{ r.label }}</span>
          <span class="rc-sig__status">
            <template v-if="r.state === 'signed'">
              Signed {{ shortDate(r.s.signed_at) }}<template v-if="r.s.signer_name"> · {{ r.s.signer_name }}</template><template v-if="r.remote"> ({{ r.s.method === 'in_person' ? 'in person' : 'remote' }})</template>
            </template>
            <template v-else-if="r.state === 'sent'">Link sent — awaiting signature</template>
            <template v-else-if="!r.remote">Awaiting signature</template>
            <template v-else-if="!r.email">No email on record</template>
            <template v-else>Not sent</template>
          </span>
          <BaseButton
            v-if="canEdit && r.remote && r.state !== 'signed' && r.email"
            size="sm"
            :disabled="sendingLinks"
            @click="sendLinks([r.role])"
          >{{ r.state === 'sent' ? 'Resend' : 'Send link' }}</BaseButton>
        </li>
      </ul>
    </section>
  </BaseCard>
</template>

<style scoped>
.rc-row { display: flex; align-items: flex-end; gap: var(--space-3); }
.rc-grow { flex: 1; }
.rc-type { margin-bottom: 6px; padding: 3px 9px; border-radius: 999px; background: var(--primary-soft); color: var(--primary-hover); font-size: 12px; font-weight: 600; white-space: nowrap; }

.rc-source { margin-top: var(--space-2); }
.rc-textbtn { padding: 0; border: none; background: none; color: var(--primary); font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; }
.rc-textbtn:hover { text-decoration: underline; }
.rc-picker { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; padding: var(--space-3); border-radius: var(--radius); background: var(--bg-subtle); border: 1px solid var(--border); }
.rc-select { flex: 1; min-width: 200px; padding: 6px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: var(--surface); }
.rc-muted { flex: 1; font-size: var(--text-sm); color: var(--text-muted); }

.rc-section { margin-top: var(--space-4); padding-top: var(--space-4); border-top: 1px solid var(--border-light); }
.rc-heading-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); margin-bottom: var(--space-2); }
.rc-heading { margin: 0 0 var(--space-2); font-size: var(--text-xs); font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; color: var(--text-label); }
.rc-heading-row .rc-heading { margin: 0; }
.rc-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-4); }

.rc-sigs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.rc-sig { display: flex; align-items: center; gap: var(--space-2); padding: 8px 0; flex-wrap: wrap; }
.rc-sig + .rc-sig { border-top: 1px solid var(--border-light); }
.rc-sig__dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; background: var(--border-input); }
.rc-sig__dot.is-signed { background: var(--success); }
.rc-sig__dot.is-sent { background: var(--warning); }
.rc-sig__who { width: 130px; flex-shrink: 0; font-size: var(--text-base); font-weight: 600; color: var(--text); }
.rc-sig__status { flex: 1; min-width: 140px; font-size: var(--text-sm); color: var(--text-muted); }

@media (max-width: 480px) {
  .rc-grid { grid-template-columns: 1fr; }
  .rc-sig__who { width: auto; }
}
</style>
