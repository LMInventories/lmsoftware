<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import api from '../services/api'

const thisYear = new Date().getFullYear()
// The filters are remembered in this browser, so a refresh (or coming back tomorrow) shows the same view.
const FILTER_KEY = 'finance.filters'
const saved = (() => { try { return JSON.parse(localStorage.getItem(FILTER_KEY) || '{}') } catch { return {} } })()
const year = ref(Number.isInteger(saved.year) ? saved.year : thisYear)
const clientFilter = ref(typeof saved.client === 'string' ? saved.client : '')
const paidFilter = ref(['', '0', '1'].includes(saved.paid) ? saved.paid : '')          // '' | '0' | '1'
const search = ref(typeof saved.search === 'string' ? saved.search : '')

const rows = ref([])
const summary = ref(null)
const loading = ref(true)
const error = ref('')
const savingId = ref(null)
const busyInvoice = ref(null)
const notice = ref('')

const money = n => (n == null ? '—' : '£' + Number(n).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const dateText = iso => iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-GB') : '—'
const today = new Date().toISOString().slice(0, 10)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const params = { year: year.value }
    if (paidFilter.value) params.paid = paidFilter.value
    const [ledger, sum] = await Promise.all([api.getFinanceLedger(params), api.getFinanceSummary()])
    rows.value = ledger.data
    summary.value = sum.data
    if (clientFilter.value && !ledger.data.some(r => r.client === clientFilter.value)) clientFilter.value = ''   // remembered client has no jobs in this view
  } catch (e) {
    error.value = e.response?.data?.error || 'Could not load the finance data.'
  } finally {
    loading.value = false
  }
}
onMounted(load)
watch([year, paidFilter], load)
watch([year, clientFilter, paidFilter, search], () => {
  try {
    localStorage.setItem(FILTER_KEY, JSON.stringify({ year: year.value, client: clientFilter.value, paid: paidFilter.value, search: search.value }))
  } catch { /* storage full or blocked: the filters just won't be remembered */ }
})

const years = computed(() => {
  const found = (summary.value?.years || []).map(y => Number(y.year))
  return [...new Set([...found, thisYear])].sort((a, b) => b - a)
})
const clients = computed(() => [...new Set(rows.value.map(r => r.client).filter(Boolean))].sort())

const shown = computed(() => {
  const q = search.value.trim().toLowerCase()
  return rows.value.filter(r =>
    (!clientFilter.value || r.client === clientFilter.value) &&
    (!q || `${r.address} ${r.reference} ${r.clerk} ${r.client}`.toLowerCase().includes(q)))
})
const shownTotal = computed(() => shown.value.reduce((t, r) => t + (r.fee || 0), 0))
const shownUnpaid = computed(() => shown.value.filter(r => !r.paid && r.date && r.date <= today).reduce((t, r) => t + (r.fee || 0), 0))

function rowClass(r) {
  if (r.cancelled) return 'cancelled'
  if (r.date && r.date >= today) return 'upcoming'
  if (!r.paid) return 'owed'
  return ''
}

const rowKey = r => r.history_id ? `h${r.history_id}` : r.inspection_id

async function save(row, changes) {
  savingId.value = rowKey(row)
  try {
    const res = row.history_id ? await api.updateHistoryRow(row.history_id, changes) : await api.updateFinanceRow(row.inspection_id, changes)
    Object.assign(row, res.data)
    api.getFinanceSummary().then(s => { summary.value = s.data })
  } catch (e) {
    error.value = e.response?.data?.error || 'Could not save that change.'
    await load()
  } finally {
    savingId.value = null
  }
}
const editAmount = (row, field, event) => {
  const raw = event.target.value.trim().replace(/^£/, '')
  const before = row[field]
  if ((raw === '' && before == null) || Number(raw) === before) return
  save(row, { [field]: raw })
}

function say(text) { notice.value = text; setTimeout(() => { if (notice.value === text) notice.value = '' }, 8000) }

// Create the job's invoice if it has none yet (safe to repeat: an existing invoice is returned as it is)
async function ensureInvoice(row) {
  if (row.invoice_status) return
  const res = await api.generateInvoice(row.inspection_id)
  row.invoice_status = res.data.status
  if (res.data.warnings?.length) say(res.data.warnings.join(' '))
}

// Invoices exist from the day of the job; before that the buttons show but are switched off
const invoiceDue = row => !!row.date && row.date.slice(0, 10) <= today

