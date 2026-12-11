<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import api from '../services/api'
import { useToast } from '../composables/useToast'
import { useConfirm } from '../composables/useConfirm'
import { useAuthStore } from '../stores/auth'
import { usePersistedFilters } from '../composables/usePersistedFilters'
import { BaseButton, ActionMenu } from '../components/ui'
import PropertyFormModal from '../components/property/PropertyFormModal.vue'

const toast = useToast()
const confirmDialog = useConfirm()
const router = useRouter()
const auth = useAuthStore()

const properties = ref([])
const clients = ref([])
const loading = ref(false)

const canAdd = computed(() => auth.isAdmin || auth.isManager || auth.isClient)
const canDelete = computed(() => auth.isAdmin || auth.isManager)

const view = ref(localStorage.getItem('properties_view') === 'list' ? 'list' : 'grid')
function setView(v) { view.value = v; localStorage.setItem('properties_view', v) }

const filters = usePersistedFilters('properties', { client_id: null, postcode: '' })
const hasFilters = computed(() => !!(filters.value.client_id || filters.value.postcode))
function clearFilters() { filters.value = { client_id: null, postcode: '' } }

// silent: refresh after a save without blanking the list.
async function fetchProperties({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    properties.value = (await api.getProperties()).data
  } catch {
    toast.error('Failed to load properties')
  } finally {
    if (!silent) loading.value = false
  }
}

async function fetchClients() {
  if (auth.isClient) return
  try { clients.value = (await api.getClients()).data }
  catch (e) { console.error(e) }
}

const filtered = computed(() => {
  let r = properties.value
  if (filters.value.client_id) r = r.filter(p => p.client_id === filters.value.client_id)
  if (filters.value.postcode) {
    const s = filters.value.postcode.toLowerCase()
    r = r.filter(p => p.address?.toLowerCase().includes(s))
  }
  return r
})

function postcodeOf(address) {
  const m = address?.match(/[A-Z]{1,2}[0-9][0-9A-Z]?\s?[0-9][A-Z]{2}/i)
  return m ? m[0].toUpperCase() : ''
}
function specs(p) {
  return [p.bedrooms != null && `${p.bedrooms} bed`, p.bathrooms != null && `${p.bathrooms} bath`].filter(Boolean).join(' · ')
}

// ── Add / edit ──────────────────────────────────────────────────────────────
const showForm = ref(false)
const editing = ref(null)
function openAdd() { editing.value = null; showForm.value = true }
function openEdit(p) { editing.value = p; showForm.value = true }

function onSaved(saved, { addInspection }) {
  if (addInspection) {
    router.push({
      path: '/inspections',
      query: { autoOpen: '1', clientId: String(saved.client_id), propertyId: String(saved.id) },
    })
    return
  }
  // Update in place so the list doesn't jump; the list item lacks nested
  // inspections, so keep only the fields the cards show.
  const i = properties.value.findIndex(p => p.id === saved.id)
  if (i === -1) fetchProperties({ silent: true })
  else properties.value[i] = { ...properties.value[i], ...pick(saved) }
}
function pick(p) {
  const { inspections, ...rest } = p
  return rest
}

async function deleteProperty(p) {
  const ok = await confirmDialog.ask(`Delete ${p.address}? Its inspections go with it.`, { title: 'Delete property', confirmText: 'Delete', danger: true })
  if (!ok) return
  try {
    await api.deleteProperty(p.id)
    properties.value = properties.value.filter(x => x.id !== p.id)
    toast.success('Property deleted')
  } catch {
    toast.error('Failed to delete property')
  }
}

function open(p) { router.push(`/properties/${p.id}`) }
function mapUrl(p) { return 'https://www.google.com/maps/search/' + encodeURIComponent(p.address) }

function menuFor(p) {
  return [
    { label: 'Open on map', icon: '📍', onClick: () => window.open(mapUrl(p), '_blank', 'noopener') },
    { label: 'Edit details', icon: '✏️', onClick: () => openEdit(p), hidden: !canAdd.value },
    { divider: true },
    { label: 'Delete property', icon: '🗑', danger: true, onClick: () => deleteProperty(p), hidden: !canDelete.value },
  ]
}

onMounted(() => { fetchProperties(); fetchClients() })
</script>

