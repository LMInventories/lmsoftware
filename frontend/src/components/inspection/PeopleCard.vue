<script setup>
// Who's involved: office-side assignments (clerk, typist, report mode) and
// contacts (tenant, landlord, client email). Every value edits in place.
import { computed } from 'vue'
import { BaseCard, InlineField } from '../ui'

const props = defineProps({
  inspection:   { type: Object, required: true },
  canEdit:      { type: Boolean, default: false },
  showStaff:    { type: Boolean, default: true },  // hidden from clients
  clerks:       { type: Array, default: () => [] }, // [{ id, name }]
  typists:      { type: Array, default: () => [] },
  effectiveMode:{ type: String, default: null },   // the mode that actually applies
  saveField:    { type: Function, required: true },
})

const clerkOptions = computed(() => [
  { value: null, label: 'Not assigned' },
  ...props.clerks.map(c => ({ value: c.id, label: c.name })),
])
const typistOptions = computed(() => [
  { value: null, label: 'Not assigned' },
  ...props.typists.map(t => ({ value: t.id, label: t.name })),
])
const MODE_LABELS = { ai_instant: 'AI Instant', ai_room: 'AI by Room', human: 'Human typist' }
const MODE_OPTIONS = [
  { value: null, label: 'Inherit from clerk profile' },
  ...Object.entries(MODE_LABELS).map(([value, label]) => ({ value, label })),
]

// Shown when nothing is chosen for this inspection: say it inherits, and what
// that currently means for the assigned clerk.
function modeDisplay(v) {
  if (v) return MODE_LABELS[v] || v
  const clerkMode = props.inspection.inspector?.typist_mode
  if (clerkMode) return `Inherit from clerk profile (${MODE_LABELS[clerkMode] || clerkMode})`
  return 'Inherit from clerk profile'
}

const modeHint = computed(() => {
  const m = props.effectiveMode
  if (m === 'ai_instant' || m === 'ai_room' || props.inspection.typist_is_ai) {
    return 'Report finished on the phone — syncs straight to Complete.'
  }
  if (m === 'human') return 'Typist types the report: Active → Processing → Review → Complete.'
  return 'No mode on the clerk profile either: Active → Review → Complete.'
})

const clientDefaultEmail = computed(() => props.inspection.client?.email || '')
</script>

<template>
  <BaseCard title="People">
    <div v-if="showStaff" class="pp-section">
      <div class="pp-grid">
        <InlineField
          label="Clerk"
          type="select"
          :options="clerkOptions"
          :model-value="inspection.inspector?.id ?? null"
          :format="() => inspection.inspector?.name || ''"
          placeholder="Not assigned"
          :readonly="!canEdit"
          :save="v => saveField('inspector_id', v)"
        />
        <InlineField
          label="Typist"
          type="select"
          :options="typistOptions"
          :model-value="inspection.typist?.id ?? null"
          :format="() => inspection.typist?.name || ''"
          placeholder="Not assigned"
          :readonly="!canEdit"
          :save="v => saveField('typist_id', v)"
        />
        <div class="pp-span">
          <InlineField
            label="Report mode"
            type="select"
            :options="MODE_OPTIONS"
            :model-value="inspection.typist_mode_override ?? null"
            :format="modeDisplay"
            :readonly="!canEdit"
            :save="v => saveField('typist_mode', v)"
          />
          <p class="pp-hint">{{ modeHint }}</p>
        </div>
      </div>
    </div>

    <div class="pp-section">
      <div class="pp-grid">
        <InlineField
          label="Tenant name"
          :model-value="inspection.tenant_name"
          :readonly="!canEdit"
          :save="v => saveField('tenant_name', v)"
        />
        <InlineField
          label="Tenant email"
          type="email"
          :model-value="inspection.tenant_email"
          :readonly="!canEdit"
          :save="v => saveField('tenant_email', v)"
        />
        <InlineField
          label="Landlord email"
          type="email"
          :model-value="inspection.landlord_email"
          :readonly="!canEdit"
          :save="v => saveField('landlord_email', v)"
        />
        <div>
          <InlineField
            label="Client email"
            type="email"
            :model-value="inspection.client_email_override || clientDefaultEmail"
            :readonly="!canEdit"
            :save="v => saveField('client_email_override', v === clientDefaultEmail ? null : v)"
          />
          <p v-if="canEdit" class="pp-hint">
            {{ inspection.client_email_override ? 'Changed for this inspection only.' : "Client's usual email — change it here for this inspection only." }}
          </p>
        </div>
        <InlineField
          v-if="inspection.client?.phone"
          label="Client phone"
          :model-value="inspection.client.phone"
          readonly
          :save="() => Promise.resolve()"
        />
      </div>
    </div>
  </BaseCard>
</template>

<style scoped>
.pp-section + .pp-section { margin-top: var(--space-4); padding-top: var(--space-4); border-top: 1px solid var(--border-light); }
.pp-grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); }
.pp-span { grid-column: 1 / -1; }
.pp-hint { margin: 4px 0 0; font-size: 12px; color: var(--text-faint); }
@media (max-width: 480px) { .pp-grid { grid-template-columns: 1fr; } }
</style>
