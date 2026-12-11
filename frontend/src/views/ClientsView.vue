<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../services/api'
import { useAuthStore } from '../stores/auth'
import { useToast } from '../composables/useToast'
import { useConfirm } from '../composables/useConfirm'
import { BaseButton, BaseModal, ActionMenu } from '../components/ui'
import ClientPanel from '../components/client/ClientPanel.vue'

const auth = useAuthStore()
const toast = useToast()
const confirmDialog = useConfirm()

const clients = ref([])
const loading = ref(true)
const search = ref('')

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return clients.value
  return clients.value.filter(c =>
    [c.name, c.company, c.email].some(v => v?.toLowerCase().includes(q)))
})

function initials(c) {
  const name = c.company || c.name || ''
  return name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase() || '?'
}
function firstEmail(c) { return c.email?.split(',')[0]?.trim() || '' }

// silent: refresh after a save without blanking the list.
async function fetchClients({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    clients.value = (await api.getClients()).data
  } catch {
    toast.error('Failed to load clients — check your connection and try again')
  } finally {
    if (!silent) loading.value = false
  }
}

// ── Panel (view + edit in one) ───────────────────────────────────────────
const panelOpen = ref(false)
const panelId = ref(null)
function openClient(c) { panelId.value = c.id; panelOpen.value = true }
function onUpdated(c) {
  const i = clients.value.findIndex(x => x.id === c.id)
  if (i !== -1) clients.value[i] = { ...clients.value[i], ...c }
}

// ── Add ──────────────────────────────────────────────────────────────────
const addOpen = ref(false)
const addForm = ref({})
const adding = ref(false)
function openAdd() {
  addForm.value = { name: '', company: '', email: '', phone: '' }
  addOpen.value = true
}
async function createClient() {
  if (!addForm.value.name.trim()) { toast.warning('A client needs a name'); return }
  adding.value = true
  try {
    const res = await api.createClient({ ...addForm.value, name: addForm.value.name.trim(), primary_color: '#1E3A8A' })
    clients.value.push(res.data)
    addOpen.value = false
    toast.success('Client added — add their logo and colour here')
    openClient(res.data)
  } catch {
    toast.error('Failed to add client')
  } finally {
    adding.value = false
  }
}

// ── Delete ───────────────────────────────────────────────────────────────
async function deleteClient(c) {
  const ok = await confirmDialog.ask(
    `Delete ${c.name}? This also removes all their properties and inspections.`,
    { title: 'Delete client', confirmText: 'Delete', danger: true })
  if (!ok) return
  try {
    await api.deleteClient(c.id)
    clients.value = clients.value.filter(x => x.id !== c.id)
    if (panelId.value === c.id) panelOpen.value = false
    toast.success('Client deleted')
  } catch {
    toast.error('Failed to delete client')
  }
}

function menuFor(c) {
  return [
    { label: 'Open', icon: '✏️', onClick: () => openClient(c) },
    { divider: true },
    { label: 'Delete client', icon: '🗑', danger: true, onClick: () => deleteClient(c) },
  ]
}

onMounted(fetchClients)
</script>

<template>
  <div class="cv">
    <header class="cv-head">
      <div>
        <h1>Clients</h1>
        <p class="cv-count">{{ search ? `${filtered.length} of ${clients.length}` : clients.length }} {{ clients.length === 1 ? 'client' : 'clients' }}</p>
      </div>
      <BaseButton v-if="auth.isAdmin || auth.isManager" variant="primary" class="cv-add" @click="openAdd">+ Add client</BaseButton>
    </header>

    <div class="cv-search">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
      <input v-model="search" type="search" placeholder="Search name, company or email" aria-label="Search clients" />
    </div>

    <div v-if="loading" class="cv-grid">
      <div v-for="n in 6" :key="n" class="cv-card cv-skel"><i></i><i></i></div>
    </div>

    <div v-else-if="!filtered.length" class="cv-empty">
      <template v-if="search">No clients match “{{ search }}”.</template>
      <template v-else>No clients yet.</template>
    </div>

    <div v-else class="cv-grid">
      <article
        v-for="c in filtered" :key="c.id" class="cv-card" tabindex="0" role="button"
        :style="{ '--brand': c.primary_color || '#1E3A8A' }"
        @click="openClient(c)" @keydown.enter="openClient(c)"
      >
        <div class="cv-avatar">
          <img v-if="c.logo" :src="c.logo" alt="" loading="lazy" />
          <span v-else>{{ initials(c) }}</span>
        </div>
        <div class="cv-info">
          <h3>{{ c.name }}</h3>
          <p v-if="c.company && c.company !== c.name" class="cv-company">{{ c.company }}</p>
          <p v-if="firstEmail(c)" class="cv-line">{{ firstEmail(c) }}<span v-if="c.email.includes(',')" class="cv-more"> +{{ c.email.split(',').length - 1 }}</span></p>
          <p v-if="c.phone" class="cv-line">{{ c.phone }}</p>
        </div>
        <div class="cv-menu" @click.stop @keydown.enter.stop><ActionMenu :items="menuFor(c)" size="sm" /></div>
      </article>
    </div>

    <button v-if="auth.isAdmin || auth.isManager" type="button" class="cv-fab" aria-label="Add client" @click="openAdd">+</button>

    <ClientPanel v-model="panelOpen" :client-id="panelId" @updated="onUpdated" @delete="deleteClient" />

    <BaseModal v-model="addOpen" title="Add client" size="sm">
      <form class="cv-form" @submit.prevent="createClient">
        <label><span>Name</span><input v-model="addForm.name" type="text" required placeholder="e.g. Yellands Estates" /></label>
        <label><span>Company <small>optional</small></span><input v-model="addForm.company" type="text" /></label>
        <label><span>Email(s) for reports</span><input v-model="addForm.email" type="text" placeholder="one@example.com, two@example.com" /></label>
        <label><span>Phone <small>optional</small></span><input v-model="addForm.phone" type="tel" /></label>
        <button type="submit" hidden></button>
      </form>
      <template #footer>
        <BaseButton variant="ghost" @click="addOpen = false">Cancel</BaseButton>
        <BaseButton variant="primary" :loading="adding" @click="createClient">Add client</BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.cv { max-width: 1400px; }
