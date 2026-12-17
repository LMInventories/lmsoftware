<script setup>
import { ref } from 'vue'
// A small "?" that shows its explanation on hover, keyboard focus or tap, so headers stay clean.
const open = ref(false)
</script>

<template>
  <span class="hh" @mouseenter="open = true" @mouseleave="open = false">
    <button type="button" class="hh-btn" aria-label="More information" :aria-expanded="open"
            @focus="open = true" @blur="open = false" @click.stop="open = !open" @keydown.esc="open = false">?</button>
    <span v-show="open" class="hh-pop" role="tooltip"><slot /></span>
  </span>
</template>

<style scoped>
.hh { position: relative; display: inline-flex; vertical-align: middle; margin-left: 8px; }
.hh-btn { width: 20px; height: 20px; padding: 0; border-radius: 50%; border: 1px solid #94a3b8; background: #fff; color: #64748b; font: inherit; font-size: 12px; font-weight: 600; line-height: 1; cursor: help; }
.hh-btn:hover, .hh-btn:focus-visible { border-color: #334155; color: #334155; outline: none; }
.hh-pop { position: absolute; z-index: 30; top: calc(100% + 8px); left: -8px; width: max-content; max-width: min(340px, 80vw); padding: 10px 12px; border-radius: 6px; background: #1e293b; color: #f1f5f9; font-size: 13px; font-weight: 400; line-height: 1.45; text-align: left; text-transform: none; letter-spacing: 0; box-shadow: 0 6px 20px rgba(15, 23, 42, .25); white-space: normal; }
</style>
