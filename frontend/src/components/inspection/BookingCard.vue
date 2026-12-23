<script setup>
// When the job happens and what's been arranged: date & time, the tenant /
// booking / invoice toggles, and keys.
import { computed } from 'vue'
import { BaseCard, BaseButton, InlineField } from '../ui'
import { formatLongDate, formatUKDate, describeTime } from './format'

const props = defineProps({
  inspection:        { type: Object, required: true },
  canEdit:           { type: Boolean, default: false },
  isAdmin:           { type: Boolean, default: false },
  canPostpone:       { type: Boolean, default: false },
  isPostponed:       { type: Boolean, default: false },
  showTenantConfirm: { type: Boolean, default: false },
  saveField:         { type: Function, required: true }, // (field, value) => Promise
  toggleField:       { type: Function, required: true }, // (field) => void
})
defineEmits(['edit-date', 'postpone'])

const KEY_LOCATIONS = ['With Agent', 'With Landlord', 'With Tenant', 'At Property', 'At Concierge', 'In Key Safe']
const KEY_RETURNS = ['From where collected', 'To Agent', 'To Concierge', 'To Key Safe', 'Hand to Tenant', 'Leave Inside Property']

const timeText = computed(() => describeTime(
  props.inspection.conduct_time_preference,
  props.inspection.inspection_type,
  props.inspection.property?.bedrooms,
))
</script>

<template>
  <BaseCard title="Booking">
    <template v-if="canEdit && canPostpone" #actions>
      <BaseButton size="sm" variant="ghost" @click="$emit('postpone')">Postpone</BaseButton>
    </template>

    <!-- Date & time -->
    <component
      :is="canEdit ? 'button' : 'div'"
      :type="canEdit ? 'button' : undefined"
      :class="['bk-when', { 'is-clickable': canEdit, 'is-postponed': isPostponed }]"
      :aria-label="canEdit ? 'Change date and time' : undefined"
      @click="canEdit && $emit('edit-date')"
    >
      <svg class="bk-when__icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>
      <span class="bk-when__text">
        <template v-if="isPostponed">
          <strong>Postponed — no date</strong>
          <span>Waiting to be rescheduled{{ canEdit ? ' · click to set a date' : '' }}</span>
        </template>
        <template v-else-if="inspection.conduct_date">
          <strong>{{ formatLongDate(inspection.conduct_date) }}</strong>
          <span>{{ timeText }}</span>
        </template>
        <template v-else>
          <strong class="is-empty">No date set</strong>
          <span v-if="canEdit">Click to set a date</span>
        </template>
      </span>
      <span v-if="canEdit" class="bk-when__edit">Change</span>
    </component>

    <!-- What's been arranged -->
    <div v-if="showTenantConfirm || isAdmin" class="bk-flags">
      <button
        v-if="showTenantConfirm"
        type="button"
        :class="['bk-flag', inspection.tenant_confirmed ? 'is-on' : 'is-off']"
        :title="'Access arranged with the agent, landlord or tenant (or keys collected/returned). Until confirmed, this stays on the assigned admin/manager\'s job sheet as a reminder. Changing the date resets it.'"
        @click="toggleField('tenant_confirmed')"
      >
        <span class="bk-flag__dot" aria-hidden="true"></span>
        {{ inspection.tenant_confirmed ? 'Access confirmed' : 'Access not confirmed' }}
        <span v-if="inspection.tenant_confirmed && inspection.tenant_confirmed_at" class="bk-flag__date">{{ formatUKDate(inspection.tenant_confirmed_at) }}</span>
      </button>
      <template v-if="isAdmin">
        <!-- Booking confirmation only emails the client when they booked it themselves. -->
        <button
          v-if="inspection.client_booked || inspection.confirmed"
          type="button"
          :class="['bk-flag', inspection.confirmed ? 'is-on' : 'is-off']"
          :disabled="!inspection.inspector_id"
          :title="!inspection.inspector_id ? 'Assign a clerk before confirming' : 'Confirming sends a booking confirmation email to the client.'"
          @click="toggleField('confirmed')"
        >
          <span class="bk-flag__dot" aria-hidden="true"></span>
          {{ inspection.confirmed ? 'Booking confirmed' : 'Booking unconfirmed' }}
          <span v-if="inspection.confirmed && inspection.confirmed_at" class="bk-flag__date">{{ formatUKDate(inspection.confirmed_at) }}</span>
          <span v-else-if="!inspection.inspector_id" class="bk-flag__date">needs a clerk</span>
        </button>
        <button
          type="button"
          :class="['bk-flag', inspection.invoice_paid ? 'is-on' : 'is-off']"
          @click="toggleField('invoice_paid')"
        >
          <span class="bk-flag__dot" aria-hidden="true"></span>
          {{ inspection.invoice_paid ? 'Invoice paid' : 'Invoice unpaid' }}
        </button>
      </template>
    </div>

    <!-- Keys -->
    <div class="bk-grid">
      <InlineField
        label="Key location"
        :model-value="inspection.key_location"
        :suggestions="KEY_LOCATIONS"
        :readonly="!canEdit"
        placeholder="Not specified"
        :save="v => saveField('key_location', v)"
      />
      <InlineField
        label="Key return"
        :model-value="inspection.key_return"
        :suggestions="KEY_RETURNS"
        :readonly="!canEdit"
        placeholder="Not specified"
        :save="v => saveField('key_return', v)"
      />
    </div>
  </BaseCard>
</template>

<style scoped>
.bk-when {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-3);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-subtle);
  color: var(--text);
  font: inherit;
  text-align: left;
}
.bk-when.is-clickable { cursor: pointer; transition: border-color 0.15s, background 0.15s; }
.bk-when.is-clickable:hover { border-color: var(--primary); background: var(--primary-soft); }
.bk-when.is-clickable:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--primary-ring); }
.bk-when.is-postponed { background: #fff7ed; border-color: #fed7aa; }
.bk-when__icon { flex-shrink: 0; color: var(--primary); }
.is-postponed .bk-when__icon { color: #f97316; }
.bk-when__text { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.bk-when__text strong { font-size: 15px; }
.bk-when__text strong.is-empty { color: var(--text-faint); }
.bk-when__text span { font-size: var(--text-sm); color: var(--text-muted); }
.bk-when__edit { font-size: var(--text-sm); font-weight: 600; color: var(--primary); }

.bk-flags { display: flex; flex-wrap: wrap; gap: var(--space-2); margin-top: var(--space-3); }
.bk-flag {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 12px;
  border: 1px solid;
  border-radius: 999px;
  font: inherit;
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
  transition: filter 0.15s;
}
.bk-flag:hover:not(:disabled) { filter: brightness(0.97); }
.bk-flag:disabled { opacity: 0.55; cursor: not-allowed; }
.bk-flag:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--primary-ring); }
.bk-flag.is-on { background: var(--success-soft); border-color: #bbf7d0; color: #15803d; }
.bk-flag.is-off { background: var(--surface); border-color: var(--border); color: var(--text-muted); }
.bk-flag__dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
.is-off .bk-flag__dot { background: var(--text-faint); }
.bk-flag__date { font-weight: 500; opacity: 0.8; }

.bk-grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-4); margin-top: var(--space-4); }
@media (max-width: 480px) { .bk-grid { grid-template-columns: 1fr; } }
</style>
