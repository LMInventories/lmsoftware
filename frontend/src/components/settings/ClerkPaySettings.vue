<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../services/api'

const loading = ref(true)
const error = ref('')
const msg = ref('')
const rules = ref([])
const people = ref([])
const clients = ref([])
const jobs = ref([])
const editing = ref(null)          // rule being edited or created (a copy), null when closed

const METHODS = {
  fixed:     'Flat amount per job',
  percent:   'Percentage of the job fee',
  fee_minus: 'Job fee minus an amount (office fee)',
}
const ROLES = { admin: 'Admins', manager: 'Managers', clerk: 'Clerks' }

function flash(t) { msg.value = t; setTimeout(() => { if (msg.value === t) msg.value = '' }, 3000) }
function fail(e) { error.value = e.response?.data?.error || 'That did not save.'; setTimeout(() => (error.value = ''), 6000) }

async function load() {
  loading.value = true
  try {
    const [t, c, r] = await Promise.all([api.getClerkTariff(), api.getClients(), api.getRateCard()])
    rules.value = t.data.rules
    people.value = t.data.people
    clients.value = c.data
    jobs.value = [...new Set(r.data.lines.map(l => l.job))]
  } catch (e) { fail(e) } finally { loading.value = false }
}
onMounted(load)

const personName = id => people.value.find(p => p.id === id)?.name || `User ${id}`
const clientName = id => { const c = clients.value.find(c => c.id === id); return c ? (c.company || c.name) : `Client ${id}` }

function who(r) {
  if (r.user_id) return personName(r.user_id)
  if (r.role) return ROLES[r.role] || r.role
  return 'Everyone'
}
function scope(r) {
  const bits = []
  if (r.client_id) bits.push(clientName(r.client_id))
  if (r.job) bits.push(r.job)
  if (r.min_beds != null || r.max_beds != null) {
    bits.push(r.min_beds === r.max_beds ? `${r.min_beds} bed`
      : `${r.min_beds ?? 0}${r.max_beds == null ? '+' : '–' + r.max_beds} beds`)
  }
  return bits.length ? bits.join(' · ') : 'All jobs'
}
function pays(r) {
  const n = Number(r.amount).toFixed(2).replace(/\.00$/, '')
  if (r.method === 'fixed') return `£${n} per job`
  if (r.method === 'percent') return `${n}% of the fee`
  return `Fee minus £${n}`
}

// Rules run most specific first, so the list reads the way they are applied.
const ordered = computed(() => [...rules.value].sort((a, b) => weight(b) - weight(a) || b.id - a.id))
function weight(r) {
  return (r.user_id ? 1000 : 0) + (r.role ? 500 : 0) + (r.client_id ? 100 : 0) + (r.job ? 40 : 0)
    + (r.min_beds != null || r.max_beds != null ? 20 : 0)
}

const BLANK = { who: 'all', user_id: null, role: null, client_id: null, job: '', min_beds: null, max_beds: null, method: 'fixed', amount: 0, note: '' }
function startNew() { editing.value = { ...BLANK } }
function startEdit(r) {
  editing.value = { ...r, who: r.user_id ? 'person' : r.role ? 'role' : 'all', job: r.job || '', note: r.note || '' }
}
async function save() {
  const e = editing.value
  const body = {
    user_id: e.who === 'person' ? e.user_id : null,
    role: e.who === 'role' ? e.role : null,
    client_id: e.client_id || null, job: e.job || null,
    min_beds: e.min_beds === '' ? null : e.min_beds, max_beds: e.max_beds === '' ? null : e.max_beds,
    method: e.method, amount: e.amount, note: e.note,
  }
  if (e.who === 'person' && !body.user_id) return fail({ response: { data: { error: 'Choose who this applies to.' } } })
  if (e.who === 'role' && !body.role) return fail({ response: { data: { error: 'Choose which role this applies to.' } } })
  try {
    if (e.id) await api.updateTariffRule(e.id, body); else await api.addTariffRule(body)
    editing.value = null
    await load()
    flash('Saved')
  } catch (err) { fail(err) }
}
async function remove(r) {
  if (!window.confirm(`Delete the rule "${who(r)}: ${scope(r)} → ${pays(r)}"?`)) return
  try { await api.deleteTariffRule(r.id); await load(); flash('Deleted') } catch (err) { fail(err) }
}
</script>

