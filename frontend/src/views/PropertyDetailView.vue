<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter, RouterLink } from 'vue-router'
import { useToast } from '../composables/useToast'
import { useAuthStore } from '../stores/auth'
import api from '../services/api'
import { imageFileToDataUrl } from '../utils/image'
import { BaseCard, BaseButton, BaseModal, InlineField, StatusBadge } from '../components/ui'
import PropertyFormModal from '../components/property/PropertyFormModal.vue'
import { formatUKDate, typeLabel } from '../components/inspection/format'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const auth = useAuthStore()

const property = ref(null)
const loading = ref(true)

// Same rule as the server: admins, managers, and the property's own client.
const canEdit = computed(() =>
  auth.isAdmin || auth.isManager || (auth.isClient && property.value?.client_id === auth.user?.client_id))

async function fetchProperty() {
  loading.value = true
  try {
    property.value = (await api.getProperty(route.params.id)).data
  } catch {
    toast.error('Failed to load property')
    router.push('/properties')
  } finally {
    loading.value = false
  }
}

// One field at a time, applied from the server's reply — no reload.
async function saveField(field, value) {
  try {
    property.value = (await api.updateProperty(property.value.id, { [field]: value })).data
  } catch (e) {
    toast.error('Failed to save')
    throw e
  }
}

const ROOM_OPTIONS = [{ value: null, label: '—' }, ...Array.from({ length: 10 }, (_, n) => ({ value: n, label: String(n) }))]
const METERS = [
  ['meter_electricity', 'Electricity', 'e.g. Under stairs cupboard'],
  ['meter_gas', 'Gas', 'e.g. External box, front wall'],
  ['meter_heat', 'Heat', 'e.g. Boiler cupboard'],
  ['meter_water', 'Water', 'e.g. Under kitchen sink'],
]

// ── Address (modal: it has the lookup) ─────────────────────────────────────
const showAddress = ref(false)

// ── Cover photo ────────────────────────────────────────────────────────────
const showPhoto = ref(false)
const photoDraft = ref(null)
const photoSaving = ref(false)
function openPhoto() { photoDraft.value = property.value.overview_photo || null; showPhoto.value = true }
async function onPhotoFile(e) {
  const file = e.target.files[0]
  e.target.value = ''
  if (!file) return
  if (file.size > 30 * 1024 * 1024) { toast.error('Photo must be under 30MB'); return }
  try { photoDraft.value = await imageFileToDataUrl(file) }
  catch { toast.error('Could not read that photo') }
}
async function savePhoto() {
  photoSaving.value = true
  try {
    await saveField('overview_photo', photoDraft.value)
    toast.success(photoDraft.value ? 'Photo saved' : 'Photo removed')
    showPhoto.value = false
  } catch { /* toast shown */ }
  finally { photoSaving.value = false }
}

const mapUrl = computed(() => `https://www.google.com/maps/search/${encodeURIComponent(property.value?.address || '')}`)
const inspections = computed(() => property.value?.inspections || [])

onMounted(fetchProperty)
</script>

<template>
  <div v-if="loading" class="pd-loading" aria-busy="true">
    <div class="pd-skel pd-skel--head"></div>
    <div class="pd-grid"><div class="pd-skel"></div><div class="pd-skel"></div></div>
  </div>

  <div v-else-if="property" class="pd">
    <header class="pd-head">
      <RouterLink to="/properties" class="pd-back">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>
        Properties
      </RouterLink>
      <div class="pd-title-row">
        <div class="pd-title">
          <h1>{{ property.address }}</h1>
          <div class="pd-sub">
            <span v-if="property.client_name" class="pd-client">{{ property.client_name }}</span>
            <a :href="mapUrl" target="_blank" rel="noopener" class="pd-map">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
              Map
            </a>
          </div>
        </div>
        <BaseButton v-if="canEdit" size="sm" @click="showAddress = true">Edit address</BaseButton>
      </div>
    </header>

    <div class="pd-grid">
      <div class="pd-col">
        <BaseCard flush>
          <component
            :is="canEdit ? 'button' : 'div'"
            :type="canEdit ? 'button' : undefined"
            :class="['pd-photo', { 'is-empty': !property.overview_photo, 'is-editable': canEdit }]"
            :aria-label="canEdit ? 'Change cover photo' : undefined"
            @click="canEdit && openPhoto()"
          >
            <img v-if="property.overview_photo" :src="property.overview_photo" alt="Property photo" />
            <span v-else class="pd-photo-empty">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
              No cover photo<small v-if="canEdit">Click to add one</small>
            </span>
            <span v-if="canEdit && property.overview_photo" class="pd-photo-hint">Change photo</span>
          </component>
        </BaseCard>

        <BaseCard title="Details">
          <div class="pd-fields">
            <InlineField
              label="Bedrooms" type="select" :options="ROOM_OPTIONS"
              :model-value="property.bedrooms" :readonly="!canEdit"
              :save="v => saveField('bedrooms', v)"
            />
            <InlineField
              label="Bathrooms" type="select" :options="ROOM_OPTIONS"
              :model-value="property.bathrooms" :readonly="!canEdit"
              :save="v => saveField('bathrooms', v)"
            />
          </div>
        </BaseCard>

        <BaseCard title="Meter locations">
          <div class="pd-meters">
            <InlineField
              v-for="[key, label, ph] in METERS" :key="key"
              :label="label" :model-value="property[key]" :readonly="!canEdit"
              :input-attrs="{ placeholder: ph }" empty-value=""
              :save="v => saveField(key, v)"
            />
          </div>
        </BaseCard>
      </div>

      <div class="pd-col">
        <BaseCard title="Inspections" :subtitle="inspections.length ? String(inspections.length) : ''" flush>
          <ul v-if="inspections.length" class="pd-insp">
            <li v-for="i in inspections" :key="i.id">
              <RouterLink :to="`/inspections/${i.id}`" class="pd-insp-row">
                <span class="pd-insp-main">
                  <strong>{{ typeLabel(i.inspection_type) }}</strong>
                  <span>{{ i.conduct_date ? formatUKDate(i.conduct_date) : 'No date set' }}</span>
                </span>
                <StatusBadge :status="i.status" />
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="pd-chev" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>
              </RouterLink>
            </li>
          </ul>
          <p v-else class="pd-none">No inspections for this property yet.</p>
        </BaseCard>
      </div>
    </div>

    <PropertyFormModal v-model="showAddress" :property="property" address-only @saved="p => (property = p)" />

    <BaseModal v-model="showPhoto" title="Cover photo" size="sm">
      <div class="pd-photo-edit">
        <img v-if="photoDraft" :src="photoDraft" alt="Preview" />
        <p v-else class="pd-none">No photo. It appears on the report's cover page.</p>
        <div class="pd-photo-actions">
          <label class="pd-file">
            {{ photoDraft ? 'Choose a different photo' : 'Choose a photo' }}
            <input type="file" accept="image/*" hidden @change="onPhotoFile" />
          </label>
          <BaseButton v-if="photoDraft" size="sm" variant="danger" @click="photoDraft = null">Remove</BaseButton>
        </div>
      </div>
      <template #footer>
        <BaseButton variant="ghost" @click="showPhoto = false">Cancel</BaseButton>
        <BaseButton variant="primary" :loading="photoSaving" :disabled="photoDraft === (property.overview_photo || null)" @click="savePhoto">Save</BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.pd { max-width: 1100px; }