<template>
  <div class="pv">
    <header class="pv-head">
      <div>
        <h1>Properties</h1>
        <p class="pv-count">
          {{ hasFilters ? `${filtered.length} of ${properties.length}` : properties.length }}
          {{ properties.length === 1 ? 'property' : 'properties' }}
        </p>
      </div>
      <BaseButton v-if="canAdd" variant="primary" class="pv-add" @click="openAdd">+ Add property</BaseButton>
    </header>

    <div class="pv-bar">
      <div class="pv-search">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <input v-model="filters.postcode" type="search" placeholder="Search address or postcode" aria-label="Search properties" />
      </div>
      <select v-if="!auth.isClient" v-model="filters.client_id" class="pv-select" aria-label="Filter by client">
        <option :value="null">All clients</option>
        <option v-for="c in clients" :key="c.id" :value="c.id">{{ c.name }}</option>
      </select>
      <button v-if="hasFilters" type="button" class="pv-clear" @click="clearFilters">Clear</button>
      <div class="pv-toggle" role="group" aria-label="Layout">
        <button type="button" :class="{ on: view === 'grid' }" :aria-pressed="view === 'grid'" title="Cards" @click="setView('grid')">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
        </button>
        <button type="button" :class="{ on: view === 'list' }" :aria-pressed="view === 'list'" title="List" @click="setView('list')">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>
        </button>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="pv-grid">
      <div v-for="n in 8" :key="n" class="pv-card pv-skel"><div class="pv-photo"></div><div class="pv-body"><i></i><i></i><i></i></div></div>
    </div>

    <div v-else-if="!filtered.length" class="pv-empty">
      <template v-if="hasFilters">No properties match. <button type="button" class="pv-link" @click="clearFilters">Clear filters</button></template>
      <template v-else>No properties yet.<template v-if="canAdd"> <button type="button" class="pv-link" @click="openAdd">Add the first one</button></template></template>
    </div>

    <!-- Cards -->
    <div v-else-if="view === 'grid'" class="pv-grid">
      <article
        v-for="p in filtered" :key="p.id" class="pv-card" tabindex="0" role="link"
        :aria-label="p.address" @click="open(p)" @keydown.enter="open(p)"
      >
        <div class="pv-photo">
          <img v-if="p.overview_photo" :src="p.overview_photo" alt="" loading="lazy" />
          <svg v-else width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>
        </div>
        <div class="pv-body">
          <div class="pv-pc">{{ postcodeOf(p.address) }}</div>
          <h3 class="pv-addr">{{ p.address }}</h3>
          <div class="pv-meta">
            <span v-if="p.client_name" class="pv-client">{{ p.client_name }}</span>
            <span v-if="specs(p)">{{ specs(p) }}</span>
          </div>
        </div>
        <div class="pv-menu" @click.stop @keydown.enter.stop><ActionMenu :items="menuFor(p)" size="sm" /></div>
      </article>
    </div>

    <!-- List -->
    <div v-else class="pv-list">
      <div
        v-for="p in filtered" :key="p.id" class="pv-row" tabindex="0" role="link"
        :aria-label="p.address" @click="open(p)" @keydown.enter="open(p)"
      >
        <span class="pv-row-pc">{{ postcodeOf(p.address) }}</span>
        <span class="pv-row-addr">{{ p.address }}</span>
        <span class="pv-row-client">{{ p.client_name }}</span>
        <span class="pv-row-specs">{{ specs(p) }}</span>
        <span class="pv-row-menu" @click.stop @keydown.enter.stop><ActionMenu :items="menuFor(p)" size="sm" /></span>
      </div>
    </div>

    <button v-if="canAdd" type="button" class="pv-fab" aria-label="Add property" @click="openAdd">+</button>

    <PropertyFormModal v-model="showForm" :property="editing" :clients="clients" @saved="onSaved" />
  </div>
</template>

<style scoped>
.pv { max-width: 1400px; }
.pv-head { display: flex; justify-content: space-between; align-items: flex-end; gap: var(--space-3); margin-bottom: var(--space-4); }
.pv-head h1 { font-size: 21px; font-weight: 700; color: var(--text); margin: 0; }
.pv-count { font-size: var(--text-xs); color: var(--text-muted); margin: 2px 0 0; }

