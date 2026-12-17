<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../services/api'

const loading = ref(true)
const error = ref('')
const msg = ref('')
const settings = ref({})
const jobLabels = ref([])           // [{ job, wording }]
const clients = ref([])             // [{ client_id, client_name, sheet_name, profile, open, draft }]
const card = ref([])                // [{ job, size, fee }]
const cardDirty = ref(false)
const defaults = ref(null)          // standard wording + placeholders
const testTo = ref('')              // where test emails go
const testing = ref('')             // client_id being tested
const testResults = ref({})         // client_id -> [{ kind, ok, error, subject, files }]

const BLANK = {
  invoice_enabled: false, invoice_start_date: '', invoice_format: 'pdf', invoice_orientation: '', uplift_pct: 0, invoice_recipients: '',
  invoice_send_rule: 'same_day', credit_note_enabled: false, save_to_drive: true, drive_folder_name: '',
  pre_inspection_enabled: false, pre_inspection_start_date: '', pre_inspection_recipients: '', pre_inspection_days: 2,
  bcc: '', from_override: '', invoice_subject: '', invoice_body: '',
  pre_inspection_subject: '', pre_inspection_body: '',
}

function flash(text) { msg.value = text; setTimeout(() => { if (msg.value === text) msg.value = '' }, 3000) }
function fail(e) { error.value = e.response?.data?.error || 'That did not save.'; setTimeout(() => (error.value = ''), 6000) }

async function load() {
  loading.value = true
  try {
    const [s, p, r, d] = await Promise.all([api.getBillingSettings(), api.getBillingProfiles(), api.getRateCard(), api.getEmailDefaults()])
    defaults.value = d.data
    settings.value = s.data
    jobLabels.value = Object.entries(s.data.job_labels || {}).map(([job, wording]) => ({ job, wording }))
    clients.value = p.data.map(c => ({ ...c, open: false, draft: { ...BLANK, ...(c.profile || {}) } }))
    card.value = r.data.lines
    try { reportTypes.value = (await api.getReportTypes()).data.types } catch { /* the page still works without them */ }
  } catch (e) { fail(e) } finally { loading.value = false }
}
onMounted(load)

async function saveSettings() {
  try {
    const job_labels = Object.fromEntries(jobLabels.value.filter(l => l.job).map(l => [l.job, l.wording]))
    const res = await api.saveBillingSettings({ ...settings.value, job_labels })
    settings.value = res.data
    flash('Saved')
  } catch (e) { fail(e) }
}

function useStandard(c, kind) {
  const d = defaults.value?.[kind]
  if (!d) return
  if (kind === 'invoice') { c.draft.invoice_subject = d.subject; c.draft.invoice_body = d.body }
  else { c.draft.pre_inspection_subject = d.subject; c.draft.pre_inspection_body = d.body }
}
const tags = kind => (defaults.value?.[kind]?.placeholders || []).map(p => '{' + p + '}').join('  ')

async function saveClient(c) {
  try {
    const { client_id, bill_to, rate_card_id, special_rates_from, ...fields } = c.draft
    const res = await api.saveBillingProfile(c.client_id, fields)
    c.profile = res.data
    c.draft = { ...BLANK, ...res.data }
    flash(`${c.client_name} saved`)
  } catch (e) { fail(e) }
}

// Special rates: each client's own fees. A blank cell uses the standard rate.
async function toggleClient(c) {
  c.open = !c.open
  if (c.open && !c.special) {
    try {
      const r = await api.getClientRates(c.client_id)
      c.special = { lines: r.data.lines, from: r.data.applies_from || '', dirty: false }
    } catch (e) { fail(e) }
  }
}
function specialAt(c, job, size) { return c.special?.lines.find(l => l.job === job && l.size === size) }
function setSpecial(c, job, size, raw) {
  const fee = raw === '' ? null : Number(raw)
  const line = specialAt(c, job, size)
  if (fee == null || Number.isNaN(fee)) { if (line) c.special.lines = c.special.lines.filter(l => l !== line) }
  else if (line) line.fee = fee
  else c.special.lines.push({ job, size, fee })
  c.special.dirty = true
}
async function saveSpecial(c) {
  try {
    const r = await api.saveClientRates(c.client_id, { lines: c.special.lines, applies_from: c.special.from })
    c.special = { lines: r.data.lines, from: r.data.applies_from || '', dirty: false }
    flash(`${c.client_name} rates saved`)
  } catch (e) { fail(e) }
}
const hasSpecial = c => !!c.special?.lines.length

