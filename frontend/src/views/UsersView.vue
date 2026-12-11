<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../services/api'
import { useToast } from '../composables/useToast'
import { useConfirm } from '../composables/useConfirm'
import { useAuthStore } from '../stores/auth'
import { BaseButton, BaseModal, ActionMenu } from '../components/ui'

const auth = useAuthStore()
const toast = useToast()
const confirmDialog = useConfirm()

const users = ref([])
const loading = ref(true)

const ROLES = [
  { value: 'admin', label: 'Admin', color: '#dc2626' },
  { value: 'manager', label: 'Manager', color: '#ea580c' },
  { value: 'clerk', label: 'Clerk', color: '#2563eb' },
  { value: 'typist', label: 'Typist', color: '#7c3aed' },
]
const roleInfo = r => ROLES.find(x => x.value === r) || { label: r, color: '#64748b' }
const ROLE_ORDER = { admin: 1, manager: 2, clerk: 3, typist: 4 }

const MODE_OPTIONS = [
  { value: null, label: 'None (manual only)' },
  { value: 'ai_instant', label: 'AI Instant' },
  { value: 'ai_room', label: 'AI by Room' },
  { value: 'human', label: 'Human typist' },
]
const MODE_HINTS = {
  ai_instant: 'Mic next to each item; fills fields straight away.',
  ai_room: 'Records the whole room; AI fills every item at once.',
  human: 'Audio syncs to the server and the typist is emailed to type the report.',
}
const modeLabel = m => MODE_OPTIONS.find(o => o.value === m)?.label

const search = ref('')
const roleFilter = ref('')
const filtered = computed(() => {
  const s = search.value.toLowerCase().trim()
  return users.value
    .filter(u => !s || u.name.toLowerCase().includes(s) || u.email.toLowerCase().includes(s))
    .filter(u => !roleFilter.value || u.role === roleFilter.value)
    .sort((a, b) => (ROLE_ORDER[a.role] ?? 9) - (ROLE_ORDER[b.role] ?? 9) || a.name.localeCompare(b.name))
})

const initials = n => n.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase()
const since = d => d ? new Date(d).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' }) : ''

// silent: refresh after a save without blanking the list.
async function fetchUsers({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    users.value = (await api.getUsers()).data
  } catch {
    toast.error('Failed to load users')
  } finally {
    if (!silent) loading.value = false
  }
}

// ── Add / edit ────────────────────────────────────────────────────────────
const formOpen = ref(false)
const editing = ref(null)
const form = ref({})
const saving = ref(false)

function openNew() {
  editing.value = null
  form.value = { name: '', email: '', phone: '', password: '', role: 'clerk', color: '#6366f1', typist_mode: null }
  formOpen.value = true
}
function openEdit(u) {
  editing.value = u
  form.value = {
    name: u.name, email: u.email, phone: u.phone || '', password: '',
    role: u.role, color: u.color || '#6366f1', typist_mode: u.typist_mode || null,
  }
  formOpen.value = true
}

async function submit() {
  if (!editing.value && !form.value.password) { toast.warning('A new user needs a password'); return }
  saving.value = true
  try {
    if (editing.value) {
      await api.updateUser(editing.value.id, form.value)
      toast.success('User updated')
    } else {
      await api.createUser(form.value)
      toast.success('User added')
    }
    formOpen.value = false
    fetchUsers({ silent: true })
  } catch (error) {
    toast.error(error.response?.data?.error || 'Failed to save user')
  } finally {
    saving.value = false
  }
}

async function deleteUser(u) {
  const ok = await confirmDialog.ask(`Delete ${u.name}? They won't be able to log in.`, { title: 'Delete user', confirmText: 'Delete', danger: true })
  if (!ok) return
  try {
    await api.deleteUser(u.id)
    users.value = users.value.filter(x => x.id !== u.id)
    toast.success('User deleted')
  } catch {
    toast.error('Failed to delete user')
  }
}

function menuFor(u) {
  return [
    { label: 'Edit', icon: '✏️', onClick: () => openEdit(u) },
    { divider: true },
    { label: 'Delete user', icon: '🗑', danger: true, onClick: () => deleteUser(u), hidden: u.id === auth.user?.id },
  ]
}

onMounted(fetchUsers)
</script>

