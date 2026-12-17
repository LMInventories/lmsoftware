<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../services/api'

const saving      = ref(false)
const saved       = ref(false)
const apiStatus   = ref({ openai: null, anthropic: null })
const usage       = ref(null)
const usagePeriod = ref(30)
const usageLoading = ref(false)
const expandedInsp = ref(new Set())

// A company's own server (not L&M's): this page shows its AI access and what transcription costs it
const platformInfo = ref({})
const customer = computed(() => !!platformInfo.value.customer)
async function loadPlatform() {
  try { platformInfo.value = (await api.getPlatformStatus()).data || {} } catch {}
}
const rateTip = computed(() => {
  const rate = usage.value?.billing?.rate_per_min_gbp
  if (rate === undefined || rate === null) return 'Rate not set yet'
  const per = rate < 1 ? `${+(rate * 100).toFixed(2)}p` : `£${rate.toFixed(2)}`
  return `Billed at ${per} per minute`
})
const aiAccess = computed(() => {
  const p = platformInfo.value
  if (!p.linked) return { ok: false, text: 'Not connected to InspectPro yet' }
  return p.ai_enabled
    ? { ok: true,  text: 'Included in your plan' }
    : { ok: false, text: 'Not included in your plan. Contact InspectPro to add it.' }
})

const settings = ref({
  turnaroundTime: '24',
  typistNotes: '',
})

async function checkApiKeys() {
  try {
    const res = await api.getTranscribeStatus()
    apiStatus.value = res.data
  } catch {}
}

async function loadUsage() {
  usageLoading.value = true
  try {
    const res = await api.getTranscribeUsage(usagePeriod.value)
    usage.value = res.data
    expandedInsp.value = new Set()
  } catch {}
  finally { usageLoading.value = false }
}

async function saveSettings() {
  saving.value = true
  try {
    await api.post('/api/settings', { transcription: settings.value })
    saved.value = true
    setTimeout(() => { saved.value = false }, 2500)
  } catch { alert('Failed to save settings') }
  finally { saving.value = false }
}

function formatGBP(val) {
  if (val === undefined || val === null) return '£0.00'
  if (val < 0.01) return `£${val.toFixed(4)}`
  return `£${val.toFixed(2)}`
}

function formatDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

function toggleInsp(id) {
  const s = new Set(expandedInsp.value)
  if (s.has(id)) s.delete(id)
  else s.add(id)
  expandedInsp.value = s
}

onMounted(() => { loadPlatform(); checkApiKeys(); loadUsage() })
</script>

