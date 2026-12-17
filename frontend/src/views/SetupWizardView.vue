<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../services/api'

const router = useRouter()
const status = ref(null)
const loading = ref(true)
const error = ref('')

// Where each step is done: a page, optionally a Settings tab to open first
const WHERE = {
  company:    { path: '/settings', tab: 'general',  button: 'Open company settings' },
  billing:    { path: '/settings', tab: 'billing',  button: 'Open billing settings' },
  report_types: { path: '/settings', tab: 'report-types', button: 'Add report types' },
  fees:       { path: '/settings', tab: 'billing',  button: 'Set your fees' },
  template:   { path: '/settings/templates/new',    button: 'Create a template' },
  team:       { path: '/users',                     button: 'Open users' },
  client:     { path: '/clients',                   button: 'Add a client' },
  property:   { path: '/properties',                button: 'Add a property' },
  inspection: { path: '/inspections',               button: 'Book an inspection' },
}

async function load() {
  loading.value = true
  try { status.value = await api.getSetupStatus() }
  catch { error.value = 'Could not load your setup progress. Please try again.' }
  finally { loading.value = false }
}

const steps = computed(() => status.value?.steps || [])
const nextId = computed(() => steps.value.find(s => !s.done)?.id)
const percent = computed(() => status.value?.total ? Math.round(status.value.done / status.value.total * 100) : 0)

function go(step) {
  const w = WHERE[step.id]
  if (!w) return
  if (w.tab) localStorage.setItem('settings_tab', w.tab)
  router.push(w.path)
}

onMounted(load)
</script>

<template>
  <div class="sw">
    <h1 class="sw-title">Setup Wizard</h1>

    <div v-if="loading" class="sw-note">Loading…</div>
    <div v-else-if="error" class="sw-note bad" role="alert">{{ error }}</div>

    <template v-else-if="status">
      <div v-if="status.complete" class="sw-done">
        Everything is set up. This wizard has been removed from the menu.
      </div>

      <template v-else>
        <p class="sw-intro">
          Work through these essentials and InspectPro is ready to use. Each step ticks itself off as soon as it is done.
        </p>

        <div class="sw-progress" role="progressbar" :aria-valuenow="percent" aria-valuemin="0" aria-valuemax="100">
          <div class="sw-bar"><div class="sw-fill" :style="{ width: percent + '%' }"></div></div>
          <span>{{ status.done }} of {{ status.total }} done</span>
        </div>

        <ol class="sw-steps">
          <li v-for="(s, i) in steps" :key="s.id" :class="['sw-step', { done: s.done, next: s.id === nextId }]">
            <span class="sw-num">{{ s.done ? '✓' : i + 1 }}</span>
            <div class="sw-body">
              <div class="sw-name">
                {{ s.title }}
                <span v-if="s.id === nextId" class="sw-tag">Next</span>
              </div>
              <p>{{ s.help }}</p>
            </div>
            <button type="button" :class="['sw-btn', { primary: s.id === nextId }]" @click="go(s)">
              {{ s.done ? 'Review' : WHERE[s.id]?.button || 'Open' }}
            </button>
          </li>
        </ol>

        <button type="button" class="sw-refresh" @click="load">Check again</button>
      </template>
    </template>
  </div>
</template>

<style scoped>
.sw { max-width: 900px; }
.sw-title { font-size: 21px; font-weight: 700; color: var(--text); margin: 0 0 var(--space-4); }
.sw-intro { color: var(--text-label); margin: 0 0 var(--space-4); }
.sw-note { padding: 12px 14px; border-radius: var(--radius-sm); background: var(--bg-subtle); color: var(--text-label); }
.sw-note.bad { background: #fef2f2; color: #b91c1c; }
.sw-done { padding: 16px 18px; border-radius: var(--radius-sm); background: #dcfce7; color: #166534; font-weight: 600; }

.sw-progress { display: flex; align-items: center; gap: 12px; margin-bottom: var(--space-4); font-size: var(--text-sm); font-weight: 600; color: var(--text-label); }
.sw-bar { flex: 1; height: 10px; border-radius: 99px; background: #e2e8f0; overflow: hidden; }
.sw-fill { height: 100%; background: var(--primary); border-radius: 99px; transition: width .3s; }

.sw-steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.sw-step { display: flex; align-items: center; gap: 14px; padding: 14px 16px; background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-md, 10px); }
.sw-step.next { border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-soft); }
.sw-step.done { background: var(--bg-subtle); }
.sw-num { flex: 0 0 30px; height: 30px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 14px; background: #e2e8f0; color: #475569; }
.sw-step.done .sw-num { background: #16a34a; color: #fff; }
.sw-step.next .sw-num { background: var(--primary); color: #fff; }
.sw-body { flex: 1; min-width: 0; }
.sw-name { font-weight: 700; color: var(--text); display: flex; align-items: center; gap: 8px; }
.sw-step.done .sw-name { color: var(--text-label); }
.sw-body p { margin: 2px 0 0; font-size: var(--text-sm); color: var(--text-label); }
.sw-tag { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; padding: 2px 8px; border-radius: 99px; background: var(--primary-soft); color: var(--primary); }
.sw-btn { flex-shrink: 0; padding: 8px 14px; border-radius: var(--radius-sm); border: 1px solid var(--border-input, #cbd5e1); background: #fff; font: inherit; font-size: var(--text-sm); font-weight: 600; color: var(--text); cursor: pointer; }
.sw-btn.primary { background: var(--primary); border-color: var(--primary); color: #fff; }
.sw-refresh { margin-top: var(--space-4); background: none; border: none; color: var(--primary); font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; padding: 0; }
@media (max-width: 640px) { .sw-step { flex-wrap: wrap; } .sw-btn { width: 100%; } }
</style>