.cv-head { display: flex; justify-content: space-between; align-items: flex-end; gap: var(--space-3); margin-bottom: var(--space-4); }
.cv-head h1 { font-size: 21px; font-weight: 700; color: var(--text); margin: 0; }
.cv-count { font-size: var(--text-xs); color: var(--text-muted); margin: 2px 0 0; }

.cv-search { max-width: 420px; display: flex; align-items: center; gap: 8px; padding: 0 10px; margin-bottom: var(--space-4); background: #fff; border: 1px solid var(--border); border-radius: var(--radius-sm); color: var(--text-muted); }
.cv-search:focus-within { border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.cv-search input { flex: 1; border: none; outline: none; padding: 8px 0; font: inherit; font-size: var(--text-sm); color: var(--text); background: none; min-width: 0; }

.cv-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--space-3); }
.cv-card { position: relative; display: flex; gap: var(--space-3); padding: 14px 40px 14px 14px; background: #fff; border: 1px solid var(--border-light); border-left: 3px solid var(--brand); border-radius: var(--radius-lg); cursor: pointer; transition: box-shadow .15s; min-width: 0; }
.cv-card:hover { box-shadow: var(--shadow); }
.cv-card:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.cv-avatar { width: 40px; height: 40px; border-radius: var(--radius); background: var(--brand); display: flex; align-items: center; justify-content: center; overflow: hidden; flex-shrink: 0; color: #fff; font-size: 13px; font-weight: 700; }
.cv-avatar img { width: 100%; height: 100%; object-fit: contain; background: #fff; padding: 3px; }
.cv-info { min-width: 0; }
.cv-info h3 { margin: 0; font-size: var(--text-sm); font-weight: 700; color: var(--text); }
.cv-company { margin: 1px 0 0; font-size: var(--text-xs); color: var(--text-muted); }
.cv-line { margin: 4px 0 0; font-size: var(--text-xs); color: var(--text-label); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cv-more { color: var(--text-muted); }
.cv-menu { position: absolute; top: 8px; right: 8px; }

.cv-skel { cursor: default; flex-direction: column; border-left-color: var(--border-light); }
.cv-skel i { display: block; height: 10px; border-radius: 5px; background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%); background-size: 800px 100%; animation: cv-shimmer 1.4s infinite linear; }
.cv-skel i:first-child { width: 55%; } .cv-skel i:last-child { width: 80%; }
@keyframes cv-shimmer { from { background-position: -400px 0; } to { background-position: 400px 0; } }

.cv-empty { text-align: center; padding: 60px 20px; color: var(--text-muted); font-size: var(--text-sm); }

.cv-form { display: flex; flex-direction: column; gap: var(--space-3); }
.cv-form label { display: flex; flex-direction: column; gap: 4px; }
.cv-form span { font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
.cv-form small { font-weight: 400; color: var(--text-muted); }
.cv-form input { padding: 8px 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); color: var(--text); }
.cv-form input:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }

.cv-fab { display: none; }

@media (max-width: 768px) {
  .cv-add { display: none; }
  .cv-search { max-width: none; }
  .cv-grid { grid-template-columns: 1fr; gap: var(--space-2); }
  .cv-fab {
    display: flex; align-items: center; justify-content: center;
    position: fixed; right: 18px; bottom: 76px; z-index: 150;
    width: 52px; height: 52px; border: none; border-radius: 50%;
    background: var(--primary); color: #fff; font-size: 26px; line-height: 1;
    box-shadow: 0 4px 14px rgba(99, 102, 241, .4); cursor: pointer;
  }
}
</style>