<template>
  <div class="uv">
    <header class="uv-head">
      <div>
        <h1>Users</h1>
        <p class="uv-count">{{ filtered.length === users.length ? users.length : `${filtered.length} of ${users.length}` }} {{ users.length === 1 ? 'user' : 'users' }}</p>
      </div>
      <BaseButton variant="primary" class="uv-add" @click="openNew">+ Add user</BaseButton>
    </header>

    <div class="uv-bar">
      <div class="uv-search">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <input v-model="search" type="search" placeholder="Search name or email" aria-label="Search users" />
      </div>
      <div class="uv-roles" role="group" aria-label="Filter by role">
        <button type="button" :class="{ on: !roleFilter }" @click="roleFilter = ''">All</button>
        <button v-for="r in ROLES" :key="r.value" type="button" :class="{ on: roleFilter === r.value }" @click="roleFilter = roleFilter === r.value ? '' : r.value">{{ r.label }}s</button>
      </div>
    </div>

    <div v-if="loading" class="uv-grid">
      <div v-for="n in 6" :key="n" class="uv-card uv-skel"><i></i><i></i></div>
    </div>

    <div v-else-if="!filtered.length" class="uv-empty">{{ users.length ? 'No users match.' : 'No users yet.' }}</div>

    <div v-else class="uv-grid">
      <article
        v-for="u in filtered" :key="u.id" class="uv-card" tabindex="0" role="button"
        @click="openEdit(u)" @keydown.enter="openEdit(u)"
      >
        <div class="uv-avatar" :style="{ background: u.color || roleInfo(u.role).color }">{{ initials(u.name) }}</div>
        <div class="uv-info">
          <h3>{{ u.name }}</h3>
          <p class="uv-email">{{ u.email }}</p>
          <div class="uv-tags">
            <span class="uv-role" :style="{ color: roleInfo(u.role).color, borderColor: roleInfo(u.role).color }">{{ roleInfo(u.role).label }}</span>
            <span v-if="u.role === 'clerk' && u.typist_mode" class="uv-mode">{{ modeLabel(u.typist_mode) }}</span>
            <span v-if="u.created_at" class="uv-since">since {{ since(u.created_at) }}</span>
          </div>
        </div>
        <div class="uv-menu" @click.stop @keydown.enter.stop><ActionMenu :items="menuFor(u)" size="sm" /></div>
      </article>
    </div>

    <button type="button" class="uv-fab" aria-label="Add user" @click="openNew">+</button>

    <BaseModal v-model="formOpen" :title="editing ? `Edit ${editing.name}` : 'Add user'" size="sm">
      <form class="uv-form" @submit.prevent="submit">
        <label><span>Name</span><input v-model="form.name" type="text" required /></label>
        <label><span>Email</span><input v-model="form.email" type="email" required /></label>
        <label><span>Phone <small>optional</small></span><input v-model="form.phone" type="tel" /></label>
        <div class="uv-row">
          <label>
            <span>Role</span>
            <select v-model="form.role"><option v-for="r in ROLES" :key="r.value" :value="r.value">{{ r.label }}</option></select>
          </label>
          <label>
            <span>Calendar colour</span>
            <span class="uv-color"><input v-model="form.color" type="color" /><code>{{ form.color }}</code></span>
          </label>
        </div>
        <label v-if="form.role === 'clerk'">
          <span>Report mode</span>
          <select v-model="form.typist_mode"><option v-for="o in MODE_OPTIONS" :key="String(o.value)" :value="o.value">{{ o.label }}</option></select>
          <small class="uv-hint">{{ MODE_HINTS[form.typist_mode] || 'The clerk fills in the report by hand. Each inspection can still choose its own mode.' }}</small>
        </label>
        <label>
          <span>{{ editing ? 'New password' : 'Password' }} <small v-if="editing">leave blank to keep the current one</small></span>
          <input v-model="form.password" type="password" :required="!editing" autocomplete="new-password" />
        </label>
        <button type="submit" hidden></button>
      </form>
      <template #footer>
        <BaseButton variant="ghost" @click="formOpen = false">Cancel</BaseButton>
        <BaseButton variant="primary" :loading="saving" @click="submit">{{ editing ? 'Save' : 'Add user' }}</BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.uv { max-width: 1400px; }