async function invoiceAction(row, action) {
  busyInvoice.value = row.inspection_id
  error.value = ''
  try {
    if (action === 'create') {
      await ensureInvoice(row)
    } else if (action === 'send') {
      if (!window.confirm(`${row.invoice_status ? '' : 'Create the invoice and '}email the invoice for ${row.address} to the client now?`)) return
      await ensureInvoice(row)
      const res = await api.sendInvoice(row.inspection_id)
      row.invoice_status = res.data.status
      if (res.data.status === 'sent') row.invoice_sent = true
      say(res.data.status === 'sent' ? 'Invoice sent.' : 'Dry run is on: the email was logged, not sent.')
    }
  } catch (e) {
    error.value = e.response?.data?.error || 'That invoice action failed.'
  } finally {
    busyInvoice.value = null
  }
}

async function download(row, kind = 'pdf') {
  try {
    await ensureInvoice(row)
    const res = await api.downloadInvoice(row.inspection_id, kind)
    const match = /filename="([^"]+)"/.exec(res.headers['content-disposition'] || '')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(res.data)
    a.download = match ? match[1] : `invoice-${row.reference}.${kind === 'xlsx' ? 'xlsx' : 'pdf'}`
    a.click()
    URL.revokeObjectURL(a.href)
  } catch (e) {
    error.value = e.response?.data?.error || 'Could not download that invoice.'
  }
}

async function previewRun() {
  try {
    const [inv, pre] = await Promise.all([api.runInvoices(true), api.runPreInspection(true)])
    const failed = inv.data.failed.length + pre.data.failed.length
    say(`Next runs would create ${inv.data.generated.length} and send ${inv.data.sent.length} invoice(s), ` +
        `and send ${pre.data.sent.length} pre-inspection email(s).` + (failed ? ` ${failed} would fail.` : ''))
  } catch (e) {
    error.value = e.response?.data?.error || 'Could not preview the runs.'
  }
}