<template>
  <div class="cp">
    <h2>Clerk pay</h2>
    <p class="hint">
      What each clerk, manager or admin is paid for a job. Money owed on the Finance page is worked out from these rules.
      When more than one rule fits a job, the most specific wins: a named person, then a role, then a client, then a job type, then bedrooms.
      The starting rule matches the master sheet: the job fee less a £5 office fee, for everyone.
    </p>

    <div v-if="msg" class="msg ok" role="status">{{ msg }}</div>
    <div v-if="error" class="msg bad" role="alert">{{ error }}</div>
    <p v-if="loading">Loading…</p>

    <template v-else>
      <div class="tablewrap">
        <table class="rules">
          <thead><tr><th>Applies to</th><th>Jobs</th><th>Pays</th><th>Note</th><th></th></tr></thead>
          <tbody>
            <tr v-for="r in ordered" :key="r.id">
              <td><b>{{ who(r) }}</b></td>
              <td>{{ scope(r) }}</td>
              <td>{{ pays(r) }}</td>
              <td class="note">{{ r.note }}</td>
              <td class="act"><button class="link" @click="startEdit(r)">Edit</button><button class="link del" @click="remove(r)">Delete</button></td>
            </tr>
            <tr v-if="!ordered.length"><td colspan="5" class="empty">No rules. Clerks will show no pay until you add one.</td></tr>
          </tbody>
        </table>
      </div>
      <button class="btn" @click="startNew">Add a rule</button>

      <div v-if="editing" class="form" role="group" aria-label="Rule">
        <h3>{{ editing.id ? 'Edit rule' : 'New rule' }}</h3>
        <div class="grid">
          <label>Applies to
            <select v-model="editing.who">
              <option value="all">Everyone (blanket rule)</option>
              <option value="role">A role</option>
              <option value="person">One person</option>
            </select>
          </label>
          <label v-if="editing.who === 'role'">Role
            <select v-model="editing.role"><option :value="null" disabled>Choose…</option>
              <option v-for="(label, key) in ROLES" :key="key" :value="key">{{ label }}</option></select>
          </label>
          <label v-if="editing.who === 'person'">Person
            <select v-model="editing.user_id"><option :value="null" disabled>Choose…</option>
              <option v-for="p in people" :key="p.id" :value="p.id">{{ p.name }} ({{ p.role }})</option></select>
          </label>
          <label>Client
            <select v-model="editing.client_id"><option :value="null">Any client</option>
              <option v-for="c in clients" :key="c.id" :value="c.id">{{ c.company || c.name }}</option></select>
          </label>
          <label>Job type
            <select v-model="editing.job"><option value="">Any job</option>
              <option v-for="j in jobs" :key="j" :value="j">{{ j }}</option></select>
          </label>
          <label>Bedrooms from<input v-model.number="editing.min_beds" type="number" min="0" placeholder="any" /></label>
          <label>Bedrooms up to<input v-model.number="editing.max_beds" type="number" min="0" placeholder="any" /></label>
          <label>Pay by
            <select v-model="editing.method"><option v-for="(label, key) in METHODS" :key="key" :value="key">{{ label }}</option></select>
          </label>
          <label>{{ editing.method === 'percent' ? 'Percentage' : 'Amount (£)' }}
            <input v-model.number="editing.amount" type="number" min="0" step="0.01" />
          </label>
          <label class="wide">Note (optional)<input v-model="editing.note" /></label>
        </div>
        <button class="btn" @click="save">Save rule</button>
        <button class="btn ghost" @click="editing = null">Cancel</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
h2 { font-size: var(--text-lg); font-weight: 700; margin: 0 0 4px; color: var(--text); }
h3 { font-size: var(--text-base); font-weight: 600; margin: 0 0 var(--space-3); }
.hint { color: var(--text-muted); font-size: var(--text-sm); margin: 0 0 var(--space-4); max-width: 760px; }
.tablewrap { overflow-x: auto; margin-bottom: var(--space-3); }
.rules { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.rules th { text-align: left; padding: 8px 10px; background: var(--bg-subtle); font-size: var(--text-xs); text-transform: uppercase; letter-spacing: .04em; color: var(--text-label); }
.rules td { padding: 8px 10px; border-top: 1px solid var(--border-light); }
.rules .note { color: var(--text-muted); } .rules .empty { text-align: center; color: var(--text-muted); padding: 20px; }
.act { white-space: nowrap; text-align: right; }
.link { background: none; border: none; color: var(--primary); font: inherit; cursor: pointer; padding: 2px 6px; }
.link.del { color: var(--danger); }
.form { margin-top: var(--space-4); padding: var(--space-4); border: 1px solid var(--border); border-radius: var(--radius); background: var(--bg-subtle); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: var(--space-3); margin-bottom: var(--space-3); }
.grid .wide { grid-column: 1 / -1; }
label { display: flex; flex-direction: column; gap: 3px; font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
input, select { padding: 7px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; }
.btn { padding: 8px 16px; border: none; border-radius: var(--radius-sm); background: var(--primary); color: #fff; font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; margin-right: 8px; }
.btn:hover { background: var(--primary-hover); }
.btn.ghost { background: #fff; color: var(--text-label); border: 1px solid var(--border-input); }
.msg { padding: 8px 12px; border-radius: var(--radius-sm); margin-bottom: var(--space-3); font-size: var(--text-sm); }
.msg.ok { background: var(--success-soft); color: var(--success); } .msg.bad { background: var(--danger-soft); color: var(--danger); }
</style>
