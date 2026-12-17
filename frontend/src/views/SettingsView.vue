<script setup>
import { ref, computed } from 'vue'
import TemplatesSettings      from '../components/settings/TemplatesSettings.vue'
import GeneralSettings        from '../components/settings/GeneralSettings.vue'
import ReportsSettings        from '../components/settings/ReportsSettings.vue'
import ReportTypesSettings    from '../components/settings/ReportTypesSettings.vue'
import ActionsSettings        from '../components/settings/ActionsSettings.vue'
import TranscriptionSettings  from '../components/settings/TranscriptionSettings.vue'
import EmailsSettings         from '../components/settings/EmailsSettings.vue'
import IntegrationsSettings   from '../components/settings/IntegrationsSettings.vue'
import BillingSettings        from '../components/settings/BillingSettings.vue'
import ClerkPaySettings       from '../components/settings/ClerkPaySettings.vue'
import FixedSectionsSettings   from './settings/FixedSectionsSettings.vue'
import MidtermSectionsSettings from './settings/MidtermSectionsSettings.vue'
import HeadsUpSectionsSettings from './settings/HeadsUpSectionsSettings.vue'

// One colour per sidebar group, so the groups are easy to tell apart
const GROUP_COLOURS = ['#4a6491', '#6b5b8c', '#3e7a75', '#8f6a3f', '#8c5570']

const GROUPS = [
  { label: 'Company', tabs: [
    { id: 'general', label: 'General', component: GeneralSettings },
    { id: 'reports', label: 'Reports', component: ReportsSettings },
    { id: 'report-types', label: 'Report types', component: ReportTypesSettings },
  ] },
  { label: 'Templates & sections', tabs: [
    { id: 'templates', label: 'Templates', component: TemplatesSettings },
    { id: 'fixed-sections', label: 'Fixed sections', component: FixedSectionsSettings },
    { id: 'midterm-sections', label: 'Midterm sections', component: MidtermSectionsSettings },
    { id: 'headsup-sections', label: 'Heads-up sections', component: HeadsUpSectionsSettings },
    { id: 'actions', label: 'Actions', component: ActionsSettings },
  ] },
  { label: 'Communication', tabs: [
    { id: 'emails', label: 'Emails', component: EmailsSettings },
    { id: 'integrations', label: 'Integrations', component: IntegrationsSettings },
  ] },
  { label: 'Finance', tabs: [
    { id: 'billing', label: 'Billing & invoices', component: BillingSettings },
    { id: 'clerk-pay', label: 'Clerk pay', component: ClerkPaySettings },
  ] },
  { label: 'AI', tabs: [
    { id: 'transcription', label: 'Transcription', component: TranscriptionSettings },
  ] },
]
const ALL = GROUPS.flatMap(g => g.tabs)

const saved = localStorage.getItem('settings_tab')
const activeTab = ref(ALL.some(t => t.id === saved) ? saved : 'general')
function setTab(id) { activeTab.value = id; localStorage.setItem('settings_tab', id) }
const active = computed(() => ALL.find(t => t.id === activeTab.value))
// The pane takes the colour of the sidebar group it belongs to
const groupColour = computed(() => {
  const gi = GROUPS.findIndex(g => g.tabs.some(t => t.id === activeTab.value))
  return GROUP_COLOURS[(gi < 0 ? 0 : gi) % GROUP_COLOURS.length]
})
</script>

<template>
  <div class="sv">
    <h1 class="sv-title">Settings</h1>

    <div class="sv-shell">
      <nav class="sv-rail" aria-label="Settings sections">
        <div v-for="(g, gi) in GROUPS" :key="g.label" class="sv-group" :style="{ '--g': GROUP_COLOURS[gi % GROUP_COLOURS.length] }">
          <div class="sv-group-label">{{ g.label }}</div>
          <button
            v-for="t in g.tabs" :key="t.id" type="button"
            :class="['sv-tab', { on: activeTab === t.id }]"
            :aria-current="activeTab === t.id ? 'page' : undefined"
            @click="setTab(t.id)"
          >{{ t.label }}</button>
        </div>
      </nav>

      <label class="sv-picker">
        <span>Section</span>
        <select :value="activeTab" @change="setTab($event.target.value)">
          <optgroup v-for="g in GROUPS" :key="g.label" :label="g.label">
            <option v-for="t in g.tabs" :key="t.id" :value="t.id">{{ t.label }}</option>
          </optgroup>
        </select>
      </label>

      <section class="sv-pane" :style="{ '--g': groupColour }">
        <component :is="active.component" :key="active.id" />
      </section>
    </div>
  </div>