async function sendTest(c) {
  testing.value = c.client_id
  testResults.value = { ...testResults.value, [c.client_id]: [] }
  try {
    const res = await api.sendTestEmail(c.client_id, { to: testTo.value || settings.value.invoice_email })
    testResults.value = { ...testResults.value, [c.client_id]: res.data.results }
  } catch (e) { fail(e) } finally { testing.value = '' }
}

const reportTypes = ref([])         // the company's own report types: each is a row in Standard rates
const jobs = computed(() => [...new Set([
  ...reportTypes.value.filter(t => t.active).map(t => t.name),
  ...card.value.map(l => l.job),
])])
const sizes = ['Studio', '1', '2', '3', '4', '5', '6', '7', '8']
function feeAt(job, size) { return card.value.find(l => l.job === job && l.size === size) }
function setFee(job, size, raw) {
  const fee = raw === '' ? null : Number(raw)
  const line = feeAt(job, size)
  if (fee == null || Number.isNaN(fee)) { if (line) card.value = card.value.filter(l => l !== line) }
  else if (line) line.fee = fee
  else card.value.push({ job, size, fee })
  cardDirty.value = true
}
async function saveCard() {
  try {
    await api.saveRateCard(card.value.filter(l => l.size !== '0'))
    const r = await api.getRateCard(); card.value = r.data.lines; cardDirty.value = false
    flash('Rates saved')
  } catch (e) { fail(e) }
}
</script>

