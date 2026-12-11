<script setup>
// One panel per client: details edit in place, branding saves as you pick it,
// with the cover preview alongside. Replaces the separate View and Edit pop-ups.
//   <ClientPanel v-model="open" :client-id="id" @updated="c => …" @delete="c => …" />
import { ref, watch, computed } from 'vue'
import api from '../../services/api'
import { useToast } from '../../composables/useToast'
import { useConfirm } from '../../composables/useConfirm'
import { useAuthStore } from '../../stores/auth'
import { BaseModal, BaseButton, InlineField } from '../ui'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  clientId:   { type: Number, default: null },
})
const emit = defineEmits(['update:modelValue', 'updated', 'delete'])
const toast = useToast()
const confirmDialog = useConfirm()
const auth = useAuthStore()

const client = ref(null)
const loading = ref(false)

watch(() => [props.modelValue, props.clientId], async ([open, id]) => {
  if (!open || !id) return
  loading.value = true
  client.value = null
  pushMessage.value = ''
  try {
    client.value = (await api.getClient(id)).data
    colorDraft.value = client.value.primary_color || DEFAULT_COLOR
  } catch {
    toast.error('Failed to load client')
    emit('update:modelValue', false)
  } finally {
    loading.value = false
  }
}, { immediate: true })

async function save(updates) {
  try {
    const res = await api.updateClient(client.value.id, updates)
    client.value = { ...client.value, ...res.data }
    emit('updated', res.data)
  } catch (e) {
    toast.error('Failed to save')
    throw e
  }
}
const saveField = (f, v) => save({ [f]: v })
function saveName(v) {
  if (!v?.trim()) { toast.warning('A client needs a name'); return Promise.reject(new Error('empty')) }
  return saveField('name', v.trim())
}

// ── Branding ───────────────────────────────────────────────────────────────
const DEFAULT_COLOR = '#1E3A8A'
const PRESETS = ['#1E3A8A', '#1D4ED8', '#0EA5E9', '#0D9488', '#16A34A', '#CA8A04', '#DC2626', '#9333EA', '#DB2777', '#EA580C', '#374151', '#000000']
const HEX_RE = /^#[0-9a-f]{6}$/i
const colorDraft = ref(DEFAULT_COLOR)

async function commitColor(value = colorDraft.value) {
  if (!HEX_RE.test(value)) { colorDraft.value = client.value.primary_color || DEFAULT_COLOR; return }
  colorDraft.value = value
  if (value.toLowerCase() === (client.value.primary_color || '').toLowerCase()) return
  try { await save({ primary_color: value }); toast.success('Brand colour saved') } catch { /* toast shown */ }
}

const logoInput = ref(null)
const logoSaving = ref(false)
function chooseLogo() { logoInput.value.value = ''; logoInput.value.click() }
function onLogoFile(e) {
  const file = e.target.files[0]
  if (!file) return
  if (file.size > 2 * 1024 * 1024) { toast.error('Logo must be under 2MB'); return }
  const reader = new FileReader()
  reader.onload = async () => {
    logoSaving.value = true
    try { await save({ logo: reader.result }); toast.success('Logo saved') } catch { /* toast shown */ }
    finally { logoSaving.value = false }
  }
  reader.readAsDataURL(file)
}
async function removeLogo() {
  const ok = await confirmDialog.ask('Remove this logo? Reports will show initials instead.', { title: 'Remove logo', confirmText: 'Remove', danger: true })
  if (!ok) return
  logoSaving.value = true
  try { await save({ logo: null }); toast.success('Logo removed') } catch { /* toast shown */ }
  finally { logoSaving.value = false }
}

