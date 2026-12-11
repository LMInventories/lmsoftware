<script setup>
// Click a value to edit it where it sits; no pop-up.
//   <InlineField
//     label="Key location"
//     :model-value="inspection.key_location"
//     :save="v => saveInspection({ key_location: v })"
//   />
// Saves on Enter or when focus leaves (selects: on change; textareas: Ctrl/⌘+Enter
// or leaving). Esc cancels. Shows a spinner while saving and a ✓ after.
// `save` must return a promise; if it rejects, the field stays open with the
// typed value so nothing is lost (the caller shows the error toast).
import { ref, computed, nextTick, watch, useId } from 'vue'

const props = defineProps({
  modelValue:  { type: [String, Number, Boolean, null], default: null },
  save:        { type: Function, required: true },
  label:       { type: String, default: '' },
  type:        { type: String, default: 'text' }, // text | email | tel | number | date | textarea | select
  options:     { type: Array, default: () => [] }, // select: [{ value, label }]
  placeholder: { type: String, default: 'Not set' },
  format:      { type: Function, default: null },  // display formatter
  readonly:    { type: Boolean, default: false },
  emptyValue:  { default: null },                  // what to save when cleared ('' or null)
  suggestions: { type: Array, default: () => [] }, // text: quick picks, free text still allowed
  inputAttrs:  { type: Object, default: () => ({}) },
})

const editing = ref(false)
const draft = ref('')
const saving = ref(false)
const saved = ref(false)
const failed = ref(false)
const input = ref(null)
let savedTimer = null
const listId = useId()

const isEmpty = computed(() => props.modelValue === null || props.modelValue === undefined || props.modelValue === '')

const display = computed(() => {
  if (props.format) return props.format(props.modelValue)
  if (isEmpty.value) return ''
  if (props.type === 'select') {
    const opt = props.options.find(o => o.value === props.modelValue)
    return opt ? opt.label : String(props.modelValue)
  }
  return String(props.modelValue)
})

function normalise(v) {
  if (v === null || v === undefined) return props.emptyValue
  if (typeof v === 'string') {
    const t = props.type === 'textarea' ? v.replace(/\s+$/, '') : v.trim()
    if (t === '') return props.emptyValue
    if (props.type === 'number') return Number(t)
    return t
  }
  return v
}

async function start() {
  if (props.readonly || saving.value) return
  // Selects keep null as-is so a "Not set" option (value null) is preselected.
  draft.value = props.type === 'select' ? props.modelValue : (props.modelValue ?? '')
  failed.value = false
  editing.value = true
  await nextTick()
  input.value?.focus()
  if (props.type !== 'select' && props.type !== 'date') input.value?.select?.()
}

function cancel() {
  editing.value = false
  failed.value = false
}