<template>
  <div class="bs">
    <div v-if="msg" class="bs-msg ok" role="status">{{ msg }}</div>
    <div v-if="error" class="bs-msg bad" role="alert">{{ error }}</div>
    <p v-if="loading">Loading…</p>

    <template v-else>
      <section class="bs-sec">
        <h2>Invoice details</h2>
        <p class="hint">These appear on every invoice. The logo, address and phone on invoices and emails come from Settings &gt; General.</p>
        <div class="grid">
          <label>Company name on invoices and emails<input v-model="settings.company_name" placeholder="Blank = the name in General settings" /></label>
          <label>Invoice page layout
            <select v-model="settings.invoice_orientation"><option value="portrait">Portrait</option><option value="landscape">Landscape</option></select>
          </label>
          <label>Payable to<input v-model="settings.payee_name" /></label>
          <label>Account number<input v-model="settings.account_number" inputmode="numeric" autocomplete="off" /></label>
          <label>Sort code<input v-model="settings.sort_code" autocomplete="off" /></label>
          <label>Invoice email<input v-model="settings.invoice_email" type="email" /></label>
          <label>Website<input v-model="settings.invoice_website" /></label>
          <label>Invoice date (days after the job)<input v-model.number="settings.due_days_first" type="number" min="0" max="365" /></label>
          <label>Due date (days after the job)<input v-model.number="settings.due_days_final" type="number" min="0" max="365" /></label>
          <label>Copy invoice emails to (BCC)<input v-model="settings.default_bcc" type="email" /></label>
          <label>Daily invoice run at<input v-model="settings.invoice_run_time" placeholder="18:30" /></label>
          <label>Pre-inspection emails go out at<input v-model="settings.pre_inspection_run_time" placeholder="08:00" /></label>
        </div>

        <h3 class="sub inv">Job wording on invoices</h3>
        <div class="grid">
          <label v-for="l in jobLabels" :key="l.job">{{ l.job }}<input v-model="l.wording" /></label>
        </div>

        <label class="check dry">
          <input type="checkbox" v-model="settings.email_dry_run" />
          <span><b>Dry run</b>: record invoice and pre-inspection emails in the log but do not send them (use while testing).</span>
        </label>
        <button class="btn" @click="saveSettings">Save details</button>
      </section>

      <section class="bs-sec">
        <h2>Clients</h2>
        <p class="hint">Who receives what, per client. Invoice and pre-inspection addresses are separate. Separate several addresses with commas.</p>
        <div v-for="c in clients" :key="c.client_id" class="cl">
          <button class="cl-head" @click="toggleClient(c)" :aria-expanded="c.open">
            <span>{{ c.client_name }}</span>
            <span class="tags">
              <span v-if="c.special ? hasSpecial(c) : c.profile?.rate_card_id" class="tag on">Special rates</span>
              <span :class="['tag', c.profile?.invoice_enabled && 'on']">Invoices {{ c.profile?.invoice_enabled ? 'on' : 'off' }}</span>
              <span :class="['tag', c.profile?.pre_inspection_enabled && 'on']">Pre-inspection {{ c.profile?.pre_inspection_enabled ? 'on' : 'off' }}</span>
            </span>
          </button>
          <div v-if="c.open" class="cl-body">
            <h3 class="sub inv">Invoices</h3>
            <label class="check"><input type="checkbox" v-model="c.draft.invoice_enabled" /> Create and send invoices to this client from InspectPro</label>
            <div class="grid">
              <label>Start invoicing from
                <input v-model="c.draft.invoice_start_date" type="date" />
              </label>
              <p class="hint wide">Only jobs on or after this date are invoiced here. Set it to the day you stop the old spreadsheet automation for this client, so nothing is sent twice.</p>
              <label class="wide">Invoice email addresses<input v-model="c.draft.invoice_recipients" placeholder="accounts@example.com, other@example.com" /></label>
              <label>Page layout
                <select v-model="c.draft.invoice_orientation">
                  <option value="">Use the default ({{ settings.invoice_orientation || 'portrait' }})</option>
                  <option value="portrait">Portrait</option><option value="landscape">Landscape</option>
                </select>
              </label>
              <label>File type
                <select v-model="c.draft.invoice_format">
                  <option value="pdf">PDF</option><option value="xlsx">Excel (xlsx)</option><option value="both">PDF and Excel</option>
                </select>
              </label>
              <label>Uplift %<input v-model.number="c.draft.uplift_pct" type="number" min="0" max="100" step="0.5" /></label>
              <label>Send
                <select v-model="c.draft.invoice_send_rule">
                  <option value="same_day">On the day of the job</option>
                  <option v-for="n in 7" :key="n" :value="'after_' + n">{{ n }} day{{ n > 1 ? 's' : '' }} after the job</option>
                  <option value="manual">Only when I send it</option>
                </select>
              </label>
              <label>BCC<input v-model="c.draft.bcc" /></label>
              <label class="wide">Email subject (optional)<input v-model="c.draft.invoice_subject" /></label>
              <label class="wide">Email message (optional)<textarea v-model="c.draft.invoice_body" rows="8"></textarea></label>
              <p class="hint wide">
                Leave blank to use the standard wording. You can use {{ tags('invoice') }}, and **double asterisks** for bold.
                <button type="button" class="link" @click="useStandard(c, 'invoice')">Fill in the standard wording to edit</button>
              </p>
            </div>
            <label class="check"><input type="checkbox" v-model="c.draft.credit_note_enabled" /> Include a credit note with each invoice</label>
            <label class="check"><input type="checkbox" v-model="c.draft.save_to_drive" /> Save invoices to Google Drive (when Google is connected)</label>
            <label v-if="c.draft.save_to_drive" class="inline">Drive folder<input v-model="c.draft.drive_folder_name" placeholder="Invoices" /></label>

            <h3 class="sub pre">Pre-inspection emails</h3>
            <label class="check"><input type="checkbox" v-model="c.draft.pre_inspection_enabled" /> Send a confirmation email before each inspection</label>
            <div class="grid">
              <label class="wide">Pre-inspection email addresses<input v-model="c.draft.pre_inspection_recipients" /></label>
              <label>Days before<input v-model.number="c.draft.pre_inspection_days" type="number" min="0" max="30" /></label>
              <label>Start sending from<input v-model="c.draft.pre_inspection_start_date" type="date" /></label>
              <p class="hint wide">Set this to the day you stop the old spreadsheet automation for this client, so nobody is emailed twice.</p>
              <label class="wide">Subject (optional)<input v-model="c.draft.pre_inspection_subject" /></label>
              <label class="wide">Message (optional)<textarea v-model="c.draft.pre_inspection_body" rows="9"></textarea></label>
              <p class="hint wide">
                Leave blank to use the standard wording. You can use {{ tags('pre_inspection') }}, and **double asterisks** for bold.
                <button type="button" class="link" @click="useStandard(c, 'pre_inspection')">Fill in the standard wording to edit</button>
              </p>
            </div>
            <label class="inline">Send from (optional)<input v-model="c.draft.from_override" placeholder="L&M Inventories &lt;info@…&gt;" /></label>
            <div><button class="btn" @click="saveClient(c)">Save {{ c.client_name }}</button></div>

            <h3 class="sub rates-h">Special rates</h3>
            <p class="hint">Fees for this client that differ from the standard rates. Leave a cell blank to use the standard rate (shown faintly). Uplift % is still added on top.</p>
            <template v-if="c.special">
              <div class="tablewrap">
                <table class="rates">
                  <thead><tr><th>Job</th><th v-for="s in sizes" :key="s">{{ s === 'Studio' ? 'Studio' : s + ' bed' }}</th></tr></thead>
                  <tbody>
                    <tr v-for="j in jobs" :key="j">
                      <th>{{ j }}</th>
                      <td v-for="s in sizes" :key="s">
                        <input :value="specialAt(c, j, s)?.fee ?? ''" :placeholder="feeAt(j, s)?.fee ?? ''"
                               @input="setSpecial(c, j, s, $event.target.value)" inputmode="decimal" :aria-label="`${c.client_name} ${j}, ${s}`" />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="grid">
                <label v-if="hasSpecial(c)">Special rates apply to jobs from
                  <input v-model="c.special.from" type="date" @input="c.special.dirty = true" />
                </label>
                <p v-if="hasSpecial(c)" class="hint wide">Jobs before this day keep the standard rate, so past totals in Finance don't change. Leave blank to apply to every job. A fee typed in on the Finance page always wins.</p>
              </div>
              <div><button class="btn" :disabled="!c.special.dirty" @click="saveSpecial(c)">Save {{ c.client_name }} rates</button></div>
            </template>

            <h3 class="sub test">Send a test</h3>
            <p class="hint">Sends this client's invoice and pre-inspection email, on a made-up job, to the address below only. Nothing goes to the client and no invoice is created. It uses the saved settings, so save first. Test emails are sent for real even while dry-run is on.</p>
            <div class="test-row">
              <input v-model="testTo" :placeholder="settings.invoice_email || 'you@example.com'" />
              <button class="btn" :disabled="testing === c.client_id" @click="sendTest(c)">{{ testing === c.client_id ? 'Sending…' : 'Send test emails' }}</button>
            </div>
            <ul v-if="testResults[c.client_id]?.length" class="test-results">
              <li v-for="r in testResults[c.client_id]" :key="r.kind" :class="r.ok ? 'ok' : 'bad'">
                <b>{{ r.kind === 'invoice' ? 'Invoice' : 'Pre-inspection' }}:</b>
                {{ r.ok ? 'sent' : 'failed – ' + r.error }}
                <span v-if="r.ok && r.files.length"> with {{ r.files.join(', ') }}</span>
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section class="bs-sec">
        <h2>Standard rates</h2>
        <p class="hint">The fee for each report type, by number of bedrooms. A blank cell means no standard fee for that size. Add or rename report types in Settings &gt; Report types.</p>
        <p v-if="!jobs.length" class="hint">You have no report types yet, so there is nothing to price. Add one in Settings &gt; Report types and it will appear here.</p>
        <div class="tablewrap">
          <table class="rates">
            <thead><tr><th>Job</th><th v-for="s in sizes" :key="s">{{ s === 'Studio' ? 'Studio' : s + ' bed' }}</th></tr></thead>
            <tbody>
              <tr v-for="j in jobs" :key="j">
                <th>{{ j }}</th>
                <td v-for="s in sizes" :key="s">
                  <input :value="feeAt(j, s)?.fee ?? ''" @input="setFee(j, s, $event.target.value)" inputmode="decimal" :aria-label="`${j}, ${s}`" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <button class="btn" :disabled="!cardDirty" @click="saveCard">Save rates</button>
      </section>
    </template>
  </div>
