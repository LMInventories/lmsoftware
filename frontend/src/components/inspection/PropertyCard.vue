<script setup>
// The property at a glance: cover photo, address (with map link), size,
// client, and a link through to the full property page.
import { computed } from 'vue'
import { BaseCard } from '../ui'

const props = defineProps({
  inspection:  { type: Object, required: true },
  photo:       { type: String, default: null },
  canEditPhoto:{ type: Boolean, default: false },
})
defineEmits(['edit-photo'])

const p = computed(() => props.inspection.property || {})
const mapUrl = computed(() => `https://maps.google.com/?q=${encodeURIComponent(p.value.address || '')}`)
const facts = computed(() => [
  p.value.property_type && p.value.property_type.replace(/_/g, ' '),
  p.value.bedrooms && `${p.value.bedrooms} bed`,
  p.value.bathrooms && `${p.value.bathrooms} bath`,
].filter(Boolean))
</script>

<template>
  <BaseCard title="Property" flush>
    <template #actions>
      <RouterLink v-if="inspection.property_id" :to="`/properties/${inspection.property_id}`" class="pc-link">
        Open property →
      </RouterLink>
    </template>

    <component
      :is="canEditPhoto ? 'button' : 'div'"
      :type="canEditPhoto ? 'button' : undefined"
      :class="['pc-photo', { 'is-clickable': canEditPhoto, 'is-empty': !photo }]"
      :aria-label="canEditPhoto ? (photo ? 'Change cover photo' : 'Add cover photo') : undefined"
      @click="canEditPhoto && $emit('edit-photo')"
    >
      <img v-if="photo" :src="photo" alt="Property overview" />
      <span v-else class="pc-photo__empty">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
        <span>{{ canEditPhoto ? 'Add a cover photo' : 'No cover photo' }}</span>
        <small>Appears on the report cover page</small>
      </span>
      <span v-if="photo && canEditPhoto" class="pc-photo__edit">Change photo</span>
    </component>

    <div class="pc-body">
      <div class="pc-address">
        <span>{{ p.address }}</span>
        <a :href="mapUrl" target="_blank" rel="noopener" class="pc-map" title="Open in Google Maps" aria-label="Open in Google Maps">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
        </a>
      </div>
      <div v-if="facts.length" class="pc-facts">
        <span v-for="f in facts" :key="f" class="pc-fact">{{ f }}</span>
      </div>
      <div v-if="inspection.client" class="pc-client">
        <span class="pc-label">Client</span>
        <span>{{ inspection.client.name }}<template v-if="inspection.client.company && inspection.client.company !== inspection.client.name"> · {{ inspection.client.company }}</template></span>
      </div>
    </div>
  </BaseCard>
</template>

<style scoped>
.pc-link { font-size: var(--text-sm); font-weight: 600; color: var(--primary); }
.pc-link:hover { text-decoration: underline; }

.pc-photo {
  position: relative;
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  padding: 0;
  border: none;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-subtle);
  overflow: hidden;
  font: inherit;
}
.pc-photo.is-empty { aspect-ratio: auto; height: 120px; }
.pc-photo.is-clickable { cursor: pointer; }
.pc-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pc-photo__empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; height: 100%; color: var(--text-faint); font-size: var(--text-sm); }
.pc-photo__empty small { font-size: var(--text-xs); }
.pc-photo.is-clickable:hover .pc-photo__empty { color: var(--primary); }
.pc-photo__edit {
  position: absolute;
  right: 10px;
  bottom: 10px;
  padding: 5px 10px;
  border-radius: var(--radius-sm);
  background: rgba(15, 23, 42, 0.7);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  opacity: 0;
  transition: opacity 0.15s;
}
.pc-photo.is-clickable:hover .pc-photo__edit, .pc-photo:focus-visible .pc-photo__edit { opacity: 1; }
@media (hover: none) { .pc-photo__edit { opacity: 1; } }

.pc-body { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4) var(--space-5); }
.pc-address { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-3); font-size: 15px; color: var(--text); }
.pc-map { display: grid; place-items: center; width: 30px; height: 30px; flex-shrink: 0; border: 1px solid var(--border); border-radius: var(--radius-sm); color: var(--primary); }
.pc-map:hover { background: var(--primary-soft); }
.pc-facts { display: flex; flex-wrap: wrap; gap: 6px; }
.pc-fact { padding: 3px 9px; border-radius: 999px; background: var(--border-light); font-size: 12px; font-weight: 600; color: var(--text-label); text-transform: capitalize; }
.pc-client { display: flex; flex-direction: column; gap: 2px; font-size: var(--text-base); }
.pc-label { font-size: var(--text-xs); font-weight: 600; letter-spacing: 0.03em; text-transform: uppercase; color: var(--text-faint); }
@media (max-width: 768px) { .pc-body { padding: var(--space-4); } }
</style>