function exportCsv() {
  const head = ['Client', 'Clerk', 'Date', 'Reference', 'Address', 'Job', 'Size', 'Fee', 'Clerk pay', 'Typing', 'Paid', 'Invoice sent']
  const esc = v => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = shown.value.map(r => [r.client, r.clerk, dateText(r.date), r.reference, r.address, r.job, r.size,
    r.fee ?? '', r.clerk_pay ?? '', r.typing_fee ?? '', r.paid ? 'Yes' : 'No', r.invoice_sent ? 'Yes' : 'No'].map(esc).join(','))
  const blob = new Blob(['\uFEFF' + [head.map(esc).join(','), ...lines].join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `finance-${year.value}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}
</script>

<template>
  <div class="fin">
    <div class="fin-head">
      <h1>Finance</h1>
      <div class="fin-actions">
        <button class="fin-btn" @click="previewRun" title="Lists what the daily invoice and pre-inspection runs would do. Nothing is created or sent.">Preview automatic runs</button>
        <button class="fin-btn" @click="exportCsv" :disabled="!shown.length">Export CSV</button>
      </div>
    </div>

    <div v-if="error" class="fin-error" role="alert">{{ error }}</div>
    <div v-if="notice" class="fin-notice" role="status">{{ notice }}</div>

    <div v-if="summary" class="fin-cards">
      <div class="fin-card">
        <div class="fin-label">Money owed</div>
        <div class="fin-big">{{ money(summary.owed.amount) }}</div>
        <div class="fin-sub">{{ summary.owed.jobs }} past job{{ summary.owed.jobs === 1 ? '' : 's' }} not marked paid</div>
      </div>
      <div class="fin-card">
        <div class="fin-label">Owed to clerks</div>
        <table class="fin-mini">
          <tr v-for="c in summary.clerks" :key="c.clerk">
            <td>{{ c.clerk }}</td><td>{{ c.jobs }} jobs</td>
            <td class="num">{{ money(c.owed) }}<span v-if="c.no_rate" class="fin-warn" title="Some jobs have no fee yet"> *</span></td>
          </tr>
          <tr class="fin-office"><td colspan="2">Office fees</td><td class="num">{{ money(summary.office_fees_owed) }}</td></tr>
        </table>
      </div>
      <div class="fin-card">
        <div class="fin-label">Total earnings</div>
        <div class="fin-big">{{ money(summary.total_earnings) }}</div>
        <div class="fin-sub">all years</div>
      </div>
      <div class="fin-card">
        <div class="fin-label">By year</div>
        <table class="fin-mini">
          <tr v-for="y in summary.years" :key="y.year">
            <td>{{ y.year }}</td><td>{{ y.jobs }} jobs</td><td class="num">{{ money(y.earnings) }}</td>
          </tr>
        </table>
      </div>
      <div class="fin-card">
        <div class="fin-label">By client</div>
        <table class="fin-mini">
          <tr v-for="c in summary.clients" :key="c.client">
            <td>{{ c.client }}</td><td>{{ c.jobs }} jobs</td><td class="num">{{ c.avg_per_month }}/mo</td>
          </tr>
        </table>
      </div>
    </div>

    <div class="fin-filters">
      <label>Year
        <select v-model.number="year"><option v-for="y in years" :key="y" :value="y">{{ y }}</option></select>
      </label>
      <label>Client
        <select v-model="clientFilter"><option value="">All</option><option v-for="c in clients" :key="c">{{ c }}</option></select>
      </label>
      <label>Paid
        <select v-model="paidFilter"><option value="">All</option><option value="0">Not paid</option><option value="1">Paid</option></select>
      </label>
      <label class="grow">Search
        <input v-model="search" type="search" placeholder="Address, reference, clerk" />
      </label>
    </div>

    <div class="fin-tablewrap">
      <table class="fin-table">
        <thead>
          <tr><th>Client</th><th>Clerk</th><th>Date</th><th>Ref</th><th>Address</th><th>Job</th><th>Size</th>
              <th class="num">Fee</th><th class="num" title="What the clerk is paid under the clerk pay tariff">Clerk pay</th><th class="num">Typing</th><th>Invoice</th><th class="c" title="Tick when the invoice has gone to the client (the sheet's Invoice Generated? column)">Invoice Sent</th><th class="c">Paid</th></tr>
        </thead>
        <tbody>
          <tr v-if="loading"><td colspan="13" class="fin-empty">Loading…</td></tr>
          <tr v-else-if="!shown.length"><td colspan="13" class="fin-empty">No jobs match.</td></tr>
          <tr v-for="r in shown" :key="rowKey(r)" :class="rowClass(r)">
            <td>{{ r.client }}</td>
            <td>{{ r.clerk }}</td>
            <td>{{ dateText(r.date) }}</td>
            <td>{{ r.reference }}</td>
            <td class="addr">
              <span v-if="r.history_id" title="From the old spreadsheet, before InspectPro. Money only: there is no report.">{{ r.address }} <span class="pill">imported</span></span>
              <router-link v-else :to="`/inspections/${r.inspection_id}`">{{ r.address }}</router-link>
            </td>
            <td>{{ r.job }}</td>
            <td class="c">{{ r.size }}</td>
            <td class="num">
              <input class="amt" :class="{ manual: r.fee_source === 'manual', missing: r.fee == null }"
                     :value="r.fee ?? ''" :placeholder="r.fee == null ? 'set fee' : ''"
                     :title="r.fee_source === 'manual' ? 'Typed in. Clear it to use the rate card.' : r.fee == null ? 'No rate for this job and size' : 'From the rate card. Type to override.'"
                     @change="editAmount(r, 'fee', $event)" inputmode="decimal" />
            </td>
            <td class="num pay">{{ money(r.clerk_pay) }}</td>
            <td class="num">
              <input class="amt" :value="r.typing_fee ?? ''" @change="editAmount(r, 'typing_fee', $event)" inputmode="decimal" />
            </td>
            <td class="inv">
              <span v-if="r.invoice_status" :class="['pill', r.invoice_status]">{{ r.invoice_status }}</span>
              <template v-if="!r.history_id && r.invoice_status !== 'void'">
                <button v-if="r.invoice_status !== 'sent'" class="mini send" :disabled="!invoiceDue(r) || r.invoice_sent || busyInvoice === r.inspection_id"
                        :title="r.invoice_sent ? 'Already sent. Untick Invoice Sent to send it again' : invoiceDue(r) ? 'Create the invoice if needed, then email it to the client' : 'Available on the day of the job'"
                        @click="invoiceAction(r, 'send')">Send</button>
                <button class="mini" :disabled="!invoiceDue(r) || busyInvoice === r.inspection_id"
                        :title="invoiceDue(r) ? 'Download the invoice as a PDF' : 'Available on the day of the job'"
                        @click="download(r)">PDF</button>
              </template>
            </td>
            <td class="c">
              <input type="checkbox" :checked="r.invoice_sent" :disabled="savingId === rowKey(r) || r.invoice_status === 'sent'"
                     :title="r.invoice_status === 'sent' ? 'Sent by InspectPro' : 'Tick once the invoice has been sent'"
                     :aria-label="`Invoice sent: ${r.address}`" @change="save(r, { invoice_sent: $event.target.checked })" />
            </td>
            <td class="c">
              <input type="checkbox" :checked="r.paid" :disabled="savingId === rowKey(r)"
                     :aria-label="`Paid: ${r.address}`" @change="save(r, { paid: $event.target.checked })" />
            </td>
          </tr>
        </tbody>
        <tfoot v-if="shown.length">
          <tr><td colspan="7">{{ shown.length }} jobs shown · unpaid and past: {{ money(shownUnpaid) }}</td>
              <td class="num">{{ money(shownTotal) }}</td><td colspan="4"></td></tr>
        </tfoot>
      </table>
    </div>
  </div>
</template>

<style scoped>
.fin { max-width: 1400px; }
.fin-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: var(--space-4); }
.fin-head h1 { font-size: 21px; font-weight: 700; color: var(--text); margin: 0; }
.fin-btn { padding: 8px 14px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); background: #fff; font: inherit; font-size: var(--text-sm); cursor: pointer; }
.fin-actions { display: flex; gap: 8px; }
.fin-notice { background: var(--primary-soft); color: var(--primary); padding: 10px 14px; border-radius: var(--radius-sm); margin-bottom: var(--space-3); font-size: var(--text-sm); }
.inv { white-space: nowrap; }
.pill { font-size: var(--text-xs); padding: 2px 8px; border-radius: 99px; background: var(--bg-page); color: var(--text-muted); margin-right: 4px; }
.pill.sent { background: var(--success-soft); color: var(--success); }
.pill.generated { background: var(--warning-soft); color: #b45309; }
.mini { padding: 2px 8px; margin-right: 3px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); background: #fff; font: inherit; font-size: var(--text-xs); cursor: pointer; }
.mini:disabled { opacity: .4; cursor: default; }
.mini.send { background: var(--primary); border-color: var(--primary); color: #fff; font-weight: 600; }
.fin-btn:disabled { opacity: .5; cursor: default; }
.fin-error { background: var(--danger-soft); color: var(--danger); padding: 10px 14px; border-radius: var(--radius-sm); margin-bottom: var(--space-3); font-size: var(--text-sm); }

.fin-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: var(--space-3); margin-bottom: var(--space-4); }
.fin-card { background: var(--card-bg); border: var(--card-border); border-radius: var(--card-radius); box-shadow: var(--card-shadow); padding: var(--space-4); }
.fin-label { font-size: var(--label-size); font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--label-color); margin-bottom: 6px; }
.fin-big { font-size: 24px; font-weight: 700; color: var(--text); }
.fin-sub { font-size: var(--text-xs); color: var(--text-muted); margin-top: 2px; }
.fin-mini { width: 100%; font-size: var(--text-sm); border-collapse: collapse; }
.fin-mini td { padding: 2px 0; color: var(--text-label); }
.fin-mini td.num { text-align: right; color: var(--text); font-weight: 600; }
.fin-office td { border-top: 1px solid var(--border-light); padding-top: 4px; }
.fin-warn { color: var(--warning); }
.fin-table td.pay { color: var(--text-muted); }

.fin-filters { display: flex; flex-wrap: wrap; gap: var(--space-3); margin-bottom: var(--space-3); }
.fin-filters label { display: flex; flex-direction: column; gap: 3px; font-size: var(--text-xs); font-weight: 600; color: var(--text-label); }
.fin-filters label.grow { flex: 1; min-width: 180px; }
.fin-filters select, .fin-filters input { padding: 7px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; }

.fin-tablewrap { background: #fff; border: 1px solid var(--border-light); border-radius: var(--radius-lg); box-shadow: var(--shadow-sm); overflow-x: auto; }
.fin-table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.fin-table th { text-align: left; padding: 9px 10px; background: var(--bg-subtle); color: var(--text-label); font-size: var(--text-xs); text-transform: uppercase; letter-spacing: .04em; position: sticky; top: 0; white-space: nowrap; }
.fin-table td { padding: 6px 10px; border-top: 1px solid var(--border-light); vertical-align: middle; }
.fin-table .num { text-align: right; } .fin-table .c { text-align: center; }
.fin-table .addr { min-width: 260px; } .fin-table .addr a { color: var(--text); text-decoration: none; }
.fin-table .addr a:hover { color: var(--primary); text-decoration: underline; }
tr.owed td { background: #fbf3df; }
tr.upcoming td { background: #eef3fa; }
tr.cancelled td { color: var(--text-faint); font-style: italic; }
.fin-table tfoot td { font-weight: 600; background: var(--bg-subtle); border-top: 2px solid var(--border); }
.fin-empty { text-align: center; color: var(--text-muted); padding: 28px !important; }
.amt { width: 78px; text-align: right; border: 1px solid transparent; background: transparent; padding: 4px 6px; border-radius: var(--radius-sm); font: inherit; }
.amt:hover, .amt:focus { border-color: var(--border-input); background: #fff; }
.amt.manual { font-weight: 700; color: var(--primary); }
.amt.missing { border-color: var(--warning); background: var(--warning-soft); }
</style>