<template>
  <div class="settings-section">
    <h2 class="set-banner">Transcription Settings</h2>
    <p v-if="!customer" class="section-description">
      Configure AI and human typist settings. The AI Typist uses OpenAI Whisper for transcription
      and Claude for intelligent report filling.
    </p>

    <!-- Company view: AI access banner + two cost tiles -->
    <template v-if="customer">
      <div class="ai-banner" :class="aiAccess.ok ? 'on' : 'off'">
        {{ aiAccess.ok ? 'AI Transcription Enabled' : 'AI Transcription Disabled - Contact Billing to Activate' }}
      </div>

      <div class="cost-tiles">
        <div class="cost-tile">
          <span class="tile-label">AI Transcription Costs</span>
          <span class="tile-value">{{ usage && usage.billing ? formatGBP(usage.billing.billed_gbp) : '£0.00' }}</span>
          <span class="tile-tip">{{ rateTip }}</span>
          <span class="tile-period">
            <select v-model="usagePeriod" @change="loadUsage" class="period-select">
              <option :value="7">Last 7 days</option>
              <option :value="30">Last 30 days</option>
              <option :value="90">Last 90 days</option>
              <option :value="365">Last 12 months</option>
            </select>
          </span>
        </div>
        <div class="cost-tile">
          <span class="tile-label">Human Transcription Costs</span>
          <span class="tile-value tile-text">Billed outside of InspectPro</span>
        </div>
      </div>
    </template>

    <!-- API Key Status -->
    <div v-if="!customer" class="api-status-panel">
      <h3 class="set-sub">AI Service Status</h3>
      <div class="api-status-grid">
        <div class="api-status-item" :class="apiStatus.openai">
          <span class="api-status-icon">
            <span v-if="apiStatus.openai === 'ok'">✅</span>
            <span v-else-if="apiStatus.openai === 'missing'">❌</span>
            <span v-else>⏳</span>
          </span>
          <div class="api-status-body">
            <strong>OpenAI Whisper</strong>
            <p>Audio transcription</p>
            <p v-if="apiStatus.openai === 'missing'" class="status-error">
              Set <code>OPENAI_API_KEY</code> in Render environment variables
            </p>
          </div>
          <a href="https://platform.openai.com/usage" target="_blank" rel="noopener" class="billing-btn">View Billing ↗</a>
        </div>
        <div class="api-status-item" :class="apiStatus.anthropic">
          <span class="api-status-icon">
            <span v-if="apiStatus.anthropic === 'ok'">✅</span>
            <span v-else-if="apiStatus.anthropic === 'missing'">❌</span>
            <span v-else>⏳</span>
          </span>
          <div class="api-status-body">
            <strong>Claude (Anthropic)</strong>
            <p>Intelligent field filling</p>
            <p v-if="apiStatus.anthropic === 'missing'" class="status-error">
              Set <code>ANTHROPIC_API_KEY</code> in Render environment variables
            </p>
          </div>
          <a href="https://console.anthropic.com/settings/billing" target="_blank" rel="noopener" class="billing-btn">View Billing ↗</a>
        </div>
      </div>
      <p class="api-hint">API keys are configured in <strong>Render → Your Service → Environment</strong> and are never exposed to the browser.</p>
    </div>

    <!-- Usage & Cost Tracker -->
    <div v-if="!customer" class="usage-panel">
      <div class="usage-header">
        <h3 class="set-sub">Usage &amp; Cost Estimate</h3>
        <div class="usage-period">
          <label>Period:</label>
          <select v-model="usagePeriod" @change="loadUsage" class="period-select">
            <option :value="7">Last 7 days</option>
            <option :value="30">Last 30 days</option>
            <option :value="90">Last 90 days</option>
            <option :value="365">Last 12 months</option>
          </select>
        </div>
      </div>

      <div v-if="usageLoading" class="usage-loading">Loading usage data…</div>

      <div v-else-if="usage">
        <!-- This company's rate, set by InspectPro (only when linked to the platform) -->
        <div v-if="usage.billing" class="billing-panel">
          <div><span class="billing-label">Your rate</span><strong>{{ formatGBP(usage.billing.rate_per_min_gbp) }}</strong> per minute of audio, charged pro rata</div>
          <div><span class="billing-label">Billed this period</span><strong>{{ formatGBP(usage.billing.billed_gbp) }}</strong> for {{ usage.audio_minutes }} mins<span v-if="usage.billing.plan"> · {{ usage.billing.plan }} plan</span></div>
        </div>

        <!-- Summary cards -->
        <div class="cost-cards">
          <div class="cost-card total">
            <span class="cost-label">Total Cost</span>
            <span class="cost-value">{{ formatGBP(usage.total_cost_gbp) }}</span>
            <span class="cost-sub">{{ usage.inspections ? usage.inspections.length : 0 }} inspection{{ usage.inspections?.length !== 1 ? 's' : '' }} · {{ usage.audio_minutes }} mins audio</span>
          </div>
          <div class="cost-card whisper">
            <span class="cost-label">OpenAI Whisper</span>
            <span class="cost-value">{{ formatGBP(usage.whisper_cost_gbp) }}</span>
            <span class="cost-sub">{{ usage.audio_minutes }} mins · {{ (usage.item_calls || 0) + (usage.room_calls || 0) + (usage.full_calls || 0) }} clips</span>
          </div>
          <div class="cost-card claude">
            <span class="cost-label">Claude AI</span>
            <span class="cost-value">{{ formatGBP((usage.claude_cost_gbp || 0) + (usage.photo_cost_gbp || 0)) }}</span>
            <span class="cost-sub">{{ (usage.item_calls || 0) + (usage.room_calls || 0) }} fill · {{ usage.photo_calls || 0 }} photo (Opus)</span>
          </div>
          <div class="cost-card pdf">
            <span class="cost-label">PDF Import</span>
            <span class="cost-value">{{ formatGBP(usage.pdf_cost_gbp) }}</span>
            <span class="cost-sub">{{ usage.pdf_import_inspections || 0 }} inspection{{ (usage.pdf_import_inspections || 0) !== 1 ? 's' : '' }} imported (Sonnet)</span>
          </div>
        </div>

        <p class="usage-disclaimer">
          Estimates only. Whisper-1 at $0.006/min · Claude Haiku (transcription fill) at $1.00/$5.00 per 1M tokens · Claude Opus (photo classification) at $15/$75 per 1M tokens · Claude Sonnet (PDF import) at $3/$15 per 1M tokens · converted at £1 = $1.27. Verify actual charges in your provider billing dashboards above.
        </p>

        <!-- Inspection-grouped accordion -->
        <div v-if="usage.inspections && usage.inspections.length" class="inspections-list">
          <h4>By Inspection</h4>

          <div
            v-for="insp in usage.inspections"
            :key="insp.inspection_id ?? 'unlinked'"
            class="insp-row-wrap"
          >
            <!-- Header row (always visible) -->
            <button class="insp-row" @click="toggleInsp(insp.inspection_id ?? 'unlinked')">
              <span class="insp-chevron" :class="{ open: expandedInsp.has(insp.inspection_id ?? 'unlinked') }">›</span>
              <span class="insp-date">{{ formatDate(insp.latest_at) }}</span>
              <span class="insp-addr">
                {{ insp.property_address }}
                <span v-if="insp.inspection_type" class="insp-type-badge">{{ insp.inspection_type }}</span>
                <span v-if="insp.reference_number" class="insp-ref">{{ insp.reference_number }}</span>
              </span>
              <span class="insp-mins" v-if="insp.audio_minutes > 0">{{ insp.audio_minutes }} min{{ insp.audio_minutes !== 1 ? 's' : '' }}</span>
              <span class="insp-total">{{ formatGBP(insp.total_cost_gbp) }}</span>
            </button>

            <!-- Expanded breakdown -->
            <div v-if="expandedInsp.has(insp.inspection_id ?? 'unlinked')" class="insp-breakdown">
              <div v-if="insp.audio_minutes === 0 && insp.photo_calls === 0 && !(insp.pdf_calls > 0)" class="breakdown-empty">
                No AI calls recorded for this inspection.
              </div>
              <div v-else class="breakdown-cards">
                <div class="bc" v-if="insp.audio_minutes > 0">
                  <span class="bc-icon">🎙️</span>
                  <span class="bc-label">Whisper</span>
                  <span class="bc-value">{{ formatGBP(insp.whisper_cost_gbp) }}</span>
                  <span class="bc-meta">{{ insp.audio_minutes }} mins · {{ (insp.item_calls || 0) + (insp.room_calls || 0) }} clip{{ ((insp.item_calls || 0) + (insp.room_calls || 0)) !== 1 ? 's' : '' }}</span>
                </div>
                <div class="bc" v-if="(insp.item_calls || 0) + (insp.room_calls || 0) > 0">
                  <span class="bc-icon">🤖</span>
                  <span class="bc-label">Claude Haiku</span>
                  <span class="bc-value">{{ formatGBP(insp.claude_cost_gbp) }}</span>
                  <span class="bc-meta">{{ (insp.item_calls || 0) + (insp.room_calls || 0) }} fill call{{ ((insp.item_calls || 0) + (insp.room_calls || 0)) !== 1 ? 's' : '' }}</span>
                </div>
                <div class="bc" v-if="insp.photo_calls > 0">
                  <span class="bc-icon">📷</span>
                  <span class="bc-label">Photo AI</span>
                  <span class="bc-value">{{ formatGBP(insp.photo_cost_gbp) }}</span>
                  <span class="bc-meta">{{ insp.photo_calls }} photo{{ insp.photo_calls !== 1 ? 's' : '' }}</span>
                </div>
                <div class="bc" v-if="insp.pdf_calls > 0">
                  <span class="bc-icon">📄</span>
                  <span class="bc-label">PDF Import</span>
                  <span class="bc-value">{{ formatGBP(insp.pdf_import_cost_gbp) }}</span>
                  <span class="bc-meta">{{ (insp.pdf_tokens || 0).toLocaleString() }} tokens (Sonnet)</span>
                </div>
                <div class="bc bc-total">
                  <span class="bc-icon">£</span>
                  <span class="bc-label">Total</span>
                  <span class="bc-value">{{ formatGBP(insp.total_cost_gbp) }}</span>
                  <span class="bc-meta">this inspection</span>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div v-else class="usage-empty">No transcription calls recorded in this period yet.</div>
      </div>

      <div v-else class="usage-empty">Usage tracking not available — deploy the latest backend to enable it.</div>
    </div>

    <!-- PDF Import cost estimate -->
    <div v-if="!customer" class="pdf-panel">
      <h3>📄 PDF Import — Cost per Inspection</h3>
      <p class="pdf-intro">
        Importing a PDF report uses Claude Sonnet to extract rooms, items and conditions
        (plus a second AI pass when "Smart redistribution" is selected). Actual token usage
        is recorded per inspection and shown in the cost breakdown above.
      </p>

      <div class="pdf-estimate-row">
        <div class="pdf-estimate-card">
          <span class="pdf-est-label">Average cost per imported inspection</span>
          <span class="pdf-est-value">
            {{ usage && usage.pdf_import_inspections > 0 ? formatGBP(usage.pdf_avg_cost_gbp) : '—' }}
          </span>
          <span class="pdf-est-meta">
            <template v-if="usage && usage.pdf_import_inspections > 0">
              based on {{ usage.pdf_import_inspections }} import{{ usage.pdf_import_inspections !== 1 ? 's' : '' }} in this period
            </template>
            <template v-else>
              no PDF imports recorded in this period — typically £0.10–£0.50 per inspection
            </template>
          </span>
        </div>
        <div class="pdf-estimate-notes">
          <div class="pdf-note">
            <strong>With photos:</strong> photos are pulled straight out of the PDF file and stored —
            they are <em>not</em> sent to the AI, so ticking "Import photos" adds no AI cost
            for normal text-based PDFs (only a small amount of photo storage).
          </div>
          <div class="pdf-note">
            <strong>Scanned / photo-only PDFs:</strong> when a PDF has no readable text, the whole
            document (pages and photos included) is sent to Claude as images — these imports cost
            noticeably more, and the extra shows up in the per-inspection figures above.
          </div>
          <div class="pdf-note">
            <strong>Import mode:</strong> "Keep PDF layout" makes extraction calls only.
            "Smart redistribution" adds one more Claude call to place items into your template,
            so it costs slightly more per inspection.
          </div>
        </div>
      </div>
    </div>

    <!-- How AI Typist works -->
    <div class="info-panel">
      <h3 class="set-sub">How AI Typist works</h3>
      <div class="info-flow">
        <div class="flow-step">
          <span class="flow-num">1</span>
          <div><strong>Assign AI Typist</strong><p>Select "AI Typist" when creating or editing an inspection</p></div>
        </div>
        <div class="flow-arrow">→</div>
        <div class="flow-step">
          <span class="flow-num">2</span>
          <div><strong>Clerk records audio</strong><p>Per-item clips fill immediately. Continuous recordings process at inspection end.</p></div>
        </div>
        <div class="flow-arrow">→</div>
        <div class="flow-step">
          <span class="flow-num">3</span>
          <div><strong>AI fills the report</strong><p>Whisper transcribes → Claude maps to description &amp; condition fields</p></div>
        </div>
      </div>
    </div>

    <!-- Human typist settings -->
    <div class="form-section">
      <h3 class="set-sub">Human Typist Settings</h3>
      <div class="form-group">
        <label>Default Turnaround Time</label>
        <select v-model="settings.turnaroundTime" class="input-field">
          <option value="6">6 hours (Rush)</option>
          <option value="24">24 hours (Standard)</option>
          <option value="72">72 hours (Economy)</option>
        </select>
        <p class="helper-text">Default expected completion time for human typists</p>
      </div>
      <div class="form-group">
        <label>Default Notes for Typist</label>
        <textarea v-model="settings.typistNotes" class="textarea-field" rows="5" placeholder="Enter any standard instructions or notes for typists..."></textarea>
        <p class="helper-text">These notes will be included with every inspection sent to processing</p>
      </div>
      <div class="save-row">
        <span v-if="saved" class="saved-confirmation">✅ Settings saved</span>
        <button class="btn-save" :disabled="saving" @click="saveSettings">{{ saving ? 'Saving…' : '💾 Save Settings' }}</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-section h2 { font-size: 22px; font-weight: 700; color: #1e293b; margin-bottom: 6px; }
.section-description { color: #64748b; font-size: 14px; margin-bottom: 32px; }

.api-status-panel { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 20px 24px; margin-bottom: 28px; }
.api-status-panel h3 { font-size: 15px; font-weight: 700; color: #1e293b; margin-bottom: 16px; }
.api-status-grid { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 14px; }
.api-status-item { display: flex; gap: 12px; align-items: center; background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 18px; flex: 1; min-width: 220px; }
.api-status-item.ok      { border-color: #bbf7d0; background: #f0fdf4; }
.api-status-item.missing { border-color: #fca5a5; background: #fef2f2; }
.api-status-icon { font-size: 20px; flex-shrink: 0; }
.api-status-body { flex: 1; }
.api-status-body strong { font-size: 14px; font-weight: 700; color: #1e293b; display: block; margin-bottom: 2px; }
.api-status-body p { font-size: 12px; color: #64748b; margin: 0; }
.status-error { color: #ef4444 !important; margin-top: 4px !important; }
.status-error code { background: #fef2f2; padding: 1px 5px; border-radius: 3px; font-size: 11px; }
.billing-btn { flex-shrink: 0; padding: 6px 12px; background: #6366f1; color: white; border-radius: 6px; font-size: 12px; font-weight: 600; text-decoration: none; white-space: nowrap; transition: background 0.15s; }
.billing-btn:hover { background: #4f46e5; }
.api-hint { font-size: 12px; color: #64748b; }
.api-hint strong { color: #374151; }

.usage-panel { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 20px 24px; margin-bottom: 28px; }
.usage-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; flex-wrap: wrap; gap: 12px; }
.usage-header h3 { font-size: 15px; font-weight: 700; color: #1e293b; margin: 0; }
.usage-period { display: flex; align-items: center; gap: 8px; font-size: 13px; color: #64748b; }
.period-select { padding: 5px 10px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: white; cursor: pointer; }
.usage-loading { color: #64748b; font-size: 14px; padding: 20px 0; text-align: center; }
.usage-empty { color: #94a3b8; font-size: 13px; padding: 16px 0; text-align: center; }

.billing-panel { display: flex; gap: 32px; flex-wrap: wrap; background: #eef2ff; border-left: 4px solid #6366f1; border-radius: 0 8px 8px 0; padding: 12px 16px; margin-bottom: 16px; font-size: 14px; color: #3730a3; }
.billing-label { display: block; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; opacity: .7; }
.cost-cards { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }
.cost-card { flex: 1; min-width: 160px; border-radius: 8px; padding: 16px 20px; display: flex; flex-direction: column; gap: 4px; }
.cost-card.total   { background: #1e293b; }
.cost-card.whisper { background: #eff6ff; border: 1px solid #bfdbfe; }
.cost-card.claude  { background: #faf5ff; border: 1px solid #e9d5ff; }
.cost-card.pdf     { background: #fffbeb; border: 1px solid #fde68a; }
.cost-label { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #64748b; }
.cost-card.total .cost-label { color: rgba(255,255,255,0.6); }
.cost-value { font-size: 28px; font-weight: 800; line-height: 1.1; color: #1e293b; }
.cost-card.total   .cost-value { color: white; }
.cost-card.whisper .cost-value { color: #1d4ed8; }
.cost-card.claude  .cost-value { color: #7c3aed; }
.cost-card.pdf     .cost-value { color: #b45309; }
.cost-sub { font-size: 11px; color: #64748b; }
.cost-card.total .cost-sub { color: rgba(255,255,255,0.5); }
.usage-disclaimer { font-size: 11px; color: #94a3b8; margin-bottom: 20px; line-height: 1.5; }

/* Inspection accordion */
.inspections-list h4 { font-size: 13px; font-weight: 700; color: #374151; margin-bottom: 8px; }
.insp-row-wrap { border-radius: 8px; overflow: hidden; margin-bottom: 6px; border: 1px solid #e2e8f0; background: white; }
.insp-row {
  width: 100%; display: flex; align-items: center; gap: 10px;
  padding: 12px 14px; background: white; border: none; cursor: pointer;
  text-align: left; transition: background 0.1s;
}
.insp-row:hover { background: #f8fafc; }
.insp-chevron {
  font-size: 16px; color: #94a3b8; font-weight: 700; flex-shrink: 0;
  transition: transform 0.18s; display: inline-block;
  transform: rotate(0deg);
}
.insp-chevron.open { transform: rotate(90deg); }
.insp-date { font-size: 12px; color: #94a3b8; white-space: nowrap; flex-shrink: 0; min-width: 80px; }
.insp-addr { flex: 1; font-size: 14px; font-weight: 500; color: #1e293b; text-align: left; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.insp-type-badge { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 10px; background: #ede9fe; color: #6d28d9; white-space: nowrap; }
.insp-ref { font-size: 11px; color: #94a3b8; white-space: nowrap; }
.insp-total { font-size: 15px; font-weight: 700; color: #1e293b; flex-shrink: 0; }

.insp-mins { font-size: 12px; color: #64748b; white-space: nowrap; flex-shrink: 0; }

.insp-breakdown { border-top: 1px solid #f1f5f9; background: #f8fafc; padding: 12px 14px; }
.breakdown-empty { font-size: 12px; color: #94a3b8; text-align: center; padding: 4px 0; }
.breakdown-cards { display: flex; gap: 8px; flex-wrap: wrap; }
.bc {
  flex: 1; min-width: 110px; background: white; border: 1px solid #e2e8f0;
  border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 2px;
}
.bc-total { background: #f0fdf4; border-color: #bbf7d0; }
.bc-icon { font-size: 14px; line-height: 1; margin-bottom: 2px; }
.bc-label { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: #94a3b8; }
.bc-value { font-size: 18px; font-weight: 800; color: #1e293b; line-height: 1.1; }
.bc-total .bc-value { color: #16a34a; }
.bc-meta { font-size: 11px; color: #94a3b8; margin-top: 1px; }

/* PDF Import cost estimate panel */
.pdf-panel { background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 20px 24px; margin-bottom: 28px; }
.pdf-panel h3 { font-size: 15px; font-weight: 700; color: #92400e; margin-bottom: 8px; }
.pdf-intro { font-size: 13px; color: #a16207; margin: 0 0 16px; line-height: 1.5; }
.pdf-estimate-row { display: flex; gap: 16px; flex-wrap: wrap; align-items: stretch; }
.pdf-estimate-card {
  flex: 0 0 220px; min-width: 200px; background: white; border: 1px solid #fde68a;
  border-radius: 8px; padding: 16px 20px; display: flex; flex-direction: column; gap: 4px;
}
.pdf-est-label { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #a16207; }
.pdf-est-value { font-size: 28px; font-weight: 800; line-height: 1.1; color: #b45309; }
.pdf-est-meta { font-size: 11px; color: #a16207; line-height: 1.4; }
.pdf-estimate-notes { flex: 1; min-width: 260px; display: flex; flex-direction: column; gap: 8px; }
.pdf-note { background: white; border: 1px solid #fef3c7; border-radius: 8px; padding: 10px 14px; font-size: 12px; color: #78716c; line-height: 1.5; }
.pdf-note strong { color: #92400e; }

.info-panel { background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 10px; padding: 20px 24px; margin-bottom: 28px; }
.info-panel h3 { font-size: 15px; font-weight: 700; color: #1e3a8a; margin-bottom: 16px; }
.info-flow { display: flex; gap: 0; align-items: flex-start; flex-wrap: wrap; }
.flow-step { display: flex; gap: 12px; flex: 1; min-width: 160px; }
.flow-num { width: 28px; height: 28px; background: #6366f1; color: white; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 13px; flex-shrink: 0; }
.flow-step strong { font-size: 13px; font-weight: 700; color: #1e3a8a; display: block; margin-bottom: 3px; }
.flow-step p { font-size: 12px; color: #3730a3; margin: 0; line-height: 1.4; }
.flow-arrow { font-size: 22px; color: #93c5fd; padding: 4px 8px; align-self: flex-start; margin-top: 2px; }

.form-section { max-width: 600px; }
.form-section h3 { font-size: 16px; font-weight: 700; color: #1e293b; margin-bottom: 20px; padding-top: 8px; border-top: 1px solid #e2e8f0; }
.form-group { margin-bottom: 24px; }
.form-group label { display: block; margin-bottom: 8px; font-weight: 600; color: #475569; font-size: 14px; }
.input-field, .textarea-field { width: 100%; padding: 10px 14px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 14px; font-family: inherit; }
.input-field:focus, .textarea-field:focus { outline: none; border-color: #6366f1; box-shadow: 0 0 0 3px rgba(99,102,241,0.1); }
.helper-text { margin-top: 6px; font-size: 12px; color: #64748b; }
.save-row { display: flex; justify-content: flex-end; align-items: center; gap: 16px; }
.saved-confirmation { font-size: 14px; font-weight: 600; color: #16a34a; }
.btn-save { padding: 12px 24px; background: #6366f1; color: white; border: none; border-radius: 8px; font-size: 15px; font-weight: 600; cursor: pointer; transition: background 0.15s; }
.btn-save:hover:not(:disabled) { background: #4f46e5; }
.btn-save:disabled { background: #94a3b8; cursor: not-allowed; }
.ai-banner { padding: 14px 18px; border-radius: 10px; font-size: 15px; font-weight: 700; margin-bottom: 16px; }
.ai-banner.on  { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
.ai-banner.off { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
.cost-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; margin-bottom: 20px; }
.cost-tile { display: flex; flex-direction: column; gap: 4px; background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px 18px; }
.tile-label { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: #64748b; }
.tile-value { font-size: 26px; font-weight: 800; color: #1e293b; }
.tile-text { font-size: 16px; font-weight: 600; color: #475569; padding-top: 8px; }
.tile-tip { font-size: 12px; color: #64748b; }
.tile-period { margin-top: 6px; }
</style>