.pv-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); margin-bottom: var(--space-4); }
.pv-search { flex: 1 1 260px; max-width: 420px; display: flex; align-items: center; gap: 8px; padding: 0 10px; background: #fff; border: 1px solid var(--border); border-radius: var(--radius-sm); color: var(--text-muted); }
.pv-search:focus-within { border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-ring); }
.pv-search input { flex: 1; border: none; outline: none; padding: 8px 0; font: inherit; font-size: var(--text-sm); color: var(--text); background: none; min-width: 0; }
.pv-select { padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; color: var(--text); max-width: 220px; }
.pv-clear { border: none; background: none; color: var(--primary); font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; padding: 6px; }
.pv-toggle { margin-left: auto; display: flex; border: 1px solid var(--border); border-radius: var(--radius-sm); overflow: hidden; background: #fff; }
.pv-toggle button { border: none; background: none; padding: 7px 10px; color: var(--text-muted); cursor: pointer; display: flex; }
.pv-toggle button.on { background: var(--primary-soft); color: var(--primary); }

/* Cards */
.pv-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-3); }
.pv-card { position: relative; display: flex; flex-direction: column; background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-lg); overflow: hidden; cursor: pointer; transition: box-shadow .15s, border-color .15s; }
.pv-card:hover { box-shadow: var(--shadow); border-color: var(--border); }
.pv-card:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.pv-photo { height: 120px; display: flex; align-items: center; justify-content: center; background: linear-gradient(135deg, #e0e7ff, #ede9fe); color: #a5b4fc; }
.pv-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pv-body { padding: 10px 12px 12px; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.pv-pc { font-size: 10px; font-weight: 700; letter-spacing: .05em; color: var(--text-muted); min-height: 13px; }
.pv-addr { font-size: var(--text-sm); font-weight: 600; color: var(--text); line-height: 1.35; margin: 0; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.pv-meta { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: var(--text-xs); color: var(--text-muted); margin-top: 4px; }
.pv-client { color: var(--primary); font-weight: 600; }
.pv-menu { position: absolute; top: 8px; right: 8px; }
.pv-menu :deep(.ui-am__trigger) { background: rgba(255, 255, 255, .92); box-shadow: var(--shadow-sm); }

/* Skeleton */
.pv-skel { cursor: default; }
.pv-skel .pv-photo, .pv-skel i { background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%); background-size: 800px 100%; animation: pv-shimmer 1.4s infinite linear; }
.pv-skel i { display: block; height: 10px; border-radius: 5px; margin: 4px 0; }
.pv-skel i:nth-child(1) { width: 35%; } .pv-skel i:nth-child(2) { width: 90%; } .pv-skel i:nth-child(3) { width: 55%; }
@keyframes pv-shimmer { from { background-position: -400px 0; } to { background-position: 400px 0; } }

/* List */
.pv-list { background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-lg); overflow: hidden; }
.pv-row { display: grid; grid-template-columns: 90px minmax(0, 1fr) minmax(0, 200px) 110px 36px; align-items: center; gap: var(--space-3); padding: 8px 12px 8px 16px; border-bottom: 1px solid var(--border-light); cursor: pointer; font-size: var(--text-sm); }
.pv-row:last-child { border-bottom: none; }
.pv-row:hover { background: var(--bg-subtle); }
.pv-row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
.pv-row-pc { font-size: var(--text-xs); font-weight: 700; color: var(--text-muted); }
.pv-row-addr { color: var(--text); font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pv-row-client { color: var(--primary); font-weight: 600; font-size: var(--text-xs); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pv-row-specs { color: var(--text-muted); font-size: var(--text-xs); }

.pv-empty { text-align: center; padding: 60px 20px; color: var(--text-muted); font-size: var(--text-sm); }
.pv-link { border: none; background: none; padding: 0; font: inherit; color: var(--primary); font-weight: 600; cursor: pointer; text-decoration: underline; }

.pv-fab { display: none; }

@media (max-width: 768px) {
  .pv-add { display: none; }
  .pv-search { max-width: none; flex-basis: 100%; }
  .pv-select { flex: 1; max-width: none; }
  .pv-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
  .pv-photo { height: 96px; }
  .pv-row { grid-template-columns: minmax(0, 1fr) 36px; row-gap: 2px; }
  .pv-row-pc { grid-column: 1; grid-row: 1; }
  .pv-row-addr { grid-column: 1; grid-row: 2; white-space: normal; }
  .pv-row-client, .pv-row-specs { display: none; }
  .pv-row-menu { grid-column: 2; grid-row: 1 / span 2; }
  .pv-fab {
    display: flex; align-items: center; justify-content: center;
    position: fixed; right: 18px; bottom: 76px; z-index: 150;
    width: 52px; height: 52px; border: none; border-radius: 50%;
    background: var(--primary); color: #fff; font-size: 26px; line-height: 1;
    box-shadow: 0 4px 14px rgba(99, 102, 241, .4); cursor: pointer;
  }
}
</style>
