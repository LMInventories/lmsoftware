<script setup>
// Recover orphaned photos: S3 photos still in storage but no longer referenced
// by report_data (e.g. a stale mobile sync overwrote the pointer with an old
// local file:// path). Pick some and attach them straight onto a room item —
// no download/re-upload needed, since the photo is already hosted.
import { ref, computed, watch } from 'vue'
import api from '../../services/api'
import { useToast } from '../../composables/useToast'
import { BaseModal, BaseButton } from '../ui'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  inspection: { type: Object, required: true },
  template:   { type: Object, default: null }, // the inspection's full template
})
const emit = defineEmits(['update:modelValue'])
const toast = useToast()

const loading = ref(false)
const result = ref(null)
const selected = ref(new Set())
const roomKey = ref('')
const itemId = ref('')
const attaching = ref(false)

watch(() => props.modelValue, open => { if (open) load() })

async function load() {
  loading.value = true
  result.value = null
  selected.value = new Set()
  roomKey.value = ''
  itemId.value = ''
  try {
    result.value = (await api.getOrphanedPhotos(props.inspection.id)).data
  } catch (err) {
    console.error('Orphaned photo lookup error:', err)
    toast.error(err.response?.data?.error || 'Could not check for orphaned photos')
    emit('update:modelValue', false)
  } finally {
    loading.value = false
  }
}

// Room/item options from the inspection's own template, applying the same
// renamed/hidden/custom-room overrides the report editor uses.
const rooms = computed(() => {
  if (!props.template) return []
  let rd = {}
  try { rd = JSON.parse(props.inspection.report_data || '{}') } catch { rd = {} }
  const names = rd._roomNames || {}
  const hidden = rd._hiddenRooms || []
  const out = []
  for (const sec of (props.template.sections || [])) {
    if (sec.section_type !== 'room') continue
    const key = String(sec.id)
    if (hidden.includes(key)) continue
    out.push({
      key,
      name: names[key] || sec.name,
      // Room Overview is a valid target too — list it first.
      items: [{ id: '_overview', name: 'Room Overview' }, ...(sec.items || []).map(i => ({ id: String(i.id), name: i.name }))],
    })
  }
  for (const cr of (rd._customRooms || [])) {
    if (hidden.includes(cr.key)) continue
    out.push({ key: cr.key, name: names[cr.key] || cr.name || 'Room', items: [{ id: '_overview', name: 'Room Overview' }] })
  }
  return out
})
const items = computed(() => rooms.value.find(r => r.key === roomKey.value)?.items || [])

function toggle(key) {
  const next = new Set(selected.value)
  next.has(key) ? next.delete(key) : next.add(key)
  selected.value = next
}
const selectAll = () => { selected.value = new Set((result.value?.orphaned || []).map(o => o.key)) }
const clearAll = () => { selected.value = new Set() }

async function attach() {
  if (!selected.value.size || !roomKey.value || !itemId.value || attaching.value) return
  attaching.value = true
  try {
    const keys = Array.from(selected.value)
    await api.reassignOrphanedPhotos(props.inspection.id, keys, roomKey.value, itemId.value)
    toast.success(`${keys.length} photo${keys.length !== 1 ? 's' : ''} attached`)
    result.value.orphaned = result.value.orphaned.filter(o => !selected.value.has(o.key))
    result.value.still_referenced += keys.length
    clearAll()
  } catch (err) {
    console.error('Reassign error:', err)
    toast.error(err.response?.data?.error || 'Could not attach photos')
  } finally {
    attaching.value = false
  }
}
</script>