</template>

<style scoped>
.bs-sec { margin-bottom: var(--space-6); }
h2 { font-size: var(--text-lg); font-weight: 700; margin: 0 0 var(--space-3); padding: 9px 14px; border-radius: var(--radius-sm); background: var(--g, var(--primary)); color: #fff; }
h3 { font-size: var(--text-base); font-weight: 600; margin: var(--space-4) 0 var(--space-2); color: var(--text); }
h3.sub { padding: 6px 12px; border-left: 4px solid var(--c); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; background: var(--bg); color: var(--ink); }
h3.inv { --c: #6366f1; --bg: #eef2ff; --ink: #3730a3; }
h3.pre { --c: #0d9488; --bg: #f0fdfa; --ink: #115e59; }
h3.rates-h { --c: #d97706; --bg: #fffbeb; --ink: #92400e; }
h3.test { --c: #64748b; --bg: #f1f5f9; --ink: #334155; }
.hint { color: var(--text-muted); font-size: var(--text-sm); margin: 0 0 var(--space-3); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-3); margin-bottom: var(--space-3); }
.grid .wide { grid-column: 1 / -1; }
label { display: flex; flex-direction: column; gap: 3px; font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
input:not([type=checkbox]), select, textarea { padding: 7px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; }
label.check { flex-direction: row; align-items: flex-start; gap: 8px; font-size: var(--text-sm); font-weight: 400; margin: 6px 0; color: var(--text); }
label.inline { max-width: 360px; margin: 6px 0 var(--space-3); }
.dry { background: var(--warning-soft); padding: 10px 12px; border-radius: var(--radius-sm); margin: var(--space-3) 0; }
.btn { padding: 8px 16px; border: none; border-radius: var(--radius-sm); background: var(--primary); color: #fff; font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; margin-top: var(--space-2); }
.btn:hover { background: var(--primary-hover); } .btn:disabled { opacity: .5; cursor: default; }
.bs-msg { padding: 8px 12px; border-radius: var(--radius-sm); margin-bottom: var(--space-3); font-size: var(--text-sm); }
.bs-msg.ok { background: var(--success-soft); color: var(--success); } .bs-msg.bad { background: var(--danger-soft); color: var(--danger); }
.cl { border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: var(--space-2); background: #fff; }
.cl-head { width: 100%; display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; background: none; border: none; font: inherit; font-weight: 600; cursor: pointer; color: var(--text); }
.tags { display: flex; gap: 6px; } .tag { font-size: var(--text-xs); font-weight: 500; padding: 2px 8px; border-radius: 99px; background: var(--bg-page); color: var(--text-muted); }
.tag.on { background: var(--success-soft); color: var(--success); }
.cl-body { padding: 0 14px 14px; border-top: 1px solid var(--border-light); }
.test-row { display: flex; gap: 8px; max-width: 520px; }
.test-row input { flex: 1; }
.test-results { list-style: none; padding: 0; margin: 8px 0 0; font-size: 13px; }
.test-results .ok { color: #166534; }
.test-results .bad { color: #b91c1c; }
.link { background: none; border: none; color: var(--primary); font: inherit; cursor: pointer; padding: 0 0 0 6px; text-decoration: underline; }
.tablewrap { overflow-x: auto; margin-bottom: var(--space-2); }
.rates { border-collapse: collapse; font-size: var(--text-sm); }
.rates th { text-align: left; padding: 6px 8px; font-size: var(--text-xs); color: var(--text-label); white-space: nowrap; }
.rates td { padding: 2px; } .rates td input { width: 64px; text-align: right; }
</style>
