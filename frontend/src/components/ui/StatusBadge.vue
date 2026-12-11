<script setup>
// Workflow status pill: coloured dot + label, from src/constants/status.js.
// `postponed` shows the Postponed style for an undated booked job.
import { computed } from 'vue'
import { statusInfo } from '../../constants/status'

const props = defineProps({
  status:    { type: String, required: true },
  postponed: { type: Boolean, default: false },
  solid:     { type: Boolean, default: false }, // strong background, white text
  size:      { type: String, default: 'md' },   // sm | md
  label:     { type: String, default: '' },     // override the text (e.g. "In Progress")
})

const info = computed(() => statusInfo(props.postponed ? 'postponed' : props.status))
const style = computed(() => props.solid
  ? { background: info.value.color, color: '#fff' }
  : { background: info.value.bg, color: info.value.text })
</script>

<template>
  <span :class="['ui-status', `ui-status--${size}`]" :style="style">
    <span v-if="!solid" class="ui-status__dot" :style="{ background: info.color }" aria-hidden="true"></span>
    {{ label || info.label }}
  </span>
</template>

<style scoped>
.ui-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border-radius: 999px;
  font-weight: 600;
  white-space: nowrap;
  text-transform: capitalize;
}
.ui-status--md { padding: 4px 11px; font-size: 12.5px; }
.ui-status--sm { padding: 2px 8px; font-size: var(--text-xs); }
.ui-status__dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
</style>
