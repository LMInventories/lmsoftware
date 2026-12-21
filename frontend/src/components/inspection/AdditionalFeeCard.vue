<script setup>
// An extra charge on this one job (distance, above and beyond). Admin and manager only.
// The amount is added to the job's fee on the invoice; the invoice shows one total and never mentions it.
import { ref, onMounted, watch } from 'vue'
import api from '../../services/api'
import { BaseCard } from '../ui'
import HelpHint from '../ui/HelpHint.vue'

const props = defineProps({
  inspectionId: { type: Number, required: true },
  kind:         { type: String, default: 'invoice' },   // 'invoice' = Additional fee, 'clerk' = Additional clerk fee
})
const clerk = props.kind === 'clerk'
const path = clerk ? 'additional-clerk-fee' : 'additional-fee'

const amount = ref('')
const locked = ref(false)
const saved = ref('')          // what is stored, to know when there is something to save
const msg = ref('')
const error = ref('')
const busy = ref(false)

function apply(d) {
  locked.value = !!d.locked
  amount.value = d.amount ? String(d.amount) : ''
  saved.value = amount.value
}
async function load() {
  try { apply((await api.http.get(`/api/billing/${path}/${props.inspectionId}`)).data) }
  catch { error.value = 'Could not load the additional fee.' }
}
onMounted(load)
watch(() => props.inspectionId, load)

async function save() {
  error.value = ''; msg.value = ''; busy.value = true
  try {
    apply((await api.http.put(`/api/billing/${path}/${props.inspectionId}`, { amount: amount.value })).data)
    msg.value = 'Saved'
    setTimeout(() => (msg.value = ''), 2500)
  } catch (e) { error.value = e.response?.data?.error || 'That did not save.' }
  finally { busy.value = false }
}
</script>

<template>
  <BaseCard>
    <template #header>
      <h3 class="af-title">{{ clerk ? 'Additional clerk fee' : 'Additional fee' }}
        <HelpHint v-if="clerk">A set amount paid to the clerk for this job, on top of what their clerk pay rules already give them. It is added to the clerk's pay in Finance and never appears on the invoice, and it does not change what the client is charged. Only admins and managers can see or change it.</HelpHint>
        <HelpHint v-else>An extra charge for this job only, such as a distance or "above and beyond" fee. It is added to the job's normal fee before the client's uplift, and the invoice shows a single amount for the job without mentioning the extra. For example, a £120 Inventory &amp; Check In with an £80 additional fee is invoiced as £200 (plus the client's uplift, if they have one). It is also included in the Fee column on the Finance page, but not in clerk pay. It can't be changed after the invoice has been generated.</HelpHint>
      </h3>
    </template>
    <div class="af-row">
      <label class="af-field">
        <span class="af-pound">£</span>
        <input v-model="amount" type="number" min="0" step="0.01" inputmode="decimal" placeholder="0.00"
               :disabled="locked || busy" aria-label="Amount in pounds" @keydown.enter.prevent="save" />
      </label>
      <button type="button" class="af-btn" :disabled="locked || busy || amount === saved" @click="save">Save</button>
      <span v-if="msg" class="af-ok" role="status">{{ msg }}</span>
    </div>
    <p v-if="locked" class="af-note">An invoice has already been generated for this job, so the additional fee is locked.</p>
    <p v-if="error" class="af-err" role="alert">{{ error }}</p>
  </BaseCard>
</template>

<style scoped>
.af-title { display: flex; align-items: center; margin: 0; font-size: var(--text-sm); font-weight: 700; letter-spacing: .02em; text-transform: uppercase; color: var(--text-label); }
.af-row { display: flex; align-items: center; gap: var(--space-3); }
.af-field { display: flex; align-items: center; gap: 6px; padding: 0 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); background: #fff; }
.af-pound { color: var(--text-label); font-weight: 600; }
.af-field input { width: 110px; padding: 8px 0; border: none; outline: none; font: inherit; font-size: 14px; background: transparent; }
.af-field:focus-within { border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.af-field input:disabled { color: var(--text-muted); }
.af-btn { padding: 8px 16px; border: none; border-radius: var(--radius-sm); background: var(--primary); color: #fff; font: inherit; font-size: 14px; font-weight: 600; cursor: pointer; }
.af-btn:disabled { opacity: .45; cursor: default; }
.af-ok { color: var(--success); font-size: 13px; font-weight: 600; }
.af-note { margin: var(--space-3) 0 0; color: var(--text-label); font-size: 13px; }
.af-err { margin: var(--space-3) 0 0; color: var(--danger); font-size: 13px; }
</style>
