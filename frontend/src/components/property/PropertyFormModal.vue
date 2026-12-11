<script setup>
// Add / edit a property. Used by the Properties list (everything) and the
// property page (address only — beds, baths and meters edit in place there).
//   <PropertyFormModal v-model="open" :property="p" :clients="clients" @saved="onSaved" />
// property null → create. Emits saved(data, { addInspection }).
import { ref, computed, watch } from 'vue'
import api from '../../services/api'
import { useToast } from '../../composables/useToast'
import { useAuthStore } from '../../stores/auth'
import { BaseModal, BaseButton } from '../ui'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  property:   { type: Object, default: null },
  clients:    { type: Array, default: () => [] },
  addressOnly:{ type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'saved'])
const toast = useToast()
const auth = useAuthStore()

const isEdit = computed(() => !!props.property)
const showClient = computed(() => !auth.isClient && !props.addressOnly)
const title = computed(() => props.addressOnly ? 'Edit address' : isEdit.value ? 'Edit property' : 'Add property')

const form = ref(blank())
const saving = ref(false)

function blank() {
  return {
    address_line1: '', address_line2: '', city: '', postcode: '',
    bedrooms: '', bathrooms: '',
    meter_electricity: '', meter_gas: '', meter_heat: '', meter_water: '',
    client_id: auth.isClient ? auth.user?.client_id : null,
  }
}

function parseAddress(str) {
  if (!str) return { address_line1: '', address_line2: '', city: '', postcode: '' }
  const pcMatch = str.match(/([A-Z]{1,2}[0-9][0-9A-Z]?\s?[0-9][A-Z]{2})\s*$/i)
  const postcode = pcMatch ? pcMatch[1].toUpperCase() : ''
  const rest = str.replace(pcMatch ? pcMatch[1] : '', '').replace(/,\s*$/, '').trim()
  const parts = rest.split(',').map(s => s.trim()).filter(Boolean)
  return { address_line1: parts[0] || '', address_line2: parts[1] || '', city: parts[2] || parts[1] || '', postcode }
}

watch(() => props.modelValue, open => {
  if (!open) return
  resetLookup()
  const p = props.property
  form.value = p ? {
    ...parseAddress(p.address),
    bedrooms: p.bedrooms ?? '', bathrooms: p.bathrooms ?? '',
    meter_electricity: p.meter_electricity || '', meter_gas: p.meter_gas || '',
    meter_heat: p.meter_heat || '', meter_water: p.meter_water || '',
    client_id: p.client_id,
  } : blank()
}, { immediate: true })

// ── Address lookup ────────────────────────────────────────────────────────
// Postcode → full address list. Anything else → autocomplete as you type.
const PC_RE = /^[A-Z]{1,2}[0-9][0-9A-Z]?\s?[0-9][A-Z]{2}$/i
const query = ref('')
const searching = ref(false)
const mode = ref(null)              // 'postcode' | 'autocomplete'
const results = ref([])
const resultPostcode = ref('')
const showResults = ref(false)
let timer = null

function resetLookup() {
  query.value = ''; results.value = []; showResults.value = false; mode.value = null
}

function onQueryInput() {
  const q = query.value.trim()
  showResults.value = false
  clearTimeout(timer)
  if (q.length < 3 || PC_RE.test(q)) return
  timer = setTimeout(() => autocomplete(q), 350)
}

async function autocomplete(q) {
  searching.value = true
  try {
    results.value = (await api.addressAutocomplete(q)).data.suggestions || []
    mode.value = 'autocomplete'
    showResults.value = true
  } catch { toast.error('Address lookup failed') }
  finally { searching.value = false }
}

async function search() {
  const q = query.value.trim()
  if (q.length < 2) return
  if (!PC_RE.test(q)) return autocomplete(q)
  searching.value = true
  try {
    const res = await api.addressFindByPostcode(q)
    results.value = res.data.addresses || []
    resultPostcode.value = res.data.postcode || q.toUpperCase()
    mode.value = 'postcode'
    showResults.value = true
  } catch { toast.error('Postcode lookup failed') }
  finally { searching.value = false }
}

