<script setup>
// The one button. Variants: primary | secondary | ghost | danger. Sizes: sm | md.
// Any other attribute (@click, title, aria-*) passes straight to the <button>.
defineProps({
  variant:  { type: String, default: 'secondary' },
  size:     { type: String, default: 'md' },
  type:     { type: String, default: 'button' },
  loading:  { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  block:    { type: Boolean, default: false },
})
</script>

<template>
  <button
    :type="type"
    :class="['ui-btn', `ui-btn--${variant}`, `ui-btn--${size}`, { 'ui-btn--block': block, 'is-loading': loading }]"
    :disabled="disabled || loading"
    :aria-busy="loading || undefined"
  >
    <span v-if="loading" class="ui-btn__spinner" aria-hidden="true"></span>
    <slot />
  </button>
</template>

<style scoped>
.ui-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid transparent;
  border-radius: var(--radius);
  font: inherit;
  font-weight: 600;
  line-height: 1.2;
  white-space: nowrap;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s, color 0.15s, box-shadow 0.15s;
}
.ui-btn:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--primary-ring); }
.ui-btn:disabled { opacity: 0.55; cursor: not-allowed; }

.ui-btn--md { padding: 9px 16px; font-size: var(--text-base); }
.ui-btn--sm { padding: 6px 11px; font-size: var(--text-sm); border-radius: var(--radius-sm); }
.ui-btn--block { display: flex; width: 100%; }

.ui-btn--primary { background: var(--primary); color: #fff; }
.ui-btn--primary:hover:not(:disabled) { background: var(--primary-hover); }

.ui-btn--secondary { background: var(--surface); color: var(--text-label); border-color: var(--border); }
.ui-btn--secondary:hover:not(:disabled) { background: var(--bg-subtle); border-color: var(--border-input); color: var(--text); }

.ui-btn--ghost { background: transparent; color: var(--text-muted); }
.ui-btn--ghost:hover:not(:disabled) { background: var(--border-light); color: var(--text); }

.ui-btn--danger { background: var(--danger-soft); color: var(--danger-hover); }
.ui-btn--danger:hover:not(:disabled) { background: #fecaca; }

.ui-btn__spinner {
  width: 13px;
  height: 13px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: ui-spin 0.7s linear infinite;
}
@keyframes ui-spin { to { transform: rotate(360deg); } }
</style>
