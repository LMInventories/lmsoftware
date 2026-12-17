<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../services/api'

const types = ref([])
const baseTypes = ref([])
const loading = ref(true)
const msg = ref('')
const error = ref('')

const editing = ref(null)          // null = closed, 0 = new, otherwise the id being edited
const form = ref({ name: '', base_type: '', pdf_title: '', invoice_label: '' })
const saving = ref(false)

function flash(t) { msg.value = t; setTimeout(() => { if (msg.value === t) msg.value = '' }, 3000) }
function fail(e) { error.value = e.response?.data?.error || 'That did not save.'; setTimeout(() => (error.value = ''), 6000) }

async function load() {
  loading.value = true
  try {
    const r = await api.getReportTypes()
    types.value = r.data.types
    baseTypes.value = r.data.base_types
  } catch (e) { fail(e) } finally { loading.value = false }
}
onMounted(load)

const baseLabel = (v) => baseTypes.value.find(b => b.value === v)?.label || v
const title = computed(() => form.value.pdf_title.trim() || form.value.name.trim() || 'the report type name')
const invoice = computed(() => form.value.invoice_label.trim() || form.value.name.trim() || 'the report type name')

function startNew() {
  editing.value = 0
  form.value = { name: '', base_type: '', pdf_title: '', invoice_label: '' }
}
function startEdit(t) {
  editing.value = t.id
  form.value = { name: t.name, base_type: t.base_type, pdf_title: t.pdf_title, invoice_label: t.invoice_label }
}
function cancel() { editing.value = null }

async function save() {
  saving.value = true
  try {
    if (editing.value === 0) await api.createReportType(form.value)
    else await api.updateReportType(editing.value, form.value)
    editing.value = null
    await load()
    flash('Saved')
  } catch (e) { fail(e) } finally { saving.value = false }
}
async function toggle(t) {
  try { await api.updateReportType(t.id, { active: !t.active }); await load() } catch (e) { fail(e) }
}
async function remove(t) {
  if (!window.confirm(`Delete the report type "${t.name}"? Any fees set for it are removed too.`)) return
  try { await api.deleteReportType(t.id); await load(); flash('Deleted') } catch (e) { fail(e) }
}
</script>

<template>
  <div class="rt">
    <h2 class="set-banner">Report Types</h2>
    <p class="hint">
      Name the jobs you do in your own words. Each report type chooses how it behaves, the title on its PDF and
      the wording on its invoice, and then gets its own row in Billing &amp; invoices &gt; Standard rates.
    </p>

    <div v-if="msg" class="rt-msg ok" role="status">{{ msg }}</div>
    <div v-if="error" class="rt-msg bad" role="alert">{{ error }}</div>
    <p v-if="loading">Loading…</p>

    <template v-else>
      <div v-if="!types.length && editing === null" class="rt-empty">
        <p>You have not added any report types yet.</p>
      </div>

      <ul v-if="types.length" class="rt-list">
        <li v-for="t in types" :key="t.id" :class="['rt-row', { off: !t.active }]">
          <div class="rt-main">
            <div class="rt-name">{{ t.name }} <span v-if="!t.active" class="rt-off">Switched off</span></div>
            <div class="rt-meta">
              Works like <strong>{{ baseLabel(t.base_type).split(' (')[0] }}</strong>
              · PDF title <strong>{{ t.pdf_title || t.name }}</strong>
              · Invoice <strong>{{ t.invoice_label || t.name }}</strong>
              <span v-if="t.in_use"> · used on {{ t.in_use }} job{{ t.in_use === 1 ? '' : 's' }}</span>
            </div>
          </div>
          <div class="rt-actions">
            <button type="button" class="btn" @click="startEdit(t)">Edit</button>
            <button type="button" class="btn" @click="toggle(t)">{{ t.active ? 'Switch off' : 'Switch on' }}</button>
            <button type="button" class="btn danger" :disabled="t.in_use > 0" :title="t.in_use ? 'Used by jobs, so switch it off instead' : ''" @click="remove(t)">Delete</button>
          </div>
        </li>
      </ul>

      <button v-if="editing === null" type="button" class="btn primary" @click="startNew">Add a report type</button>

      <form v-else class="rt-form" @submit.prevent="save">
        <h3 class="set-sub">{{ editing === 0 ? 'New report type' : 'Edit report type' }}</h3>
        <label>Name
          <input v-model="form.name" maxlength="60" placeholder="e.g. Move-In Inventory" required />
          <span class="note">In your own words. This is what you pick when booking a job.</span>
        </label>
        <label>Works like
          <select v-model="form.base_type" required>
            <option value="" disabled>Choose…</option>
            <option v-for="b in baseTypes" :key="b.value" :value="b.value">{{ b.label }}</option>
          </select>
          <span class="note">Decides which template and checks it uses, so everything else keeps working.</span>
        </label>
        <label>Title on the PDF
          <input v-model="form.pdf_title" maxlength="80" :placeholder="form.name || 'Same as the name'" />
        </label>
        <label>Wording on the invoice
          <input v-model="form.invoice_label" maxlength="80" :placeholder="form.name || 'Same as the name'" />
        </label>

        <div class="rt-preview">
          <div><span>Report cover</span>{{ title }}</div>
          <div><span>Invoice line</span>{{ invoice }}</div>
          <div><span>Standard rates row</span>{{ form.name.trim() || 'the report type name' }}</div>
        </div>

        <div class="rt-buttons">
          <button type="submit" class="btn primary" :disabled="saving">{{ saving ? 'Saving…' : 'Save report type' }}</button>
          <button type="button" class="btn" @click="cancel">Cancel</button>
        </div>
      </form>
    </template>
  </div>