async function commit() {
  if (!editing.value || saving.value) return
  const next = normalise(draft.value)
  const prev = normalise(props.modelValue)
  if (next === prev) { editing.value = false; return }
  saving.value = true
  failed.value = false
  try {
    await props.save(next)
    editing.value = false
    saved.value = true
    clearTimeout(savedTimer)
    savedTimer = setTimeout(() => { saved.value = false }, 1600)
  } catch {
    failed.value = true
    // Re-enable before focusing: a disabled input can't take focus, and without
    // focus Esc/Enter wouldn't reach the field.
    saving.value = false
    await nextTick()
    input.value?.focus()
  } finally {
    saving.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Escape') { e.stopPropagation(); cancel(); return }
  if (e.key === 'Enter') {
    if (props.type === 'textarea' && !(e.ctrlKey || e.metaKey)) return
    e.preventDefault()
    commit()
  }
}

// If the value changes from outside while not editing (another save), drop the tick.
watch(() => props.modelValue, () => { if (!editing.value) failed.value = false })
</script>

<template>
  <div :class="['ui-if', { 'is-editing': editing, 'is-readonly': readonly, 'is-failed': failed }]">
    <span v-if="label" class="ui-if__label">{{ label }}</span>

    <div v-if="editing" class="ui-if__editor">
      <select
        v-if="type === 'select'"
        ref="input"
        v-model="draft"
        class="ui-if__input"
        :disabled="saving"
        v-bind="inputAttrs"
        @change="commit"
        @blur="commit"
        @keydown="onKeydown"
      >
        <option v-for="o in options" :key="String(o.value)" :value="o.value">{{ o.label }}</option>
      </select>
      <textarea
        v-else-if="type === 'textarea'"
        ref="input"
        v-model="draft"
        class="ui-if__input ui-if__input--area"
        rows="4"
        :disabled="saving"
        v-bind="inputAttrs"
        @blur="commit"
        @keydown="onKeydown"
      ></textarea>
      <input
        v-else
        ref="input"
        v-model="draft"
        class="ui-if__input"
        :type="type"
        :disabled="saving"
        :list="suggestions.length ? listId : undefined"
        v-bind="inputAttrs"
        @blur="commit"
        @keydown="onKeydown"
      />
      <datalist v-if="suggestions.length" :id="listId">
        <option v-for="s in suggestions" :key="s" :value="s" />
      </datalist>
      <span v-if="saving" class="ui-if__spinner" aria-label="Saving"></span>
    </div>

    <button
      v-else
      type="button"
      class="ui-if__value"
      :disabled="readonly"
      :aria-label="label ? `Edit ${label}` : 'Edit'"
      @click="start"
    >
      <span :class="['ui-if__text', { 'is-empty': !display }, { 'is-multiline': type === 'textarea' }]">
        <slot name="display" :value="modelValue">{{ display || placeholder }}</slot>
      </span>
      <svg v-if="saved" class="ui-if__tick" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-label="Saved"><path d="M20 6 9 17l-5-5"/></svg>
      <svg v-else-if="!readonly" class="ui-if__pencil" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>
    </button>
  </div>
</template>

<style scoped>
.ui-if { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.ui-if__label {
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  color: var(--text-faint);
}
.ui-if__value {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  /* Bleed into the gutter so the text lines up with the label above it. */
  width: calc(100% + 16px);
  margin: 0 -8px;
  padding: 5px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text);
  font: inherit;
  font-size: var(--text-base);
  text-align: left;
  cursor: pointer;
}
.ui-if__value:hover:not(:disabled) { background: var(--bg-subtle); border-color: var(--border); }
.ui-if__value:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--primary-ring); }
.ui-if__value:disabled { cursor: default; }
.ui-if__text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.ui-if__text.is-empty { color: var(--text-faint); font-style: italic; }
.ui-if__text.is-multiline { white-space: pre-wrap; }
.ui-if__pencil { flex-shrink: 0; margin-top: 3px; color: var(--text-faint); opacity: 0; transition: opacity 0.15s; }
.ui-if__value:hover .ui-if__pencil, .ui-if__value:focus-visible .ui-if__pencil { opacity: 1; }
.ui-if__tick { flex-shrink: 0; margin-top: 3px; color: var(--success); }

.ui-if__editor { position: relative; display: flex; align-items: center; }
.ui-if__input {
  width: 100%;
  padding: 6px 30px 6px 9px;
  border: 1px solid var(--primary);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--text);
  font: inherit;
  font-size: var(--text-base);
  box-shadow: 0 0 0 3px var(--primary-ring);
  outline: none;
}
.ui-if__input--area { resize: vertical; min-height: 84px; }
.is-failed .ui-if__input { border-color: var(--danger); box-shadow: 0 0 0 3px rgba(220, 38, 38, 0.15); }
.ui-if__spinner {
  position: absolute;
  right: 9px;
  width: 13px;
  height: 13px;
  border: 2px solid var(--primary);
  border-right-color: transparent;
  border-radius: 50%;
  animation: ui-if-spin 0.7s linear infinite;
}
@keyframes ui-if-spin { to { transform: rotate(360deg); } }

/* Touch screens have no hover: always show the pencil so it's clearly editable. */
@media (hover: none) { .ui-if__pencil { opacity: 0.7; } }
</style>