function fill(a, postcode) {
  form.value.address_line1 = a.line1 || ''
  form.value.address_line2 = [a.line2, a.line3].filter(Boolean).join(', ')
  form.value.city = a.city || ''
  form.value.postcode = a.postcode || postcode || ''
  resetLookup()
}

async function pick(r) {
  if (mode.value === 'postcode') return fill(r, resultPostcode.value)
  if (!r.url) {
    const parts = r.address.split(',').map(s => s.trim())
    return fill({ line1: parts[0], line2: parts[1], city: parts[3] || parts[2] }, '')
  }
  searching.value = true
  showResults.value = false
  try { fill((await api.addressGet(r.url)).data) }
  catch { toast.error('Could not fetch that address') }
  finally { searching.value = false }
}

// ── Save ──────────────────────────────────────────────────────────────────
const num = v => (v === '' || v === null ? null : Number(v))

async function submit(addInspection = false) {
  const f = form.value
  if (!f.address_line1.trim()) return toast.warning('Address line 1 is required')
  if (!f.postcode.trim()) return toast.warning('Postcode is required')
  if (showClient.value && !f.client_id) return toast.warning('Choose a client')

  const payload = { address: [f.address_line1, f.address_line2, f.city, f.postcode].map(s => s?.trim()).filter(Boolean).join(', ') }
  if (!props.addressOnly) {
    Object.assign(payload, {
      bedrooms: num(f.bedrooms), bathrooms: num(f.bathrooms),
      meter_electricity: f.meter_electricity, meter_gas: f.meter_gas,
      meter_heat: f.meter_heat, meter_water: f.meter_water,
      client_id: f.client_id,
    })
  }
  saving.value = true
  try {
    const res = isEdit.value
      ? await api.updateProperty(props.property.id, payload)
      : await api.createProperty(payload)
    toast.success(isEdit.value ? 'Property updated' : 'Property added')
    emit('update:modelValue', false)
    emit('saved', res.data, { addInspection })
  } catch {
    toast.error('Failed to save property')
  } finally {
    saving.value = false
  }
}

const METERS = [
  ['meter_electricity', 'Electricity', 'e.g. Under stairs cupboard'],
  ['meter_gas', 'Gas', 'e.g. External box, front wall'],
  ['meter_heat', 'Heat', 'e.g. Boiler cupboard'],
  ['meter_water', 'Water', 'e.g. Under kitchen sink'],
]
</script>