</template>

<style scoped>
.rt .hint { color: var(--text-label); margin: 0 0 var(--space-4); }
.rt-msg { padding: 10px 14px; border-radius: var(--radius-sm); margin-bottom: var(--space-3); font-size: var(--text-sm); }
.rt-msg.ok { background: #dcfce7; color: #166534; } .rt-msg.bad { background: #fef2f2; color: #b91c1c; }
.rt-empty { padding: 14px 16px; background: var(--bg-subtle); border-radius: var(--radius-sm); color: var(--text-label); margin-bottom: var(--space-3); }
.rt-empty p { margin: 0; }
.rt-list { list-style: none; margin: 0 0 var(--space-4); padding: 0; display: flex; flex-direction: column; gap: 8px; }
.rt-row { display: flex; align-items: center; gap: 12px; padding: 12px 14px; background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-sm); }
.rt-row.off { background: var(--bg-subtle); }
.rt-main { flex: 1; min-width: 0; }
.rt-name { font-weight: 700; color: var(--text); }
.rt-off { margin-left: 8px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: #64748b; }
.rt-meta { font-size: var(--text-sm); color: var(--text-label); margin-top: 2px; }
.rt-actions { display: flex; gap: 6px; flex-shrink: 0; }
.btn { padding: 7px 12px; border: 1px solid var(--border-input, #cbd5e1); border-radius: var(--radius-sm); background: #fff; font: inherit; font-size: var(--text-sm); font-weight: 600; color: var(--text); cursor: pointer; }
.btn.primary { background: var(--g, var(--primary)); border-color: var(--g, var(--primary)); color: #fff; }
.btn.danger { color: #b91c1c; } .btn:disabled { opacity: .5; cursor: not-allowed; }
.rt-form { display: flex; flex-direction: column; gap: 14px; max-width: 560px; margin-top: var(--space-3); }
.rt-form label { display: flex; flex-direction: column; gap: 4px; font-size: var(--text-sm); font-weight: 600; color: var(--text-label); }
.rt-form input, .rt-form select { padding: 9px 10px; border: 1px solid var(--border-input, #cbd5e1); border-radius: var(--radius-sm); font: inherit; background: #fff; color: var(--text); }
.note { font-weight: 400; font-size: 12px; color: #64748b; }
.rt-preview { background: var(--bg-subtle); border-radius: var(--radius-sm); padding: 10px 14px; display: grid; gap: 4px; font-size: var(--text-sm); color: var(--text); }
.rt-preview span { display: inline-block; min-width: 150px; font-weight: 600; color: var(--text-label); }
.rt-buttons { display: flex; gap: 8px; }
@media (max-width: 640px) { .rt-row { flex-direction: column; align-items: stretch; } .rt-actions { flex-wrap: wrap; } }
</style>
