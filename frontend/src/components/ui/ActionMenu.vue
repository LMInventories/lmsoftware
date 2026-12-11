<script setup>
// "⋯ More" dropdown for secondary actions. On phones it opens as a bottom sheet.
//   <ActionMenu :items="[
//     { label: 'Share PDF', icon: '📤', onClick: openShare },
//     { divider: true },
//     { label: 'Delete', danger: true, onClick: remove },
//     { label: 'Admin thing', hidden: !isAdmin, onClick: … },
//   ]" />
// `label` sets the trigger text (default: just "⋯"). Items with `hidden: true` are
// skipped; if nothing is left, the menu doesn't render at all.
import { ref, computed, nextTick, onBeforeUnmount, useId } from 'vue'

const props = defineProps({
  items: { type: Array, required: true },
  label: { type: String, default: '' },
  ariaLabel: { type: String, default: 'More actions' },
  align: { type: String, default: 'right' }, // right | left edge of the trigger
  size:  { type: String, default: 'md' },    // md | sm trigger
})

const open = ref(false)
const trigger = ref(null)
const menu = ref(null)
const pos = ref({})
const menuId = useId()

const visibleItems = computed(() => {
  const list = props.items.filter(i => i && !i.hidden)
  // Drop leading/trailing/double dividers left behind by hidden items.
  return list.filter((it, idx) =>
    !it.divider || (idx > 0 && idx < list.length - 1 && !list[idx - 1].divider))
})

const isPhone = () => window.matchMedia('(max-width: 768px)').matches

function place() {
  if (!trigger.value || isPhone()) { pos.value = {}; return }
  const r = trigger.value.getBoundingClientRect()
  const menuH = menu.value?.offsetHeight || 240
  const below = window.innerHeight - r.bottom
  const top = below < menuH + 12 && r.top > menuH + 12 ? r.top - menuH - 4 : r.bottom + 4
  pos.value = props.align === 'left'
    ? { top: `${top}px`, left: `${Math.max(8, r.left)}px` }
    : { top: `${top}px`, right: `${Math.max(8, window.innerWidth - r.right)}px` }
}

function onDocDown(e) {
  if (menu.value?.contains(e.target) || trigger.value?.contains(e.target)) return
  close()
}
function onKey(e) {
  if (e.key === 'Escape') { close(); trigger.value?.focus() }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    const btns = [...(menu.value?.querySelectorAll('button:not(:disabled)') || [])]
    const i = btns.indexOf(document.activeElement)
    const next = e.key === 'ArrowDown' ? (i + 1) % btns.length : (i - 1 + btns.length) % btns.length
    btns[next]?.focus()
  }
}
function onViewportChange(e) {
  // Scrolling inside the menu itself is fine; anything else closes it.
  if (e?.type === 'scroll' && menu.value?.contains(e.target)) return
  close()
}

async function toggle() {
  if (open.value) { close(); return }
  open.value = true
  await nextTick()
  place()
  document.addEventListener('mousedown', onDocDown)
  document.addEventListener('touchstart', onDocDown, { passive: true })
  document.addEventListener('keydown', onKey)
  window.addEventListener('scroll', onViewportChange, true)
  window.addEventListener('resize', onViewportChange)
  menu.value?.querySelector('button:not(:disabled)')?.focus({ preventScroll: true })
}

function close() {
  if (!open.value) return
  open.value = false
  document.removeEventListener('mousedown', onDocDown)
  document.removeEventListener('touchstart', onDocDown)
  document.removeEventListener('keydown', onKey)
  window.removeEventListener('scroll', onViewportChange, true)
  window.removeEventListener('resize', onViewportChange)
}

function run(item) {
  if (item.disabled) return
  close()
  item.onClick?.()
}

onBeforeUnmount(close)
</script>

<template>
  <div v-if="visibleItems.length" class="ui-am">
    <button
      ref="trigger"
      type="button"
      :class="['ui-am__trigger', `ui-am__trigger--${size}`, { 'is-open': open, 'has-label': label }]"
      :aria-label="label ? undefined : ariaLabel"
      aria-haspopup="menu"
      :aria-expanded="open"
      :aria-controls="open ? menuId : undefined"
      @click="toggle"
    >
      <span v-if="label">{{ label }}</span>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>
    </button>

    <Teleport to="body">
      <div v-if="open" class="ui-am__backdrop" aria-hidden="true"></div>
      <div v-if="open" :id="menuId" ref="menu" class="ui-am__menu" role="menu" :style="pos">
        <template v-for="(item, i) in visibleItems" :key="i">
          <div v-if="item.divider" class="ui-am__divider" role="separator"></div>
          <button
            v-else
            type="button"
            role="menuitem"
            :class="['ui-am__item', { 'is-danger': item.danger }]"
            :disabled="item.disabled"
            :title="item.title"
            @click="run(item)"
          >
            <span v-if="item.icon" class="ui-am__icon" aria-hidden="true">{{ item.icon }}</span>
            <span>{{ item.label }}</span>
          </button>
        </template>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.ui-am { display: inline-flex; }
.ui-am__trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--text-muted);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s;
}
.ui-am__trigger--md { height: 38px; min-width: 38px; padding: 0 10px; font-size: var(--text-base); }
.ui-am__trigger--sm { height: 30px; min-width: 30px; padding: 0 7px; font-size: var(--text-sm); border-radius: var(--radius-sm); }
.ui-am__trigger.has-label { padding: 0 12px; }
.ui-am__trigger:hover, .ui-am__trigger.is-open { background: var(--bg-subtle); border-color: var(--border-input); color: var(--text); }
.ui-am__trigger:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--primary-ring); }

.ui-am__backdrop { display: none; }
.ui-am__menu {
  position: fixed;
  z-index: 1100;
  min-width: 200px;
  max-width: 300px;
  padding: 6px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
}
.ui-am__item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 9px 12px;
  border: none;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--text);
  font: inherit;
  font-size: var(--text-base);
  text-align: left;
  cursor: pointer;
}
.ui-am__item:hover:not(:disabled), .ui-am__item:focus-visible { background: var(--bg-page); outline: none; }
.ui-am__item:disabled { opacity: 0.45; cursor: not-allowed; }
.ui-am__item.is-danger { color: var(--danger); }
.ui-am__item.is-danger:hover:not(:disabled) { background: var(--danger-soft); }
.ui-am__icon { width: 18px; text-align: center; flex-shrink: 0; }
.ui-am__divider { height: 1px; margin: 5px 4px; background: var(--border-light); }

/* Phones: bottom sheet */
@media (max-width: 768px) {
  .ui-am__backdrop { display: block; position: fixed; inset: 0; z-index: 1099; background: rgba(15, 23, 42, 0.45); }
  .ui-am__menu {
    top: auto !important;
    left: 0 !important;
    right: 0 !important;
    bottom: 0;
    max-width: none;
    max-height: 80vh;
    overflow-y: auto;
    padding: 10px 10px calc(10px + env(safe-area-inset-bottom));
    border-radius: 16px 16px 0 0;
  }
  .ui-am__item { padding: 14px 14px; font-size: 15px; }
}
</style>