<template>
  <BaseModal
    :model-value="modelValue"
    :title="title"
    :size="addressOnly ? 'md' : 'lg'"
    @update:model-value="v => emit('update:modelValue', v)"
  >
    <form class="pfm" :class="{ 'pfm--wide': !addressOnly }" @submit.prevent="submit(false)">
      <div class="pfm-col">
        <label v-if="showClient" class="pfm-field">
          <span>Client</span>
          <select v-model="form.client_id" required>
            <option :value="null" disabled>Choose a client…</option>
            <option v-for="c in clients" :key="c.id" :value="c.id">{{ c.name }}{{ c.company ? ` (${c.company})` : '' }}</option>
          </select>
        </label>

        <div class="pfm-field pfm-lookup">
          <span>Find address</span>
          <div class="pfm-lookup-row">
            <input
              v-model="query"
              type="text"
              placeholder="Postcode, or start typing the street"
              autocomplete="off"
              @input="onQueryInput"
              @keydown.enter.prevent="search"
              @keydown.esc.stop="showResults = false"
            />
            <BaseButton size="sm" :loading="searching" @click="search">Search</BaseButton>
          </div>
          <div v-if="showResults" class="pfm-results" role="listbox">
            <div v-if="mode === 'postcode' && results.length" class="pfm-results-head">{{ results.length }} addresses for {{ resultPostcode }}</div>
            <button
              v-for="(r, i) in results" :key="i" type="button" role="option" class="pfm-result"
              @click="pick(r)"
            >
              <template v-if="mode === 'postcode'"><strong>{{ r.line1 }}</strong>{{ [r.line2, r.line3].filter(Boolean).map(x => ', ' + x).join('') }}</template>
              <template v-else>{{ r.address }}</template>
            </button>
            <div v-if="!results.length" class="pfm-empty">No addresses found</div>
          </div>
        </div>

        <label class="pfm-field"><span>Address line 1</span><input v-model="form.address_line1" type="text" required /></label>
        <label class="pfm-field"><span>Address line 2</span><input v-model="form.address_line2" type="text" /></label>
        <div class="pfm-row">
          <label class="pfm-field"><span>Town / city</span><input v-model="form.city" type="text" /></label>
          <label class="pfm-field"><span>Postcode</span><input v-model="form.postcode" type="text" required /></label>
        </div>
        <div v-if="!addressOnly" class="pfm-row">
          <label class="pfm-field">
            <span>Bedrooms</span>
            <select v-model="form.bedrooms"><option value="">—</option><option v-for="n in 10" :key="n" :value="n - 1">{{ n - 1 }}</option></select>
          </label>
          <label class="pfm-field">
            <span>Bathrooms</span>
            <select v-model="form.bathrooms"><option value="">—</option><option v-for="n in 10" :key="n" :value="n - 1">{{ n - 1 }}</option></select>
          </label>
        </div>
      </div>

      <div v-if="!addressOnly" class="pfm-col">
        <div class="pfm-heading">Meter locations <small>optional</small></div>
        <label v-for="[key, label, ph] in METERS" :key="key" class="pfm-field">
          <span>{{ label }}</span>
          <input v-model="form[key]" type="text" :placeholder="ph" />
        </label>
      </div>
      <button type="submit" hidden></button>
    </form>

    <template #footer>
      <BaseButton variant="ghost" @click="emit('update:modelValue', false)">Cancel</BaseButton>
      <BaseButton v-if="!isEdit" :disabled="saving" @click="submit(true)">Add &amp; book inspection</BaseButton>
      <BaseButton variant="primary" :loading="saving" @click="submit(false)">{{ isEdit ? 'Save' : 'Add property' }}</BaseButton>
    </template>
  </BaseModal>
</template>

<style scoped>
.pfm { display: grid; gap: var(--space-5); }
.pfm--wide { grid-template-columns: 1fr 1fr; }
.pfm-col { display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
.pfm-heading { font-size: var(--text-xs); font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--text-muted); }
.pfm-heading small { font-weight: 500; text-transform: none; letter-spacing: 0; margin-left: 4px; }
.pfm-field { display: flex; flex-direction: column; gap: 4px; }
.pfm-field > span { font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
.pfm-field input, .pfm-field select {
  padding: 8px 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-sm); color: var(--text); background: #fff; width: 100%;
}
.pfm-field input:focus, .pfm-field select:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.pfm-row { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-3); }
.pfm-lookup { position: relative; }
.pfm-lookup-row { display: flex; gap: 6px; }
.pfm-lookup-row input { flex: 1; }
.pfm-results {
  position: absolute; left: 0; right: 0; top: 100%; margin-top: 4px; z-index: 5;
  background: #fff; border: 1px solid var(--border-input); border-radius: var(--radius-sm);
  box-shadow: var(--shadow); max-height: 240px; overflow-y: auto;
}
.pfm-results-head { padding: 6px 12px; font-size: var(--text-xs); font-weight: 600; color: var(--primary); background: #f5f3ff; }
.pfm-result {
  display: block; width: 100%; text-align: left; padding: 9px 12px; border: none; background: none;
  border-bottom: 1px solid var(--border-light); font: inherit; font-size: var(--text-sm); color: var(--text); cursor: pointer;
}
.pfm-result:hover, .pfm-result:focus-visible { background: #f0f4ff; outline: none; }
.pfm-empty { padding: 10px 12px; font-size: var(--text-sm); color: var(--text-muted); font-style: italic; }

@media (max-width: 768px) {
  .pfm--wide { grid-template-columns: 1fr; }
}
</style>
