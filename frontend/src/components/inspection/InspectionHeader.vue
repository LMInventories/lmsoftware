<script setup>
// Compact page header: what/where/when on the left, status + one or two
// actions + "⋯ More" on the right, a slim progress track underneath.
import { BaseButton, StatusBadge, ActionMenu, InlineField } from '../ui'
import { typeLabel, formatLongDate } from './format'

defineProps({
  inspection:   { type: Object, required: true },
  branding:     { type: Object, required: true }, // { logoUrl, logoText, primaryColor, clientName }
  statusLabel:  { type: String, default: '' },    // override (clients see "In Progress")
  steps:        { type: Array, required: true },  // [{ key, label }]
  stepIndex:    { type: Number, default: 0 },
  postponed:    { type: Boolean, default: false },
  actions:      { type: Array, default: () => [] }, // [{ label, onClick, variant, loading }]
  menuItems:    { type: Array, default: () => [] },
  canEditRef:   { type: Boolean, default: false },
  saveRef:      { type: Function, required: true },
})
defineEmits(['back'])
</script>

<template>
  <header class="ih">
    <button type="button" class="ih__back" @click="$emit('back')">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
      Inspections
    </button>

    <div class="ih__main">
      <div class="ih__id">
        <div v-if="branding.logoUrl" class="ih__logo"><img :src="branding.logoUrl" :alt="branding.clientName" /></div>
        <div v-else class="ih__logo ih__logo--initials" :style="{ background: branding.primaryColor }">{{ branding.logoText }}</div>

        <div class="ih__text">
          <div class="ih__title-row">
            <h1 class="ih__title">{{ typeLabel(inspection.inspection_type) }}</h1>
            <span class="ih__meta">
              <template v-if="inspection.conduct_date">{{ formatLongDate(inspection.conduct_date) }}</template>
              <template v-else-if="postponed">No date</template>
            </span>
          </div>
          <div class="ih__address">{{ inspection.property_address || inspection.property?.address }}</div>
          <div class="ih__sub">
            <span>{{ branding.clientName }}</span>
            <span class="ih__dot" aria-hidden="true">·</span>
            <span class="ih__num">#{{ inspection.id }}</span>
            <span class="ih__dot" aria-hidden="true">·</span>
            <InlineField
              v-if="canEditRef"
              class="ih__ref"
              :model-value="inspection.reference_number"
              :save="saveRef"
              placeholder="Add reference"
              :input-attrs="{ maxlength: 100, 'aria-label': 'Reference' }"
            />
            <span v-else-if="inspection.reference_number">Ref {{ inspection.reference_number }}</span>
          </div>
        </div>
      </div>

      <div class="ih__actions">
        <StatusBadge :status="inspection.status" :postponed="postponed" :label="statusLabel" />
        <BaseButton
          v-for="a in actions"
          :key="a.label"
          :variant="a.variant || 'secondary'"
          :loading="a.loading"
          @click="a.onClick"
        >{{ a.label }}</BaseButton>
        <ActionMenu :items="menuItems" />
      </div>
    </div>

    <ol class="ih__track" aria-label="Workflow progress">
      <li
        v-for="(step, i) in steps"
        :key="step.key"
        :class="['ih__step', { 'is-done': i < stepIndex, 'is-current': i === stepIndex }]"
        :aria-current="i === stepIndex ? 'step' : undefined"
      >
        <span class="ih__bar" aria-hidden="true"></span>
        <span class="ih__step-label">{{ step.label }}</span>
      </li>
    </ol>
  </header>
</template>

<style scoped>
.ih {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}
.ih__back {
  align-self: flex-start;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin: -4px 0 -4px -6px;
  padding: 4px 8px 4px 4px;
  border: none;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
}
.ih__back:hover { background: var(--border-light); color: var(--text); }

.ih__main { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-4); flex-wrap: wrap; }
.ih__id { display: flex; align-items: flex-start; gap: var(--space-3); min-width: 0; flex: 1 1 360px; }
.ih__logo {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  flex-shrink: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
  overflow: hidden;
}
.ih__logo img { max-width: 100%; max-height: 100%; object-fit: contain; }
.ih__logo--initials { border: none; color: #fff; font-weight: 700; font-size: 15px; }
.ih__text { min-width: 0; }
.ih__title-row { display: flex; align-items: baseline; gap: var(--space-3); flex-wrap: wrap; }
.ih__title { margin: 0; font-size: 20px; font-weight: 700; color: var(--text); }
.ih__meta { font-size: var(--text-base); font-weight: 600; color: var(--primary); }
.ih__address { margin-top: 2px; font-size: 15px; color: var(--text); }
.ih__sub { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 2px; font-size: var(--text-sm); color: var(--text-muted); }
.ih__dot { color: var(--text-faint); }
.ih__num { font-variant-numeric: tabular-nums; }
.ih__ref { min-width: 120px; }
.ih__ref :deep(.ui-if__value) { padding-top: 1px; padding-bottom: 1px; font-size: var(--text-sm); color: var(--text-muted); }

.ih__actions { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; justify-content: flex-end; }

.ih__track { display: flex; gap: 4px; margin: 0; padding: 0; list-style: none; }
.ih__step { flex: 1; display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.ih__bar { height: 4px; border-radius: 2px; background: var(--border); }
.ih__step.is-done .ih__bar { background: var(--primary); opacity: 0.45; }
.ih__step.is-current .ih__bar { background: var(--primary); }
.ih__step-label { font-size: var(--text-xs); font-weight: 600; color: var(--text-faint); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ih__step.is-current .ih__step-label { color: var(--primary); }
.ih__step.is-done .ih__step-label { color: var(--text-muted); }

@media (max-width: 768px) {
  .ih { padding: var(--space-3) var(--space-4); }
  .ih__logo { width: 38px; height: 38px; }
  .ih__title { font-size: 17px; }
  .ih__address { font-size: var(--text-base); }
  .ih__actions { width: 100%; justify-content: flex-start; }
  .ih__actions :deep(.ui-btn) { flex: 1; }
  .ih__step-label { display: none; }
}
</style>