const initials = computed(() => {
  const name = client.value?.company || client.value?.name || ''
  return name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase() || 'CL'
})
const since = computed(() => client.value?.created_at
  ? new Date(client.value.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
  : '—')

// ── Account ────────────────────────────────────────────────────────────────
const pushing = ref(false)
const pushMessage = ref('')
async function pushAccountDetails() {
  const c = client.value
  const ok = await confirmDialog.ask(
    `This resets the password for ${c.name} and emails new login details to ${c.email}. Continue?`,
    { title: 'Reset client password', confirmText: 'Send new login details', danger: true })
  if (!ok) return
  pushing.value = true
  pushMessage.value = ''
  try {
    await api.pushClientCredentials(c.id)
    pushMessage.value = `Login details sent to ${c.email}`
  } catch (err) {
    pushMessage.value = err.response?.data?.error || 'Failed to send login details'
  } finally {
    pushing.value = false
  }
}
</script>

<template>
  <BaseModal
    :model-value="modelValue"
    size="lg"
    :title="client?.name || 'Client'"
    @update:model-value="v => emit('update:modelValue', v)"
  >
    <div v-if="loading || !client" class="cp-loading">Loading…</div>

    <div v-else class="cp">
      <section class="cp-col">
        <h3 class="cp-h">Details</h3>
        <InlineField label="Name" :model-value="client.name" :save="saveName" />
        <InlineField label="Company" :model-value="client.company" :save="v => saveField('company', v)" empty-value="" />
        <InlineField
          label="Email(s) for reports" type="text" :model-value="client.email"
          :save="v => saveField('email', v)" empty-value=""
          :input-attrs="{ placeholder: 'one@example.com, two@example.com' }"
        />
        <p class="cp-hint">Separate several addresses with commas. A new address gets its own client login.</p>
        <InlineField label="Phone" type="tel" :model-value="client.phone" :save="v => saveField('phone', v)" empty-value="" />
        <InlineField label="Address" type="textarea" :model-value="client.address" :save="v => saveField('address', v)" empty-value="" />

        <div class="cp-facts">
          <div v-if="client.property_count != null"><span>Properties</span><strong>{{ client.property_count }}</strong></div>
          <div><span>Client since</span><strong>{{ since }}</strong></div>
        </div>
      </section>

      <section class="cp-col">
        <h3 class="cp-h">Branding</h3>

        <div class="cp-block">
          <span class="cp-label">Logo</span>
          <div class="cp-logo-row">
            <div class="cp-logo" :style="{ background: colorDraft }">
              <img v-if="client.logo" :src="client.logo" alt="" />
              <span v-else>{{ initials }}</span>
            </div>
            <BaseButton size="sm" :loading="logoSaving" @click="chooseLogo">{{ client.logo ? 'Replace' : 'Upload' }}</BaseButton>
            <BaseButton v-if="client.logo" size="sm" variant="ghost" :disabled="logoSaving" @click="removeLogo">Remove</BaseButton>
            <input ref="logoInput" type="file" accept="image/*" hidden @change="onLogoFile" />
          </div>
          <p class="cp-hint">PNG, JPG or SVG, up to 2MB.</p>
        </div>

        <div class="cp-block">
          <span class="cp-label">Brand colour</span>
          <div class="cp-color-row">
            <input v-model="colorDraft" type="color" class="cp-color-native" aria-label="Pick brand colour" @change="commitColor()" />
            <input
              v-model="colorDraft" type="text" class="cp-hex" maxlength="7" aria-label="Brand colour hex"
              @keydown.enter.prevent="commitColor()" @blur="commitColor()"
            />
          </div>
          <div class="cp-presets">
            <button
              v-for="c in PRESETS" :key="c" type="button" :title="c" :aria-label="c"
              :class="['cp-swatch', { on: colorDraft.toLowerCase() === c.toLowerCase() }]"
              :style="{ background: c }" @click="commitColor(c)"
            ></button>
          </div>
        </div>

        <div class="cp-block">
          <span class="cp-label">Report cover preview</span>
          <div class="cp-cover" :style="{ '--c': colorDraft }">
            <div class="cp-cover-top">
              <span class="cp-cover-logo"><img v-if="client.logo" :src="client.logo" alt="" /><template v-else>{{ initials }}</template></span>
              <span class="cp-cover-name">{{ client.company || client.name }}</span>
            </div>
            <div class="cp-cover-photo"></div>
            <div class="cp-cover-foot">Check In Report</div>
          </div>
          <p v-if="client.report_color_override" class="cp-hint">
            Reports use an override colour <span class="cp-dot" :style="{ background: client.report_color_override }"></span>{{ client.report_color_override }} (Settings → Reports).
          </p>
        </div>
      </section>
    </div>

    <template #footer>
      <BaseButton v-if="client" variant="ghost" class="cp-delete" @click="emit('delete', client)">Delete client</BaseButton>
      <span v-if="pushMessage" class="cp-push-msg">{{ pushMessage }}</span>
      <BaseButton v-if="client && auth.isAdmin" :loading="pushing" :disabled="!client.email" @click="pushAccountDetails">Send new login details</BaseButton>
      <BaseButton variant="primary" @click="emit('update:modelValue', false)">Done</BaseButton>
    </template>
  </BaseModal>
</template>

<style scoped>
.cp-loading { padding: 40px; text-align: center; color: var(--text-muted); }
.cp { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-6); }
.cp-col { display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
.cp-h { margin: 0; font-size: var(--text-xs); font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--text-muted); }
.cp-hint { margin: -6px 0 0; font-size: var(--text-xs); color: var(--text-muted); }
.cp-block { display: flex; flex-direction: column; gap: 8px; }
.cp-block .cp-hint { margin: 0; }
.cp-label { font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }

.cp-facts { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-3); padding-top: var(--space-3); border-top: 1px solid var(--border-light); }
.cp-facts span { display: block; font-size: var(--text-xs); color: var(--text-muted); }
.cp-facts strong { font-size: var(--text-sm); font-weight: 600; color: var(--text); }

.cp-logo-row { display: flex; align-items: center; gap: var(--space-2); }
.cp-logo { width: 48px; height: 48px; border-radius: var(--radius); display: flex; align-items: center; justify-content: center; overflow: hidden; color: #fff; font-weight: 700; flex-shrink: 0; }
.cp-logo img { width: 100%; height: 100%; object-fit: contain; background: #fff; padding: 4px; }

.cp-color-row { display: flex; gap: var(--space-2); }
.cp-color-native { width: 40px; height: 36px; padding: 2px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: #fff; cursor: pointer; }
.cp-hex { width: 110px; padding: 7px 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: 600 var(--text-sm) ui-monospace, monospace; color: var(--text); }
.cp-hex:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.cp-presets { display: flex; flex-wrap: wrap; gap: 6px; }
.cp-swatch { width: 22px; height: 22px; border-radius: 5px; border: 2px solid transparent; cursor: pointer; padding: 0; }
.cp-swatch.on { border-color: #fff; outline: 2px solid var(--primary); }
.cp-swatch:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }

.cp-cover { height: 130px; border-radius: var(--radius); overflow: hidden; border: 1px solid var(--border-light); display: flex; flex-direction: column; box-shadow: var(--shadow-sm); }
.cp-cover-top { background: var(--c); padding: 10px 12px; display: flex; align-items: center; gap: 8px; }
.cp-cover-logo { width: 26px; height: 26px; border-radius: 4px; background: rgba(255, 255, 255, .2); display: flex; align-items: center; justify-content: center; overflow: hidden; font-size: 9px; font-weight: 700; color: #fff; }
.cp-cover-logo img { width: 100%; height: 100%; object-fit: contain; background: rgba(255, 255, 255, .9); }
.cp-cover-name { font-size: 11px; font-weight: 700; color: #fff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cp-cover-photo { flex: 1; background: var(--bg-subtle); }
.cp-cover-foot { background: var(--c); padding: 5px 12px; font-size: 9px; color: rgba(255, 255, 255, .85); }
.cp-dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin: 0 3px -1px 2px; }

.cp-delete { margin-right: auto; color: var(--danger); }
.cp-push-msg { font-size: var(--text-xs); color: var(--success); }

@media (max-width: 768px) {
  .cp { grid-template-columns: 1fr; gap: var(--space-5); }
}
</style>
