<script setup>
// A white card with an optional header (title + actions) and optional collapse.
//   <BaseCard title="Booking">          ← header
//     <template #actions>…</template>    ← right side of header (buttons, ActionMenu)
//     …body…
//   </BaseCard>
// collapsible: the title toggles the body. Pass `storage-key` to remember
// open/closed between visits.
import { ref, watch, useSlots } from 'vue'

const props = defineProps({
  title:       { type: String, default: '' },
  subtitle:    { type: String, default: '' },
  collapsible: { type: Boolean, default: false },
  defaultOpen: { type: Boolean, default: true },
  storageKey:  { type: String, default: '' },
  flush:       { type: Boolean, default: false }, // no body padding (tables, lists)
})

const slots = useSlots()

function initialOpen() {
  if (props.collapsible && props.storageKey) {
    const saved = localStorage.getItem(`card-open:${props.storageKey}`)
    if (saved !== null) return saved === '1'
  }
  return props.defaultOpen
}
const open = ref(initialOpen())
watch(open, v => {
  if (props.collapsible && props.storageKey) localStorage.setItem(`card-open:${props.storageKey}`, v ? '1' : '0')
})
</script>

<template>
  <section class="ui-card">
    <header v-if="title || slots.header || slots.actions" class="ui-card__header">
      <slot name="header">
        <button
          v-if="collapsible"
          type="button"
          class="ui-card__title ui-card__toggle"
          :aria-expanded="open"
          @click="open = !open"
        >
          <svg :class="['ui-card__chev', { 'is-open': open }]" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>
          <span>{{ title }}</span>
          <span v-if="subtitle" class="ui-card__subtitle">{{ subtitle }}</span>
        </button>
        <h3 v-else class="ui-card__title">
          {{ title }}
          <span v-if="subtitle" class="ui-card__subtitle">{{ subtitle }}</span>
        </h3>
      </slot>
      <div v-if="slots.actions" class="ui-card__actions"><slot name="actions" /></div>
    </header>
    <div v-show="!collapsible || open" :class="['ui-card__body', { 'ui-card__body--flush': flush }]">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.ui-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  min-width: 0;
}
.ui-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-5);
  border-bottom: 1px solid var(--border-light);
  min-height: 48px;
}
.ui-card__title {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
  font-size: var(--text-sm);
  font-weight: 700;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  color: var(--text-label);
}
.ui-card__toggle {
  align-items: center;
  background: none;
  border: none;
  padding: 0;
  cursor: pointer;
  font: inherit;
  font-size: var(--text-sm);
  font-weight: 700;
  text-transform: uppercase;
  color: var(--text-label);
}
.ui-card__toggle:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; border-radius: 4px; }
.ui-card__chev { transition: transform 0.15s; color: var(--text-faint); }
.ui-card__chev.is-open { transform: rotate(90deg); }
.ui-card__subtitle { font-weight: 500; text-transform: none; letter-spacing: 0; color: var(--text-faint); }
.ui-card__actions { display: flex; align-items: center; gap: var(--space-2); flex-shrink: 0; }
.ui-card__body { padding: var(--space-4) var(--space-5); }
.ui-card__body--flush { padding: 0; }

@media (max-width: 768px) {
  .ui-card__header { padding: var(--space-3) var(--space-4); }
  .ui-card__body { padding: var(--space-4); }
  .ui-card__body--flush { padding: 0; }
}
</style>