</template>

<style scoped>
.sv { max-width: 1300px; }
.sv-title { font-size: 21px; font-weight: 700; color: var(--text); margin: 0 0 var(--space-4); }

.sv-shell { display: grid; grid-template-columns: 200px minmax(0, 1fr); background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-lg); box-shadow: var(--shadow-sm); overflow: hidden; }

.sv-rail { padding: var(--space-3) var(--space-2); border-right: 1px solid var(--border-light); background: var(--bg-subtle); display: flex; flex-direction: column; gap: var(--space-4); }
.sv-group { display: flex; flex-direction: column; gap: 1px; }
.sv-group > .sv-tab { margin-left: 4px; border-left: 2px solid var(--g); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; }
.sv-group-label { padding: 6px 10px; margin-bottom: 2px; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; color: var(--text-muted, #64748b); }
.sv-tab { text-align: left; padding: 7px 10px; border: none; border-radius: var(--radius-sm); background: none; font: inherit; font-size: var(--text-sm); font-weight: 500; color: var(--text-label); cursor: pointer; }
.sv-tab:hover { background: #fff; color: var(--text); }
.sv-tab.on { background: var(--primary-soft); color: var(--primary); font-weight: 600; }
.sv-tab:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }

.sv-picker { display: none; }

/* Page titles and main section headings, the same banners as Billing & invoices */
.sv-pane :deep(h2.set-banner) { padding: 0 0 10px; margin: 0 0 var(--space-4); border-bottom: 2px solid var(--g, var(--primary)); color: var(--text); font-size: var(--text-lg); font-weight: 600; }
.sv-pane :deep(h3.set-sub) { padding: 0 0 6px; border-bottom: 1px solid var(--border-light); font-size: var(--text-sm); font-weight: 600; text-transform: uppercase; letter-spacing: .05em; color: var(--text-label); }

.sv-pane { padding: var(--space-5) var(--space-6); min-height: 400px; min-width: 0; }

@media (max-width: 768px) {
  .sv-shell { grid-template-columns: 1fr; }
  .sv-rail { display: none; }
  .sv-picker { display: flex; flex-direction: column; gap: 4px; padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--border-light); background: var(--bg-subtle); }
  .sv-picker span { font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
  .sv-picker select { padding: 9px 10px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; }
  .sv-pane { padding: var(--space-4); }
}
</style>

<!-- Every settings page fills the pane the same way, so the banners are all one length -->
<style>
/* One type scale for every settings page, whatever each page's own styles say:
   page title 18, sub-heading 13 (capitals), card title 15, body 14, labels 13 */
.sv-pane { font-size: 14px; line-height: 1.5; }
.sv-pane h2.set-banner, .sv-pane .bs-sec > h2, .sv-pane .settings-section > h2.set-banner { font-size: 18px !important; font-weight: 600 !important; line-height: 1.3; margin: 0 0 16px !important; padding: 0 0 10px !important; border-radius: 0 !important; background: none !important; color: var(--text) !important; border-bottom: 2px solid var(--g, var(--primary)) !important; }
.sv-pane h3.set-sub, .sv-pane h3.sub { font-size: 13px !important; font-weight: 600 !important; text-transform: uppercase; letter-spacing: .05em; color: var(--text-label) !important; background: none !important; border: none !important; border-bottom: 1px solid var(--border-light) !important; border-radius: 0 !important; padding: 0 0 6px !important; margin: 20px 0 12px !important; }
.sv-pane h3:not(.set-sub):not(.sub) { font-size: 15px; font-weight: 600; color: var(--text); }
.sv-pane p, .sv-pane td, .sv-pane th, .sv-pane li { font-size: 14px; }
.sv-pane input:not([type=checkbox]):not([type=radio]):not([type=color]), .sv-pane select, .sv-pane textarea { font-size: 14px !important; }
.sv-pane label { font-size: 13px; }
.sv-pane .hh-pop { font-size: 13px; }
.sv-pane > * { width: 100%; max-width: none !important; box-sizing: border-box; }
.sv-pane .section-header, .sv-pane .fs-header { flex-wrap: wrap; }
.sv-pane .section-header > div:first-child, .sv-pane .fs-header > div:first-child { flex: 1 1 100%; min-width: 0; }
.sv-pane .section-header > :not(:first-child), .sv-pane .fs-header > :not(:first-child) { margin-left: auto; }
.sv-pane h2.set-banner { display: block; width: 100%; box-sizing: border-box; }
</style>
