<script setup>
// Development-only gallery of the shared UI components (route /dev/ui, never in
// production builds). Saves are faked with a delay; type "fail" to see an error.
import { ref } from 'vue'
import { BaseButton, BaseCard, BaseModal, StatusBadge, ActionMenu, InlineField } from '../../components/ui'
import { STATUS_ORDER } from '../../constants/status'

const log = ref([])
const say = msg => log.value.unshift(`${new Date().toLocaleTimeString()} — ${msg}`)

function fakeSave(field) {
  return v => new Promise((resolve, reject) => setTimeout(() => {
    if (v === 'fail') { say(`${field}: save failed`); reject(new Error('fail')); return }
    data.value[field] = v
    say(`${field} saved: ${JSON.stringify(v)}`)
    resolve()
  }, 600))
}

const data = ref({
  key_location: 'Agent office, 12 High St',
  key_return: '',
  tenant_email: 'tenant@example.com',
  notes: 'Gate code 1234.\nDog on site.',
  clerk: 2,
  date: '2026-12-14',
  beds: 3,
})
const clerks = [{ value: 1, label: 'Sam' }, { value: 2, label: 'Alex' }, { value: 3, label: 'Jo' }]

const showModal = ref(false)
const showNested = ref(false)
const loadingBtn = ref(false)
function pretendLoad() { loadingBtn.value = true; setTimeout(() => (loadingBtn.value = false), 1200) }

const menuItems = [
  { label: 'Share PDF', icon: '📤', onClick: () => say('Share PDF') },
  { label: 'Save as template', icon: '🗂', onClick: () => say('Save as template') },
  { label: 'Hidden item', hidden: true, onClick: () => say('should not show') },
  { label: 'Disabled item', disabled: true },
  { divider: true },
  { label: 'Delete', icon: '🗑', danger: true, onClick: () => say('Delete') },
]
</script>

<template>
  <div class="dev">
    <h1>UI components (dev only)</h1>

    <BaseCard title="Buttons">
      <div class="row">
        <BaseButton variant="primary" @click="say('primary')">Primary</BaseButton>
        <BaseButton @click="say('secondary')">Secondary</BaseButton>
        <BaseButton variant="ghost" @click="say('ghost')">Ghost</BaseButton>
        <BaseButton variant="danger" @click="say('danger')">Danger</BaseButton>
        <BaseButton variant="primary" :loading="loadingBtn" @click="pretendLoad">Loading</BaseButton>
        <BaseButton disabled>Disabled</BaseButton>
        <BaseButton size="sm" variant="primary">Small</BaseButton>
      </div>
    </BaseCard>

    <BaseCard title="Status badges">
      <div class="row">
        <StatusBadge v-for="s in STATUS_ORDER" :key="s" :status="s" />
        <StatusBadge status="assigned" postponed />
      </div>
      <div class="row">
        <StatusBadge v-for="s in STATUS_ORDER" :key="s" :status="s" solid size="sm" />
      </div>
    </BaseCard>

    <div class="grid">
      <BaseCard title="Booking">
        <template #actions>
          <BaseButton size="sm" @click="say('postpone')">Postpone</BaseButton>
          <ActionMenu size="sm" :items="menuItems" />
        </template>
        <div class="fields">
          <InlineField label="Conduct date" type="date" :model-value="data.date" :save="fakeSave('date')" />
          <InlineField label="Key location" :model-value="data.key_location" :save="fakeSave('key_location')" />
          <InlineField label="Key return" :model-value="data.key_return" :save="fakeSave('key_return')" placeholder="Not set — click to add" />
          <InlineField label="Clerk" type="select" :options="clerks" :model-value="data.clerk" :save="fakeSave('clerk')" />
          <InlineField label="Tenant email" type="email" :model-value="data.tenant_email" :save="fakeSave('tenant_email')" />
          <InlineField label="Bedrooms" type="number" :model-value="data.beds" :save="fakeSave('beds')" />
          <InlineField label="Read only" model-value="Can't edit this" readonly :save="fakeSave('x')" />
        </div>
      </BaseCard>

      <BaseCard title="Notes" subtitle="admin" collapsible storage-key="dev-notes">
        <InlineField type="textarea" :model-value="data.notes" :save="fakeSave('notes')" />
      </BaseCard>
    </div>

    <BaseCard title="Menus and modals">
      <div class="row">
        <ActionMenu :items="menuItems" />
        <ActionMenu label="More" :items="menuItems" />
        <BaseButton variant="primary" @click="showModal = true">Open modal</BaseButton>
      </div>
    </BaseCard>

    <BaseCard title="Event log" flush>
      <ul class="log"><li v-for="(l, i) in log" :key="i">{{ l }}</li></ul>
    </BaseCard>

    <BaseModal v-model="showModal" title="Edit deposit">
      <p>Esc, the × and a backdrop click close this. On a phone it's a bottom sheet.</p>
      <p style="margin-top:12px"><input class="input-field" placeholder="Amount" /></p>
      <template #footer>
        <BaseButton @click="showNested = true">Open nested</BaseButton>
        <BaseButton @click="showModal = false">Cancel</BaseButton>
        <BaseButton variant="primary" @click="say('modal save'); showModal = false">Save</BaseButton>
      </template>
    </BaseModal>
    <BaseModal v-model="showNested" title="Nested" size="sm">
      Esc closes only this one.
    </BaseModal>
  </div>
</template>

<style scoped>
.dev { max-width: 1000px; margin: 0 auto; padding: 24px 16px 80px; display: flex; flex-direction: column; gap: 16px; }
h1 { font-size: 20px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.fields { display: grid; gap: 12px; }
.log { list-style: none; margin: 0; padding: 8px 20px; font-size: 13px; color: var(--text-muted); max-height: 160px; overflow: auto; }
@media (max-width: 768px) { .grid { grid-template-columns: 1fr; } }
</style>