.uv-head { display: flex; justify-content: space-between; align-items: flex-end; gap: var(--space-3); margin-bottom: var(--space-4); }
.uv-head h1 { font-size: 21px; font-weight: 700; color: var(--text); margin: 0; }
.uv-count { font-size: var(--text-xs); color: var(--text-muted); margin: 2px 0 0; }

.uv-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin-bottom: var(--space-4); }
.uv-search { flex: 1 1 240px; max-width: 360px; display: flex; align-items: center; gap: 8px; padding: 0 10px; background: #fff; border: 1px solid var(--border); border-radius: var(--radius-sm); color: var(--text-muted); }
.uv-search:focus-within { border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.uv-search input { flex: 1; border: none; outline: none; padding: 8px 0; font: inherit; font-size: var(--text-sm); color: var(--text); background: none; min-width: 0; }
.uv-roles { display: flex; flex-wrap: wrap; gap: 4px; }
.uv-roles button { border: 1px solid var(--border); background: #fff; border-radius: 999px; padding: 5px 12px; font: inherit; font-size: var(--text-xs); font-weight: 600; color: var(--text-label); cursor: pointer; }
.uv-roles button.on { background: var(--primary-soft); border-color: var(--primary); color: var(--primary); }

.uv-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--space-3); }
.uv-card { position: relative; display: flex; gap: var(--space-3); padding: 14px 40px 14px 14px; background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-lg); cursor: pointer; transition: box-shadow .15s; min-width: 0; }
.uv-card:hover { box-shadow: var(--shadow); }
.uv-card:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.uv-avatar { width: 40px; height: 40px; border-radius: 50%; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 13px; font-weight: 700; flex-shrink: 0; }
.uv-info { min-width: 0; }
.uv-info h3 { margin: 0; font-size: var(--text-sm); font-weight: 700; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.uv-email { margin: 1px 0 0; font-size: var(--text-xs); color: var(--text-label); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.uv-tags { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: 6px; }
.uv-role { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; padding: 1px 7px; border: 1px solid; border-radius: 999px; }
.uv-mode { font-size: 10px; font-weight: 600; padding: 2px 7px; border-radius: 999px; background: var(--primary-soft); color: var(--primary); }
.uv-since { font-size: 10px; color: var(--text-muted); }
.uv-menu { position: absolute; top: 8px; right: 8px; }

.uv-skel { cursor: default; flex-direction: column; }
.uv-skel i { display: block; height: 10px; border-radius: 5px; background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%); background-size: 800px 100%; animation: uv-shimmer 1.4s infinite linear; }
.uv-skel i:first-child { width: 50%; } .uv-skel i:last-child { width: 75%; }
@keyframes uv-shimmer { from { background-position: -400px 0; } to { background-position: 400px 0; } }
.uv-empty { text-align: center; padding: 60px 20px; color: var(--text-muted); font-size: var(--text-sm); }

.uv-form { display: flex; flex-direction: column; gap: var(--space-3); }
.uv-form label { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.uv-form label > span:first-child { font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
.uv-form small { font-weight: 400; color: var(--text-muted); }
.uv-form input:not([type=color]), .uv-form select { padding: 8px 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); color: var(--text); background: #fff; width: 100%; }
.uv-form input:focus, .uv-form select:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.uv-row { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-3); }
.uv-color { display: flex; align-items: center; gap: 8px; }
.uv-color input { width: 40px; height: 36px; padding: 2px; border: 1px solid var(--border); border-radius: var(--radius-sm); cursor: pointer; background: #fff; }
.uv-color code { font-size: var(--text-xs); color: var(--text-muted); }
.uv-hint { font-size: var(--text-xs); line-height: 1.45; }

.uv-fab { display: none; }

@media (max-width: 768px) {
  .uv-add { display: none; }
  .uv-search { max-width: none; flex-basis: 100%; }
  .uv-grid { grid-template-columns: 1fr; gap: var(--space-2); }
  .uv-fab {
    display: flex; align-items: center; justify-content: center;
    position: fixed; right: 18px; bottom: 76px; z-index: 150;
    width: 52px; height: 52px; border: none; border-radius: 50%;
    background: var(--primary); color: #fff; font-size: 26px; line-height: 1;
    box-shadow: 0 4px 14px rgba(99, 102, 241, .4); cursor: pointer;
  }
}
</style>