<template>
  <BaseModal :model-value="modelValue" title="Recover orphaned photos" size="lg" @update:model-value="emit('update:modelValue', $event)">
    <p v-if="loading" class="op-muted">Checking storage…</p>
    <template v-else-if="result">
      <p class="op-summary">
        {{ result.total_in_s3 }} photo(s) found in storage for this inspection —
        {{ result.still_referenced }} still referenced in the report,
        <strong>{{ result.orphaned.length }} orphaned</strong>.
      </p>
      <p v-if="!result.orphaned.length" class="op-muted">
        No orphaned photos — every photo in storage is still referenced by the report.
        If a photo won't display, the upload likely never reached storage at all.
      </p>
      <template v-else>
        <p class="op-note">Sorted oldest → newest by upload time, to roughly match the order they were taken in.</p>
        <div class="op-grid">
          <div
            v-for="(o, idx) in result.orphaned"
            :key="o.key"
            :class="['op-card', { 'is-selected': selected.has(o.key) }]"
            @click="toggle(o.key)"
          >
            <input type="checkbox" class="op-check" :checked="selected.has(o.key)" :aria-label="`Select photo ${idx + 1}`" @click.stop @change="toggle(o.key)" />
            <a :href="o.public_url" target="_blank" rel="noopener" class="op-view" title="View full size" @click.stop>↗</a>
            <span class="op-order">#{{ idx + 1 }}</span>
            <img :src="o.public_url" class="op-thumb" loading="lazy" alt="" />
            <div class="op-meta">
              <span>{{ (o.size / 1024).toFixed(0) }} KB</span>
              <span>{{ new Date(o.last_modified).toLocaleString('en-GB') }}</span>
            </div>
          </div>
        </div>
      </template>
    </template>

    <template v-if="result?.orphaned?.length" #footer>
      <div class="op-bar">
        <div class="op-row">
          <BaseButton size="sm" @click="selectAll">Select all</BaseButton>
          <BaseButton size="sm" :disabled="!selected.size" @click="clearAll">Clear</BaseButton>
          <span class="op-muted">{{ selected.size }} selected</span>
        </div>
        <div class="op-row">
          <select v-model="roomKey" class="op-select" aria-label="Room" @change="itemId = ''">
            <option value="">Choose room…</option>
            <option v-for="r in rooms" :key="r.key" :value="r.key">{{ r.name }}</option>
          </select>
          <select v-model="itemId" class="op-select" aria-label="Item" :disabled="!roomKey">
            <option value="">Choose item…</option>
            <option v-for="i in items" :key="i.id" :value="i.id">{{ i.name }}</option>
          </select>
          <BaseButton
            variant="primary"
            size="sm"
            :disabled="!selected.size || !roomKey || !itemId"
            :loading="attaching"
            @click="attach"
          >Attach selected ({{ selected.size }})</BaseButton>
        </div>
      </div>
    </template>
  </BaseModal>
</template>

<style scoped>
.op-muted { margin: 0; font-size: var(--text-sm); color: var(--text-muted); }
.op-summary { margin: 0 0 12px; font-size: var(--text-sm); line-height: 1.5; color: var(--text-label); }
.op-note { margin: 0 0 10px; font-size: 12px; font-style: italic; color: var(--text-muted); }
.op-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; }
.op-card { position: relative; border: 2px solid var(--border); border-radius: var(--radius); overflow: hidden; cursor: pointer; transition: box-shadow 0.15s, border-color 0.15s; }
.op-card:hover { box-shadow: var(--shadow); }
.op-card.is-selected { border-color: var(--primary); box-shadow: 0 0 0 2px var(--primary-ring); }
.op-check { position: absolute; top: 6px; right: 6px; z-index: 1; width: 18px; height: 18px; cursor: pointer; }
.op-view { position: absolute; bottom: 30px; right: 6px; z-index: 1; display: flex; align-items: center; justify-content: center; width: 22px; height: 22px; border-radius: 6px; background: rgba(15, 23, 42, 0.75); color: #fff; font-size: 13px; }
.op-order { position: absolute; top: 6px; left: 6px; z-index: 1; padding: 2px 7px; border-radius: 999px; background: rgba(15, 23, 42, 0.75); color: #fff; font-size: 11px; font-weight: 700; }
.op-thumb { display: block; width: 100%; height: 100px; object-fit: cover; background: var(--border-light); }
.op-meta { display: flex; flex-direction: column; gap: 2px; padding: 6px 8px; font-size: 10.5px; color: var(--text-muted); }
.op-bar { display: flex; flex-direction: column; gap: 10px; width: 100%; }
.op-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.op-select { flex: 1; min-width: 140px; padding: 6px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); background: var(--surface); font: inherit; font-size: var(--text-sm); }
</style>
