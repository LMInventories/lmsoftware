<script>
// Shared across instances: which modals are open, newest last, so Esc and
// the body scroll lock only act for the top one.
const openStack = []
</script>

<script setup>
// The one modal. Centered dialog on desktop, bottom sheet on phones (≤768px).
//   <BaseModal v-model="showX" title="Edit deposit">
//     …body…
//     <template #footer>
//       <BaseButton @click="showX = false">Cancel</BaseButton>
//       <BaseButton variant="primary" @click="save">Save</BaseButton>
//     </template>
//   </BaseModal>
// Closes ONLY from inside: the × button or a button that sets v-model false (Cancel, Save...).
// Clicking the backdrop or pressing Esc never closes it, so nothing typed is lost by accident.
import { watch, onBeforeUnmount, ref, nextTick, useSlots, useId } from 'vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title:      { type: String, default: '' },
  size:       { type: String, default: 'md' }, // sm 420 | md 560 | lg 760 | xl 1000
  persistent: { type: Boolean, default: false }, // kept for existing callers; modals are always rigid now
})
const emit = defineEmits(['update:modelValue', 'close'])
const slots = useSlots()
const titleId = useId()
const panel = ref(null)
const token = Symbol('modal')
let lastFocus = null

function close() {
  emit('update:modelValue', false)
  emit('close')
}

function onKey(e) {
  // Esc deliberately does nothing: only the ×, Cancel or a confirm button closes a dialog.
  if (e.key !== 'Escape' || openStack[openStack.length - 1] !== token) return
  e.stopPropagation()
}

function onOpen() {
  openStack.push(token)
  lastFocus = document.activeElement
  document.body.style.overflow = 'hidden'
  document.addEventListener('keydown', onKey)
  nextTick(() => {
    const first = panel.value?.querySelector('[autofocus], input, select, textarea')
    ;(first || panel.value)?.focus({ preventScroll: true })
  })
}

function onClosed() {
  const i = openStack.indexOf(token)
  if (i === -1) return
  openStack.splice(i, 1)
  if (!openStack.length) document.body.style.overflow = ''
  document.removeEventListener('keydown', onKey)
  if (lastFocus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true })
}

watch(() => props.modelValue, v => (v ? onOpen() : onClosed()), { immediate: true })
onBeforeUnmount(onClosed)
</script>

<template>
  <Teleport to="body">
    <Transition name="ui-modal">
      <div
        v-if="modelValue"
        class="ui-modal-overlay"
      >
        <div
          ref="panel"
          :class="['ui-modal', `ui-modal--${size}`]"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="title ? titleId : undefined"
          tabindex="-1"
        >
          <header v-if="title || slots.header" class="ui-modal__header">
            <slot name="header">
              <h2 :id="titleId" class="ui-modal__title">{{ title }}</h2>
            </slot>
            <button type="button" class="ui-modal__close" aria-label="Close" @click="close">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>
            </button>
          </header>
          <div class="ui-modal__body"><slot /></div>
          <footer v-if="slots.footer" class="ui-modal__footer"><slot name="footer" /></footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.ui-modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-5);
  background: rgba(15, 23, 42, 0.45);
}
.ui-modal {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-height: 90vh;
  background: var(--surface);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  outline: none;
}
.ui-modal--sm { max-width: 420px; }
.ui-modal--md { max-width: 560px; }
.ui-modal--lg { max-width: 760px; }
.ui-modal--xl { max-width: 1000px; }

.ui-modal__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--border-light);
}
.ui-modal__title { margin: 0; font-size: 17px; font-weight: 700; color: var(--text); }
.ui-modal__close {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  margin-right: -6px;
  border: none;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text-faint);
  cursor: pointer;
}
.ui-modal__close:hover { background: var(--border-light); color: var(--text); }
.ui-modal__body { padding: var(--space-5); overflow-y: auto; }
.ui-modal__footer {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  border-top: 1px solid var(--border-light);
}

.ui-modal-enter-active, .ui-modal-leave-active { transition: opacity 0.15s; }
.ui-modal-enter-active .ui-modal, .ui-modal-leave-active .ui-modal { transition: transform 0.18s ease-out; }
.ui-modal-enter-from, .ui-modal-leave-to { opacity: 0; }
.ui-modal-enter-from .ui-modal, .ui-modal-leave-to .ui-modal { transform: translateY(8px) scale(0.98); }

/* Phones: bottom sheet */
@media (max-width: 768px) {
  .ui-modal-overlay { align-items: flex-end; padding: 0; }
  .ui-modal,
  .ui-modal--sm, .ui-modal--md, .ui-modal--lg, .ui-modal--xl {
    max-width: none;
    max-height: 92vh;
    border-radius: 16px 16px 0 0;
    padding-bottom: env(safe-area-inset-bottom);
  }
  .ui-modal-enter-from .ui-modal, .ui-modal-leave-to .ui-modal { transform: translateY(100%); }
  .ui-modal__footer { flex-wrap: wrap; }
  .ui-modal__footer > * { flex: 1; }
}
</style>
