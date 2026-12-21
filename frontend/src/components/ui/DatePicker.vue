<script setup>
// A calendar popup. v-model is an ISO date string ('YYYY-MM-DD', or '' for none).
//   <DatePicker v-model="form.date" />                      a field showing DD/MM/YYYY (variant 'field')
//   <DatePicker variant="icon" :model-value="d" @update:model-value="..." />   just the calendar button
// The whole button opens it. At the top: arrows to step between months, plus month and year
// dropdowns so a date years back is two clicks. Weeks start on Monday. Esc or a click outside
// closes the calendar only (never a dialog behind it).
import { ref, computed, nextTick, onBeforeUnmount } from 'vue'

const props = defineProps({
  modelValue:  { type: String, default: '' },
  variant:     { type: String, default: 'field' },     // 'field' | 'icon'
  min:         { type: String, default: '' },
  max:         { type: String, default: '' },
  placeholder: { type: String, default: 'DD/MM/YYYY' },
  disabled:    { type: Boolean, default: false },
  title:       { type: String, default: 'Pick from calendar' },
})
const emit = defineEmits(['update:modelValue', 'change'])

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const DAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

const pad = n => String(n).padStart(2, '0')
const iso = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`
function parse(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || '')
  return m ? { y: +m[1], m: +m[2] - 1, d: +m[3] } : null
}
const todayIso = () => { const t = new Date(); return iso(t.getFullYear(), t.getMonth(), t.getDate()) }

const open = ref(false)
const trigger = ref(null)
const pop = ref(null)
const style = ref({})
const viewY = ref(new Date().getFullYear())
const viewM = ref(new Date().getMonth())

const shown = computed(() => {
  const p = parse(props.modelValue)
  return p ? `${pad(p.d)}/${pad(p.m + 1)}/${p.y}` : ''
})

const years = computed(() => {
  const now = new Date().getFullYear()
  const lo = Math.min(parse(props.min)?.y ?? now - 100, viewY.value)
  const hi = Math.max(parse(props.max)?.y ?? now + 10, viewY.value)
  const out = []
  for (let y = hi; y >= lo; y--) out.push(y)           // newest first
  return out
})

const cells = computed(() => {
  const first = new Date(viewY.value, viewM.value, 1)
  const lead = (first.getDay() + 6) % 7                  // Monday = 0
  const days = new Date(viewY.value, viewM.value + 1, 0).getDate()
  const out = []
  for (let i = 0; i < lead; i++) out.push(null)
  for (let d = 1; d <= days; d++) {
    const v = iso(viewY.value, viewM.value, d)
    out.push({ d, v, off: Boolean((props.min && v < props.min) || (props.max && v > props.max)) })
  }
  return out
})

function step(delta) {
  let m = viewM.value + delta, y = viewY.value
  if (m < 0) { m = 11; y-- } else if (m > 11) { m = 0; y++ }
  viewM.value = m; viewY.value = y
}

function place() {
  const r = trigger.value?.getBoundingClientRect()
  if (!r) return
  const w = 280, h = pop.value?.offsetHeight || 330
  let left = Math.min(Math.max(8, r.left), window.innerWidth - w - 8)
  let top = r.bottom + 6
  if (top + h > window.innerHeight - 8 && r.top - h - 6 > 8) top = r.top - h - 6
  style.value = { left: `${left}px`, top: `${top}px` }
}

function onDocDown(e) {
  if (pop.value?.contains(e.target) || trigger.value?.contains(e.target)) return
  close()
}
function onKey(e) {
  if (e.key !== 'Escape') return
  e.stopPropagation()
  close()
  trigger.value?.focus()
}

async function toggle() {
  if (props.disabled) return
  if (open.value) return close()
  const p = parse(props.modelValue) || parse(todayIso())
  viewY.value = p.y; viewM.value = p.m
  open.value = true
  await nextTick()
  place()
  document.addEventListener('mousedown', onDocDown)
  document.addEventListener('keydown', onKey, true)
  window.addEventListener('resize', place)
  window.addEventListener('scroll', place, true)
}
function close() {
  open.value = false
  document.removeEventListener('mousedown', onDocDown)
  document.removeEventListener('keydown', onKey, true)
  window.removeEventListener('resize', place)
  window.removeEventListener('scroll', place, true)
}
onBeforeUnmount(close)

function pick(v) {
  emit('update:modelValue', v)
  emit('change', v)
  close()
}
</script>

<template>
  <button
    ref="trigger"
    type="button"
    :class="variant === 'icon' ? 'dp-icon' : 'dp-field'"
    :disabled="disabled"
    :title="title"
    :aria-label="variant === 'icon' ? title : undefined"
    aria-haspopup="dialog"
    :aria-expanded="open"
    @click="toggle"
  >
    <template v-if="variant === 'field'">
      <span :class="{ 'dp-placeholder': !shown }">{{ shown || placeholder }}</span>
    </template>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true" style="flex-shrink:0">
      <rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>
    </svg>
  </button>

  <Teleport to="body">
    <div v-if="open" ref="pop" class="dp-pop" :style="style" role="dialog" aria-label="Choose a date">
      <div class="dp-head">
        <button type="button" class="dp-arrow" aria-label="Previous month" @click="step(-1)">‹</button>
        <select v-model.number="viewM" class="dp-select dp-month" aria-label="Month">
          <option v-for="(n, i) in MONTHS" :key="n" :value="i">{{ n }}</option>
        </select>
        <select v-model.number="viewY" class="dp-select dp-year" aria-label="Year">
          <option v-for="y in years" :key="y" :value="y">{{ y }}</option>
        </select>
        <button type="button" class="dp-arrow" aria-label="Next month" @click="step(1)">›</button>
      </div>
      <div class="dp-grid dp-dow"><span v-for="d in DAYS" :key="d">{{ d }}</span></div>
      <div class="dp-grid">
        <template v-for="(c, i) in cells" :key="i">
          <span v-if="!c" />
          <button v-else type="button" class="dp-day"
                  :class="{ 'is-sel': c.v === modelValue, 'is-today': c.v === todayIso() }"
                  :disabled="c.off" @click="pick(c.v)">{{ c.d }}</button>
        </template>
      </div>
      <div class="dp-foot">
        <button type="button" class="dp-link" :disabled="Boolean((min && todayIso() < min) || (max && todayIso() > max))" @click="pick(todayIso())">Today</button>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
:where(.dp-icon) {
  display: inline-flex; align-items: center; justify-content: center; width: 36px; height: 36px; padding: 0;
  border: 1.5px solid #e2e8f0; border-radius: 7px; background: #f8fafc; color: #64748b; cursor: pointer; flex-shrink: 0;
}
:where(.dp-icon:hover:not(:disabled)) { border-color: #6366f1; background: #eef2ff; color: #6366f1; }
:where(.dp-field) {
  display: inline-flex; align-items: center; justify-content: space-between; gap: 8px; min-width: 140px; padding: 8px 10px;
  border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: inherit; font: inherit; text-align: left; cursor: pointer;
}
:where(.dp-field:disabled, .dp-icon:disabled) { opacity: .55; cursor: default; }
.dp-placeholder { color: #94a3b8; }

.dp-pop {
  position: fixed; z-index: 2000000; width: 280px; padding: 12px; box-sizing: border-box;
  background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; box-shadow: 0 12px 32px rgba(15, 23, 42, .18);
  font-family: inherit; color: #1e293b;
}
.dp-head { display: flex; align-items: center; gap: 6px; margin-bottom: 10px; }
.dp-arrow { width: 30px; height: 30px; flex-shrink: 0; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; font-size: 18px; line-height: 1; color: #475569; cursor: pointer; }
.dp-arrow:hover { background: #eef2ff; border-color: #6366f1; color: #6366f1; }
.dp-select { height: 30px; min-width: 0; padding: 0 4px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; font: inherit; font-size: 13px; font-weight: 600; color: inherit; cursor: pointer; }
.dp-month { flex: 1; }
.dp-year { width: 72px; }
.dp-grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px; }
.dp-dow { margin-bottom: 4px; }
.dp-dow span { text-align: center; font-size: 11px; font-weight: 600; color: #94a3b8; }
.dp-day { height: 34px; border: none; border-radius: 6px; background: none; font: inherit; font-size: 13px; color: inherit; cursor: pointer; }
.dp-day:hover:not(:disabled) { background: #eef2ff; }
.dp-day.is-today { box-shadow: inset 0 0 0 1px #6366f1; }
.dp-day.is-sel { background: #6366f1; color: #fff; font-weight: 700; }
.dp-day:disabled { color: #cbd5e1; cursor: default; }
.dp-foot { display: flex; justify-content: flex-end; margin-top: 8px; }
.dp-link { border: none; background: none; font: inherit; font-size: 13px; font-weight: 600; color: #6366f1; cursor: pointer; }
.dp-link:disabled { color: #cbd5e1; cursor: default; }
</style>