.pd-head { margin-bottom: var(--space-5); }
.pd-back { display: inline-flex; align-items: center; gap: 4px; font-size: var(--text-sm); color: var(--text-muted); text-decoration: none; margin-bottom: var(--space-2); }
.pd-back:hover { color: var(--primary); }
.pd-title-row { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); }
.pd-title h1 { font-size: 20px; font-weight: 700; color: var(--text); margin: 0; line-height: 1.3; }
.pd-sub { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; margin-top: 4px; font-size: var(--text-sm); }
.pd-client { color: var(--primary); font-weight: 600; }
.pd-map { display: inline-flex; align-items: center; gap: 4px; color: var(--text-muted); text-decoration: none; }
.pd-map:hover { color: var(--primary); }

.pd-grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); align-items: start; }
.pd-col { display: flex; flex-direction: column; gap: var(--space-4); min-width: 0; }

.pd-photo { position: relative; display: block; width: 100%; padding: 0; border: none; background: var(--bg-subtle); aspect-ratio: 16 / 9; overflow: hidden; font: inherit; }
.pd-photo.is-empty { aspect-ratio: auto; height: 140px; }
.pd-photo.is-editable { cursor: pointer; }
.pd-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pd-photo-empty { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; color: var(--text-muted); font-size: var(--text-sm); }
.pd-photo-empty small { font-size: var(--text-xs); color: var(--text-faint); }
.pd-photo-hint { position: absolute; right: 10px; bottom: 10px; padding: 4px 10px; border-radius: 999px; background: rgba(15, 23, 42, .7); color: #fff; font-size: var(--text-xs); opacity: 0; transition: opacity .15s; }
.pd-photo.is-editable:hover .pd-photo-hint, .pd-photo.is-editable:focus-visible .pd-photo-hint { opacity: 1; }
.pd-photo:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }

.pd-fields { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-3); }
.pd-meters { display: flex; flex-direction: column; gap: var(--space-3); }

.pd-insp { list-style: none; margin: 0; padding: 0; }
.pd-insp li + li { border-top: 1px solid var(--border-light); }
.pd-insp-row { display: flex; align-items: center; gap: var(--space-3); padding: 11px 16px; text-decoration: none; color: inherit; }
.pd-insp-row:hover { background: var(--bg-subtle); }
.pd-insp-main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.pd-insp-main strong { font-size: var(--text-sm); font-weight: 600; color: var(--text); }
.pd-insp-main span { font-size: var(--text-xs); color: var(--text-muted); }
.pd-chev { color: var(--text-faint); flex-shrink: 0; }
.pd-none { margin: 0; padding: 16px; font-size: var(--text-sm); color: var(--text-muted); font-style: italic; }

.pd-photo-edit { display: flex; flex-direction: column; gap: var(--space-3); }
.pd-photo-edit img { width: 100%; max-height: 260px; object-fit: cover; border-radius: var(--radius); border: 1px solid var(--border-light); }
.pd-photo-edit .pd-none { padding: 0; }
.pd-photo-actions { display: flex; align-items: center; gap: var(--space-2); }
.pd-file { display: inline-flex; padding: 7px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); font-size: var(--text-sm); font-weight: 600; color: var(--text); cursor: pointer; background: #fff; }
.pd-file:hover { border-color: var(--primary); color: var(--primary); }

.pd-loading { max-width: 1100px; }
.pd-skel { height: 220px; border-radius: var(--radius-lg); background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%); background-size: 800px 100%; animation: pd-shimmer 1.4s infinite linear; }
.pd-skel--head { height: 56px; margin-bottom: var(--space-5); max-width: 480px; }
@keyframes pd-shimmer { from { background-position: -400px 0; } to { background-position: 400px 0; } }

@media (max-width: 768px) {
  .pd-grid { grid-template-columns: 1fr; }
  .pd-title-row { flex-direction: column; }
  .pd-title h1 { font-size: 18px; }
}
</style>
