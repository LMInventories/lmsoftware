<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../services/api'

const connectingId = ref(null)
const comingSoonModal = ref(false)
const comingSoonName  = ref('')

// ── Google OAuth ──────────────────────────────────────────────────────────────
// Status shared by Drive, Calendar, and Sheets cards
const googleStatus = ref({
  connected:    false,
  email:        '',
  has_drive:    false,
  has_calendar: false,
  has_sheets:   false,
})
const googleDisconnecting = ref(false)

// ── Google Drive — Force Sync panel ──────────────────────────────────────────
const showDrivePanel  = ref(false)
const driveSyncDate   = ref('')
const driveSyncing    = ref(false)
const driveSyncResult = ref(null)   // { total, synced, failed } | { error }

async function forceSyncDrive() {
  driveSyncing.value    = true
  driveSyncResult.value = null
  try {
    const body = driveSyncDate.value ? { since: driveSyncDate.value } : {}
    const res  = await api.http.post('/api/google/drive/force-sync', body, { timeout: 120000 })
    driveSyncResult.value = res.data
  } catch (e) {
    const msg = e.response?.data?.error || e.message || 'Sync failed — check your Google connection and try again.'
    driveSyncResult.value = { error: msg }
  } finally {
    driveSyncing.value = false
  }
}

// ── Google Sheets — Master Sheet config ───────────────────────────────────────
const showSheetsPanel  = ref(false)
const masterSheetId    = ref('')
const sheetsSaving     = ref(false)
const sheetsSaved      = ref(false)
const sheetsTestMsg    = ref('')
const sheetsTesting    = ref(false)

// ── Google Sheets — Force Sync panel ─────────────────────────────────────────
const showSheetsSyncPanel = ref(false)
const sheetsSyncDate      = ref('')
const sheetsSyncing       = ref(false)
const sheetsSyncResult    = ref(null)   // { total, synced, failed } | { error }

async function forceSyncSheets() {
  sheetsSyncing.value    = true
  sheetsSyncResult.value = null
  try {
    const body = sheetsSyncDate.value ? { since: sheetsSyncDate.value } : {}
    const res  = await api.http.post('/api/google/sheets/force-sync', body, { timeout: 200000 })
    sheetsSyncResult.value = res.data
  } catch (e) {
    const msg = e.response?.data?.error || e.message || 'Sync failed — check your Google connection and try again.'
    sheetsSyncResult.value = { error: msg }
  } finally {
    sheetsSyncing.value = false
  }
}

async function loadSheetsSettings() {
  try {
    const res = await api.getSystemSettings()
    masterSheetId.value = (res.data || {}).google_master_sheet_id || ''
  } catch (e) {
    console.error('Failed to load Sheets settings:', e)
  }
}

async function saveSheetsSettings() {
  sheetsSaving.value = true
  try {
    await api.updateSystemSettings({ google_master_sheet_id: masterSheetId.value.trim() })
    sheetsSaved.value = true
    setTimeout(() => sheetsSaved.value = false, 2500)
  } catch (e) {
    alert('Failed to save — please try again.')
  } finally {
    sheetsSaving.value = false
  }
}

async function loadGoogleStatus() {
  try {
    const res = await api.http.get('/api/google/status')
    googleStatus.value = res.data
  } catch (e) {
    // Not connected yet — keep defaults
  }
}

async function connectGoogle() {
  // The backend only hands a consent-screen link to a signed-in admin or manager.
  // Google then sends the browser back to /settings?tab=integrations&google=connected
  try {
    const res = await api.http.post('/api/google/auth-url')
    window.location.href = res.data.url
  } catch (e) {
    alert(e.response?.data?.error || 'Could not start Google sign-in — please try again.')
  }
}

async function disconnectGoogle() {
  if (!confirm('Disconnect Google? Drive uploads and Calendar sync will stop.')) return
  googleDisconnecting.value = true
  try {
    await api.http.delete('/api/google/disconnect')
    googleStatus.value = { connected: false, email: '', has_drive: false, has_calendar: false }
  } catch (e) {
    alert('Failed to disconnect — please try again.')
  } finally {
    googleDisconnecting.value = false
  }
}

// ── Microsoft OAuth ────────────────────────────────────────────────────────
// Status shared by Outlook Calendar, Teams, and OneDrive/SharePoint cards
const microsoftStatus = ref({
  connected: false, email: '', has_calendar: false, has_teams: false, has_onedrive: false,
})
const microsoftDisconnecting = ref(false)

async function loadMicrosoftStatus() {
  try {
    const res = await api.http.get('/api/microsoft/status')
    microsoftStatus.value = res.data
  } catch (e) {
    // Not connected yet — keep defaults
  }
}

function connectMicrosoft() {
  const base = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
  window.location.href = `${base}/api/microsoft/auth`
}

async function disconnectMicrosoft() {
  if (!confirm('Disconnect Microsoft? Outlook, Teams and OneDrive syncing will stop.')) return
  microsoftDisconnecting.value = true
  try {
    await api.http.delete('/api/microsoft/disconnect')
    microsoftStatus.value = { connected: false, email: '', has_calendar: false, has_teams: false, has_onedrive: false }
  } catch (e) {
    alert('Failed to disconnect — please try again.')
  } finally {
    microsoftDisconnecting.value = false
  }
}

// ── Dropbox OAuth ─────────────────────────────────────────────────────────
const dropboxStatus = ref({ connected: false, email: '' })
const dropboxDisconnecting = ref(false)

async function loadDropboxStatus() {
  try {
    const res = await api.http.get('/api/dropbox/status')
    dropboxStatus.value = res.data
  } catch (e) {
    // Not connected yet — keep defaults
  }
}

function connectDropbox() {
  const base = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
  window.location.href = `${base}/api/dropbox/auth`
}

async function disconnectDropbox() {
  if (!confirm('Disconnect Dropbox? Reports will no longer be pushed to Dropbox.')) return
  dropboxDisconnecting.value = true
  try {
    await api.http.delete('/api/dropbox/disconnect')
    dropboxStatus.value = { connected: false, email: '' }
  } catch (e) {
    alert('Failed to disconnect — please try again.')
  } finally {
    dropboxDisconnecting.value = false
  }
}

// ── Slack OAuth ───────────────────────────────────────────────────────────
const slackStatus = ref({ connected: false, team_name: '' })
const slackDisconnecting = ref(false)

async function loadSlackStatus() {
  try {
    const res = await api.http.get('/api/slack/status')
    slackStatus.value = res.data
  } catch (e) {
    // Not connected yet — keep defaults
  }
}

function connectSlack() {
  const base = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
  window.location.href = `${base}/api/slack/auth`
}

async function disconnectSlack() {
  if (!confirm('Disconnect Slack? Notifications will stop posting to your workspace.')) return
  slackDisconnecting.value = true
  try {
    await api.http.delete('/api/slack/disconnect')
    slackStatus.value = { connected: false, team_name: '' }
  } catch (e) {
    alert('Failed to disconnect — please try again.')
  } finally {
    slackDisconnecting.value = false
  }
}

// ── Slack — destination channel config panel ─────────────────────────────
const showSlackPanel = ref(false)
const slackChannelId = ref('')
const slackSaving     = ref(false)
const slackSaved      = ref(false)

async function loadSlackChannelSettings() {
  try {
    const res = await api.getSystemSettings()
    slackChannelId.value = (res.data || {}).slack_channel_id || ''
  } catch (e) {
    console.error('Failed to load Slack settings:', e)
  }
}

async function saveSlackChannel() {
  slackSaving.value = true
  try {
    await api.updateSystemSettings({ slack_channel_id: slackChannelId.value.trim() })
    slackSaved.value = true
    setTimeout(() => slackSaved.value = false, 2500)
  } catch (e) {
    alert('Failed to save — please try again.')
  } finally {
    slackSaving.value = false
  }
}

// ── Telegram — per-user chat linking ──────────────────────────────────────
// Unlike the other integrations here, this isn't one workspace-wide OAuth
// connection — every staff member links their own Telegram chat to their own
// login, so the bot can act as them (same role permissions as the webapp).
const showTelegramPanel  = ref(false)
const telegramStatus     = ref({ linked: false, telegram_username: '', telegram_first_name: '', linked_at: '' })
const telegramGenerating = ref(false)
const telegramUnlinking  = ref(false)
const telegramCode       = ref(null)   // { code, expires_at, bot_username } | null

async function loadTelegramStatus() {
  try {
    const res = await api.http.get('/api/telegram/status')
    telegramStatus.value = res.data
  } catch (e) {
    // Not linked yet — keep defaults
  }
}

async function generateTelegramCode() {
  telegramGenerating.value = true
  try {
    const res = await api.http.post('/api/telegram/link-code')
    telegramCode.value = res.data
  } catch (e) {
    alert(e.response?.data?.error || 'Failed to generate a code — please try again.')
  } finally {
    telegramGenerating.value = false
  }
}

async function unlinkTelegram() {
  if (!confirm('Unlink Telegram? You will no longer be able to add properties, book inspections, email reports, update invoices or look things up from the bot.')) return
  telegramUnlinking.value = true
  try {
    await api.http.delete('/api/telegram/unlink')
    telegramStatus.value = { linked: false, telegram_username: '', telegram_first_name: '', linked_at: '' }
    telegramCode.value = null
  } catch (e) {
    alert('Failed to unlink — please try again.')
  } finally {
    telegramUnlinking.value = false
  }
}

// ── Zapier — API key groundwork ───────────────────────────────────────────
// Zapier doesn't have a "connect account" login screen — a real integration
// means InspectPro gets listed on Zapier's platform and Zapier's own users
// connect TO InspectPro using this key. This panel just generates/reveals it.
const showZapierPanel = ref(false)
const zapierStatus     = ref({ configured: false, last4: '', generated_at: '' })
const zapierGenerating = ref(false)
const zapierRevoking   = ref(false)
const zapierNewKey     = ref('')   // full plaintext key — only ever held here, shown once
const zapierCopied     = ref(false)

async function loadZapierStatus() {
  try {
    const res = await api.http.get('/api/zapier/status')
    zapierStatus.value = res.data
  } catch (e) {
    // Not configured yet — keep defaults
  }
}

async function generateZapierKey() {
  if (zapierStatus.value.configured && !confirm('Generate a new key? The existing key will stop working immediately.')) return
  zapierGenerating.value = true
  try {
    const res = await api.http.post('/api/zapier/generate-key')
    zapierNewKey.value = res.data.api_key
    await loadZapierStatus()
  } catch (e) {
    alert('Failed to generate a key — please try again.')
  } finally {
    zapierGenerating.value = false
  }
}

async function revokeZapierKey() {
  if (!confirm('Revoke the Zapier API key? Any connected Zap will stop working.')) return
  zapierRevoking.value = true
  try {
    await api.http.delete('/api/zapier/revoke-key')
    zapierNewKey.value = ''
    await loadZapierStatus()
  } catch (e) {
    alert('Failed to revoke — please try again.')
  } finally {
    zapierRevoking.value = false
  }
}

async function copyZapierKey() {
  try {
    await navigator.clipboard.writeText(zapierNewKey.value)
    zapierCopied.value = true
    setTimeout(() => zapierCopied.value = false, 2000)
  } catch (e) {
    // Clipboard API unavailable — the key is still visible to copy manually
  }
}

// ── Generalised OAuth helpers (Google / Microsoft / Dropbox / Slack) ──────
function isAnyOAuth(integration) {
  return !!(integration.googleOAuth || integration.microsoftOAuth || integration.dropboxOAuth || integration.slackOAuth)
}
function oauthProviderConnected(integration) {
  if (integration.googleOAuth)    return googleStatus.value.connected
  if (integration.microsoftOAuth) return microsoftStatus.value.connected
  if (integration.dropboxOAuth)   return dropboxStatus.value.connected
  if (integration.slackOAuth)     return slackStatus.value.connected
  return false
}
function isOAuthConnected(integration) {
  if (!oauthProviderConnected(integration)) return false
  if (!integration.scopeKey) return true
  const status =
    integration.googleOAuth    ? googleStatus.value :
    integration.microsoftOAuth ? microsoftStatus.value : null
  return !!(status && status[integration.scopeKey])
}
function oauthLabel(integration) {
  if (integration.slackOAuth) return slackStatus.value.team_name
  if (integration.googleOAuth) return googleStatus.value.email
  if (integration.microsoftOAuth) return microsoftStatus.value.email
  if (integration.dropboxOAuth) return dropboxStatus.value.email
  return ''
}
function connectOAuth(integration) {
  if (integration.googleOAuth)    return connectGoogle()
  if (integration.microsoftOAuth) return connectMicrosoft()
  if (integration.dropboxOAuth)   return connectDropbox()
  if (integration.slackOAuth)     return connectSlack()
}
function disconnectOAuth(integration) {
  if (integration.googleOAuth)    return disconnectGoogle()
  if (integration.microsoftOAuth) return disconnectMicrosoft()
  if (integration.dropboxOAuth)   return disconnectDropbox()
  if (integration.slackOAuth)     return disconnectSlack()
}
function anyDisconnecting() {
  return googleDisconnecting.value || microsoftDisconnecting.value || dropboxDisconnecting.value || slackDisconnecting.value
}

onMounted(async () => {
  // Default force-sync date to 30 days ago
  const d = new Date()
  d.setDate(d.getDate() - 30)
  driveSyncDate.value  = d.toISOString().slice(0, 10)
  sheetsSyncDate.value = d.toISOString().slice(0, 10)

  await Promise.all([
    loadGoogleStatus(),
    loadSheetsSettings(),
    loadMicrosoftStatus(),
    loadDropboxStatus(),
    loadSlackStatus(),
    loadSlackChannelSettings(),
    loadZapierStatus(),
    loadTelegramStatus(),
  ])

  // Handle redirect-back from an OAuth provider
  const params = new URLSearchParams(window.location.search)
  const results = {
    google:    { result: params.get('google'),    reload: loadGoogleStatus,    label: 'Google' },
    microsoft: { result: params.get('microsoft'), reload: loadMicrosoftStatus, label: 'Microsoft' },
    dropbox:   { result: params.get('dropbox'),   reload: loadDropboxStatus,   label: 'Dropbox' },
    slack:     { result: params.get('slack'),     reload: loadSlackStatus,     label: 'Slack' },
  }
  for (const { result, reload, label } of Object.values(results)) {
    if (result === 'connected') {
      await reload()
      window.history.replaceState({}, '', window.location.pathname + '?tab=integrations')
    } else if (result === 'error') {
      alert(`${label} authorisation failed — please try again.`)
      window.history.replaceState({}, '', window.location.pathname + '?tab=integrations')
    }
  }
})

// ── Integration catalogue ─────────────────────────────────────────────────────
// status: 'available' | 'configured' | 'coming_soon'
const integrations = [
  // ─ Calendars ──────────────────────────────────────────────────────────────
  {
    id: 'google_calendar',
    category: 'Calendars',
    name: 'Google Calendar',
    logo: 'https://cdn.simpleicons.org/googlecalendar',
    description: 'Sync inspection schedules directly with Google Calendar. Clerks see their day\'s jobs, managers see team availability, and clients can be sent calendar invites automatically.',
    color: '#4285F4',
    status: 'available',
    badge: 'Free',
    googleOAuth: true,
    scopeKey: 'has_calendar',
  },
  {
    id: 'outlook_calendar',
    category: 'Calendars',
    name: 'Microsoft Outlook / 365',
    logo: 'https://cdn.simpleicons.org/microsoftoutlook',
    description: 'Sync with Outlook calendars and Microsoft Teams. Ideal for agencies already on the Microsoft ecosystem.',
    color: '#0078D4',
    status: 'available',
    badge: 'Free',
    microsoftOAuth: true,
    scopeKey: 'has_calendar',
  },
  {
    id: 'apple_calendar',
    category: 'Calendars',
    name: 'Apple Calendar',
    logo: 'https://cdn.simpleicons.org/applecalendar',
    description: 'Push inspection appointments to iCloud Calendar via CalDAV. Useful for clerks on iPhone.',
    color: '#FF3B30',
    status: 'coming_soon',
    badge: 'Free',
  },

  // ─ Communication ─────────────────────────────────────────────────────────
  {
    id: 'slack',
    category: 'Communication',
    name: 'Slack',
    logo: 'https://cdn.simpleicons.org/slack',
    description: 'Post notifications to Slack channels when inspections are completed, reports are ready, or urgent defects are flagged.',
    color: '#4A154B',
    status: 'available',
    badge: 'Free tier',
    slackOAuth: true,
  },
  {
    id: 'telegram',
    category: 'Communication',
    name: 'Telegram Bot',
    logo: 'https://cdn.simpleicons.org/telegram',
    description: 'Add properties, book inspections, email reports, update invoices and look things up by messaging the InspectPro bot (/property, /inspection, /share, /invoice, /lookup). For admins and managers — each links their own account, and the bot always confirms before creating anything.',
    color: '#26A5E4',
    status: 'available',
    badge: 'Free',
    configurable: true,
  },
  {
    id: 'ms_teams',
    category: 'Communication',
    name: 'Microsoft Teams',
    logo: 'https://cdn.simpleicons.org/microsoftteams',
    description: 'Send inspection status updates to Teams channels. Ideal for letting agencies already using Microsoft 365. Posting to a channel may require your Microsoft 365 admin to grant consent the first time.',
    color: '#6264A7',
    status: 'available',
    badge: 'Free tier',
    microsoftOAuth: true,
    scopeKey: 'has_teams',
  },

  // ─ Finance ───────────────────────────────────────────────────────────────
  {
    id: 'xero',
    category: 'Finance',
    name: 'Xero',
    logo: 'https://cdn.simpleicons.org/xero',
    description: 'Automatically raise invoices in Xero when an inspection report is marked complete. Track revenue per client and clerk.',
    color: '#13B5EA',
    status: 'coming_soon',
    badge: 'Popular UK',
  },
  {
    id: 'stripe',
    category: 'Finance',
    name: 'Stripe',
    logo: 'https://cdn.simpleicons.org/stripe',
    description: 'Collect payments for inspection reports online. Useful if you offer a pay-per-report model or want to bill clients directly.',
    color: '#635BFF',
    status: 'coming_soon',
    badge: 'Free to set up',
  },
  {
    id: 'quickbooks',
    category: 'Finance',
    name: 'QuickBooks',
    logo: 'https://cdn.simpleicons.org/quickbooks',
    description: 'Sync completed inspections to QuickBooks as invoices or billable items.',
    color: '#2CA01C',
    status: 'coming_soon',
  },

  // ─ Document Management ────────────────────────────────────────────────────
  {
    id: 'google_sheets',
    category: 'Document Management',
    name: 'Google Sheets — Master Sheet',
    logo: 'https://cdn.simpleicons.org/googlesheets',
    description: 'Automatically append a row to your master job-records spreadsheet whenever a new inspection is created. Writes: Client, Clerk, Date, Reference, Address, Job, Size — leaving your formula columns (H, I, J) untouched.',
    color: '#34A853',
    status: 'available',
    badge: 'Free',
    googleOAuth: true,
    scopeKey: 'has_sheets',
    configurable: true,
  },
  {
    id: 'google_drive',
    category: 'Document Management',
    name: 'Google Drive',
    logo: 'https://cdn.simpleicons.org/googledrive',
    description: 'Automatically upload completed PDF reports to Google Drive, organised by client and property. Reports land in InspectPro Reports / {Client} / {Property} the moment an inspection is marked complete.',
    color: '#4285F4',
    status: 'available',
    badge: 'Free',
    benefit: 'Reports backed up automatically',
    googleOAuth: true,
    scopeKey: 'has_drive',
  },
  {
    id: 'dropbox',
    category: 'Document Management',
    name: 'Dropbox',
    logo: 'https://cdn.simpleicons.org/dropbox',
    description: 'Push reports to Dropbox folders shared with clients or landlords for easy access without logging in.',
    color: '#0061FF',
    status: 'available',
    badge: 'Free tier',
    dropboxOAuth: true,
  },
  {
    id: 'onedrive',
    category: 'Document Management',
    name: 'OneDrive / SharePoint',
    logo: 'https://cdn.simpleicons.org/onedrive',
    description: 'Store reports in Microsoft OneDrive or SharePoint — ideal for corporate agencies on Microsoft 365.',
    color: '#0078D4',
    status: 'available',
    microsoftOAuth: true,
    scopeKey: 'has_onedrive',
  },

  // ─ Automation ────────────────────────────────────────────────────────────
  {
    id: 'zapier',
    category: 'Automation',
    name: 'Zapier',
    logo: 'https://cdn.simpleicons.org/zapier',
    description: 'Connect InspectPro to 5,000+ apps via Zapier Zaps — without any code. Trigger workflows when inspections are created, completed, or moved to review.',
    color: '#FF4A00',
    status: 'available',
    badge: 'API key',
    configurable: true,
  },
  {
    id: 'make',
    category: 'Automation',
    name: 'Make (Integromat)',
    logo: 'https://cdn.simpleicons.org/make',
    description: 'Build powerful multi-step automations with Make\'s visual flow editor. A more flexible alternative to Zapier, with a generous free tier.',
    color: '#6D00CC',
    status: 'coming_soon',
    badge: 'Free tier',
  },
  {
    id: 'n8n',
    category: 'Automation',
    name: 'n8n',
    logo: 'https://cdn.simpleicons.org/n8n',
    description: 'Open-source automation you can self-host. Connect InspectPro to your own internal tools with full control over data.',
    color: '#EA4B71',
    status: 'coming_soon',
    badge: 'Free / Self-hosted',
  },
]

// Group by category

// Services in use (or needing re-authorisation) go first as full cards; the
// rest sit under "Other integrations", collapsed unless nothing is set up yet.
function isSetUp(i) {
  if (isAnyOAuth(i)) return oauthProviderConnected(i)
  if (i.id === 'zapier') return !!zapierStatus.value.configured
  if (i.id === 'telegram') return !!telegramStatus.value.linked
  return false
}
const connectedIntegrations = computed(() => integrations.filter(isSetUp))
const sections = computed(() => {
  const others = integrations.filter(i => !isSetUp(i))
  return [
    { key: 'connected', title: 'Connected', items: connectedIntegrations.value, collapsible: false },
    { key: 'other', title: 'Other integrations', items: others, collapsible: true, open: !connectedIntegrations.value.length },
  ]
})
function categoriesOf(items) { return [...new Set(items.map(i => i.category))] }

function handleConnect(integration) {
  if (integration.status === 'coming_soon') {
    comingSoonName.value = integration.name
    comingSoonModal.value = true
    return
  }
  if (integration.configurable) {
    if (integration.id === 'google_sheets') { showSheetsPanel.value = true }
    if (integration.id === 'zapier') { showZapierPanel.value = true }
    if (integration.id === 'telegram') { showTelegramPanel.value = true; telegramCode.value = null }
    return
  }
  if (isAnyOAuth(integration)) {
    // Cards sharing one provider connection (e.g. all 3 Microsoft cards) share this state
    if (oauthProviderConnected(integration)) {
      // Already connected — clicking again opens disconnect confirmation
      disconnectOAuth(integration)
    } else {
      connectOAuth(integration)
    }
    return
  }
}
</script>

<template>
  <div class="integrations">
    <!-- Header -->
    <div class="section-header">
      <div>
        <h2 class="set-banner">Integrations</h2>
        <p class="section-sub">Connect InspectPro to the tools your team already uses. Free connections are available for the apps below — more coming soon.</p>
      </div>
    </div>

    <!-- Connected first, then everything else collapsed by category -->
    <template v-for="sec in sections" :key="sec.key">
    <component
      :is="sec.collapsible ? 'details' : 'section'"
      v-if="sec.items.length"
      :class="['int-section', { 'int-section--other': sec.collapsible }]"
      :open="sec.collapsible ? sec.open : undefined"
    >
    <summary v-if="sec.collapsible" class="int-summary">{{ sec.title }} <span class="int-summary-count">{{ sec.items.length }}</span></summary>
    <h3 v-else class="int-section-title set-sub">{{ sec.title }}</h3>
    <div v-for="cat in (sec.collapsible ? categoriesOf(sec.items) : ['all'])" :key="cat" class="category-block">
      <h3 v-if="sec.collapsible" class="category-title">{{ cat }}</h3>
      <div class="cards-grid">
        <div
          v-for="integration in (sec.collapsible ? sec.items.filter(i => i.category === cat) : sec.items)"
          :key="integration.id"
          class="int-card"
          :class="{ 'int-card--available': integration.status === 'available' }"
        >
          <!-- Icon + badges row -->
          <div class="card-top">
            <div class="int-icon" :style="{ background: integration.color + '18', borderColor: integration.color + '30' }">
              <img v-if="integration.logo" :src="integration.logo" :alt="integration.name" class="int-logo-img" />
              <span v-else-if="integration.logoText" class="int-logo-text" :style="{ color: integration.color }">{{ integration.logoText }}</span>
            </div>
            <div class="badge-row">
              <span v-if="integration.badge" class="badge badge--info">{{ integration.badge }}</span>
              <span v-if="integration.status === 'available'" class="badge badge--available">Available</span>
              <span v-if="integration.status === 'coming_soon'" class="badge badge--soon">Coming Soon</span>
            </div>
          </div>

          <!-- Name + description -->
          <div class="int-name">{{ integration.name }}</div>
          <p class="int-desc">{{ integration.description }}</p>

          <!-- Benefit callout (for featured integrations) -->
          <div v-if="integration.benefit" class="int-benefit">
            <span>💡</span> {{ integration.benefit }}
          </div>

          <!-- Connected badge (shown under description for connected OAuth cards) -->
          <div
            v-if="isAnyOAuth(integration) && isOAuthConnected(integration)"
            class="int-connected-row"
          >
            <span class="int-connected-badge">✓ Connected — {{ oauthLabel(integration) }}</span>
            <button class="int-reauth-btn" @click.stop="connectOAuth(integration)" title="Re-run sign-in if the connection is broken">
              Reconnect →
            </button>
            <button
              v-if="integration.id === 'google_drive'"
              class="int-reauth-btn int-reauth-btn--sync"
              @click.stop="showDrivePanel = true; driveSyncResult = null"
              title="Re-upload completed reports that may have been missed"
            >
              Force Sync →
            </button>
            <button
              v-if="integration.id === 'google_sheets'"
              class="int-reauth-btn int-reauth-btn--sync"
              @click.stop="showSheetsSyncPanel = true; sheetsSyncResult = null"
              title="Back-fill inspections that may be missing from the master sheet"
            >
              Force Sync →
            </button>
            <button
              v-if="integration.id === 'slack'"
              class="int-reauth-btn int-reauth-btn--sync"
              @click.stop="showSlackPanel = true"
              title="Choose which channel notifications post to"
            >
              Configure Channel →
            </button>
          </div>

          <!-- CTA -->
          <button
            class="int-btn"
            :class="[
              integration.status !== 'available' ? 'int-btn--soon' :
              (isAnyOAuth(integration) && oauthProviderConnected(integration)) ? 'int-btn--configured' :
              (integration.id === 'zapier' && zapierStatus.configured) ? 'int-btn--configured' :
              (integration.id === 'telegram' && telegramStatus.linked) ? 'int-btn--configured' :
              'int-btn--connect'
            ]"
            @click="handleConnect(integration)"
            :disabled="connectingId === integration.id || anyDisconnecting()"
          >
            <span v-if="connectingId === integration.id">Connecting…</span>
            <span v-else-if="isAnyOAuth(integration) && isOAuthConnected(integration)">✓ Connected — Disconnect</span>
            <span v-else-if="isAnyOAuth(integration) && oauthProviderConnected(integration) && !isOAuthConnected(integration)">Re-authorise →</span>
            <span v-else-if="integration.id === 'zapier' && zapierStatus.configured">✓ Configured — Manage</span>
            <span v-else-if="integration.id === 'telegram' && telegramStatus.linked">✓ Linked — Manage</span>
            <span v-else-if="integration.status === 'available'">Connect →</span>
            <span v-else>Notify Me</span>
          </button>
        </div>
      </div>
    </div>
    </component>
    </template>

    <!-- Google Sheets — Master Sheet config panel -->
    <div v-if="showSheetsPanel" class="modal-overlay" @click.self="showSheetsPanel = false">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">📊</div>
        <h3>Google Sheets — Master Sheet</h3>
        <p class="modal-sub">
          When a new inspection is created, InspectPro will append one row to your master sheet automatically —
          no Zapier or intermediate intake sheet required.
        </p>

        <div v-if="!googleStatus.connected" class="config-notice config-notice--warn">
          ⚠ <strong>Google not connected.</strong> Connect your Google account first
          (Settings → Integrations → Google Drive / Calendar) then re-open this panel.
        </div>
        <div v-else-if="!googleStatus.has_sheets" class="config-notice config-notice--warn">
          ⚠ <strong>Sheets permission not granted.</strong>
          Your current Google connection was made before the Sheets scope was added.
          Please <a href="#" @click.prevent="connectGoogle()">re-authorise Google</a> to add spreadsheet access.
        </div>
        <div v-else class="config-notice">
          ✅ Connected as <strong>{{ googleStatus.email }}</strong> — spreadsheet access granted.
        </div>

        <div class="config-fields" style="margin-top:16px;">
          <div class="config-field">
            <label>Spreadsheet ID</label>
            <input
              v-model="masterSheetId"
              type="text"
              class="config-input"
              placeholder="e.g. 1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"
            />
            <p class="field-hint">
              Found in the sheet URL:
              <code>docs.google.com/spreadsheets/d/<strong>[ID here]</strong>/edit</code>
            </p>
          </div>
        </div>

        <div class="config-notice" style="margin-top:12px; font-size:12px; color:#475569;">
          <strong>Column order InspectPro writes (must match your header row):</strong><br>
          A: Client &nbsp;·&nbsp; B: Clerk &nbsp;·&nbsp; C: Date &nbsp;·&nbsp; D: Reference &nbsp;·&nbsp; E: Address &nbsp;·&nbsp; F: Job &nbsp;·&nbsp; G: Size
          <br><span style="color:#94a3b8;">Columns H, I, J (your formulas &amp; tick boxes) are not touched.</span>
        </div>

        <div class="config-status" v-if="masterSheetId && googleStatus.has_sheets">
          ✅ Ready — rows will be appended to this sheet when inspections are created.
        </div>
        <div class="config-status config-status--warn" v-else-if="!masterSheetId">
          ⚠ Enter a Spreadsheet ID above to enable.
        </div>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showSheetsPanel = false">Close</button>
          <transition name="fade">
            <span v-if="sheetsSaved" class="saved-badge">✓ Saved</span>
          </transition>
          <button class="btn-primary" :disabled="sheetsSaving || !googleStatus.has_sheets" @click="saveSheetsSettings">
            {{ sheetsSaving ? 'Saving…' : 'Save' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Google Sheets — Force Sync panel -->
    <div v-if="showSheetsSyncPanel" class="modal-overlay" @click.self="showSheetsSyncPanel = false">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">📊</div>
        <h3>Force Sync to Master Sheet</h3>
        <p class="modal-sub">
          Back-fills inspections that may be missing a row — e.g. after the Google connection
          dropped and new inspections weren't added automatically.
          Only inspections created on or after the date below will be processed (max 100).
          Safe to run repeatedly — existing rows are updated in place, not duplicated.
        </p>

        <div class="config-fields" style="margin-top:16px;">
          <div class="config-field">
            <label>Sync inspections created from</label>
            <input
              v-model="sheetsSyncDate"
              type="date"
              class="config-input"
            />
            <p class="field-hint">Defaults to the last 30 days. Widen the range if you suspect older inspections are missing.</p>
          </div>
        </div>

        <div v-if="sheetsSyncResult && !sheetsSyncResult.error" style="margin-top:12px; width:100%;">
          <div class="config-status">
            <template v-if="sheetsSyncResult.total === 0">
              No inspections found in the selected date range.
            </template>
            <template v-else>
              ✅ Synced {{ sheetsSyncResult.synced }} new inspection{{ sheetsSyncResult.synced !== 1 ? 's' : '' }}
              to the master sheet ({{ sheetsSyncResult.skipped }} already present, skipped).
            </template>
          </div>
          <div v-if="sheetsSyncResult.failed && sheetsSyncResult.failed.length" class="config-status config-status--warn" style="margin-top:8px;">
            ⚠ {{ sheetsSyncResult.failed.length }} inspection{{ sheetsSyncResult.failed.length !== 1 ? 's' : '' }} could not be synced.
            Check the server logs for details (inspection IDs: {{ sheetsSyncResult.failed.map(f => f.id).join(', ') }}).
          </div>
          <div v-if="sheetsSyncResult.truncated" class="config-status config-status--warn" style="margin-top:8px;">
            ⚠ Not all inspections were processed — the sync hit the time limit. Click Sync Now again to continue.
          </div>
        </div>
        <div v-if="sheetsSyncResult && sheetsSyncResult.error" class="config-status config-status--warn" style="margin-top:12px; width:100%;">
          ⚠ {{ sheetsSyncResult.error }}
        </div>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showSheetsSyncPanel = false">Close</button>
          <button class="btn-primary" :disabled="sheetsSyncing" @click="forceSyncSheets">
            {{ sheetsSyncing ? 'Syncing…' : 'Sync Now' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Google Drive — Force Sync panel -->
    <div v-if="showDrivePanel" class="modal-overlay" @click.self="showDrivePanel = false">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">📂</div>
        <h3>Force Sync to Google Drive</h3>
        <p class="modal-sub">
          Re-uploads completed report PDFs that may have been missed due to connection issues.
          Only reports marked complete on or after the date below will be processed (max 100).
        </p>

        <div class="config-fields" style="margin-top:16px;">
          <div class="config-field">
            <label>Sync reports completed from</label>
            <input
              v-model="driveSyncDate"
              type="date"
              class="config-input"
            />
            <p class="field-hint">Defaults to the last 30 days. Widen the range if you suspect older reports are missing.</p>
          </div>
        </div>

        <div v-if="driveSyncResult && !driveSyncResult.error" style="margin-top:12px; width:100%;">
          <div class="config-status" v-if="driveSyncResult.synced > 0 || driveSyncResult.total === 0">
            <template v-if="driveSyncResult.total === 0">
              No completed reports found in the selected date range.
            </template>
            <template v-else>
              ✅ Synced {{ driveSyncResult.synced }} of {{ driveSyncResult.total }} report{{ driveSyncResult.total !== 1 ? 's' : '' }} to Drive.
            </template>
          </div>
          <div v-if="driveSyncResult.failed && driveSyncResult.failed.length" class="config-status config-status--warn" style="margin-top:8px;">
            ⚠ {{ driveSyncResult.failed.length }} report{{ driveSyncResult.failed.length !== 1 ? 's' : '' }} could not be synced.
            Check the server logs for details (inspection IDs: {{ driveSyncResult.failed.map(f => f.id).join(', ') }}).
          </div>
          <div v-if="driveSyncResult.truncated" class="config-status config-status--warn" style="margin-top:8px;">
            ⚠ Not all reports were processed — the sync hit the time limit. Click Sync Now again to continue.
          </div>
        </div>
        <div v-if="driveSyncResult && driveSyncResult.error" class="config-status config-status--warn" style="margin-top:12px; width:100%;">
          ⚠ {{ driveSyncResult.error }}
        </div>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showDrivePanel = false">Close</button>
          <button class="btn-primary" :disabled="driveSyncing" @click="forceSyncDrive">
            {{ driveSyncing ? 'Syncing…' : 'Sync Now' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Slack — destination channel config panel -->
    <div v-if="showSlackPanel" class="modal-overlay" @click.self="showSlackPanel = false">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">💬</div>
        <h3>Slack — Notification Channel</h3>
        <p class="modal-sub">
          Choose the channel InspectPro posts to when inspections are completed, reports are
          ready, or urgent defects are flagged.
        </p>

        <div v-if="!slackStatus.connected" class="config-notice config-notice--warn">
          ⚠ <strong>Slack not connected.</strong> Connect Slack first (Settings → Integrations →
          Slack) then re-open this panel.
        </div>
        <div v-else class="config-notice">
          ✅ Connected to <strong>{{ slackStatus.team_name }}</strong>.
        </div>

        <div class="config-fields" style="margin-top:16px;">
          <div class="config-field">
            <label>Channel ID</label>
            <input
              v-model="slackChannelId"
              type="text"
              class="config-input"
              placeholder="e.g. C0123ABCDEF"
            />
            <p class="field-hint">
              Right-click the channel in Slack → View channel details → copy the Channel ID at
              the bottom. The InspectPro bot must be invited to the channel first.
            </p>
          </div>
        </div>

        <div class="config-status" v-if="slackChannelId && slackStatus.connected">
          ✅ Ready — notifications will post to this channel.
        </div>
        <div class="config-status config-status--warn" v-else-if="!slackChannelId">
          ⚠ Enter a Channel ID above to enable.
        </div>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showSlackPanel = false">Close</button>
          <transition name="fade">
            <span v-if="slackSaved" class="saved-badge">✓ Saved</span>
          </transition>
          <button class="btn-primary" :disabled="slackSaving || !slackStatus.connected" @click="saveSlackChannel">
            {{ slackSaving ? 'Saving…' : 'Save' }}
          </button>
        </div>
      </div>
    </div>

    <!-- Zapier — API key panel -->
    <div v-if="showZapierPanel" class="modal-overlay" @click.self="showZapierPanel = false; zapierNewKey = ''">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">⚡</div>
        <h3>Zapier — API Key</h3>
        <p class="modal-sub">
          Zapier doesn't have a "log in" screen the way Google or Microsoft do — instead,
          Zapier's own users connect <em>to</em> InspectPro using an API key. Generate one below
          to authenticate requests from a Zapier integration. (Publishing InspectPro as a Zapier
          app with real triggers/actions is separate follow-up work — this key is the InspectPro
          side of the groundwork for that.)
        </p>

        <div v-if="zapierNewKey" class="config-notice">
          <strong>Copy this key now — it won't be shown again.</strong>
          <div style="display:flex; gap:8px; align-items:center; margin-top:8px;">
            <code style="flex:1; background:#f1f5f9; padding:6px 8px; border-radius:6px; font-size:12px; word-break:break-all;">{{ zapierNewKey }}</code>
            <button class="btn-secondary" style="white-space:nowrap;" @click="copyZapierKey">
              {{ zapierCopied ? 'Copied ✓' : 'Copy' }}
            </button>
          </div>
        </div>
        <div v-else-if="zapierStatus.configured" class="config-status">
          ✅ Key configured — ends in <strong>{{ zapierStatus.last4 }}</strong>
        </div>
        <div v-else class="config-status config-status--warn">
          No API key generated yet.
        </div>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showZapierPanel = false; zapierNewKey = ''">Close</button>
          <button
            v-if="zapierStatus.configured"
            class="btn-secondary"
            :disabled="zapierRevoking"
            @click="revokeZapierKey"
          >
            {{ zapierRevoking ? 'Revoking…' : 'Revoke' }}
          </button>
          <button class="btn-primary" :disabled="zapierGenerating" @click="generateZapierKey">
            {{ zapierGenerating ? 'Generating…' : (zapierStatus.configured ? 'Regenerate Key' : 'Generate Key') }}
          </button>
        </div>
      </div>
    </div>

    <!-- Telegram — link panel -->
    <div v-if="showTelegramPanel" class="modal-overlay" @click.self="showTelegramPanel = false">
      <div class="modal modal--wide">
        <div class="modal-icon" style="font-size:28px;">💬</div>
        <h3>Telegram Bot</h3>
        <p class="modal-sub">
          Link your account, then message the bot in plain English — "book an inspection at
          12 Smith St for Thursday" or "add a new property for Acme Lettings". It always shows
          you a summary and waits for your confirmation before creating anything.
        </p>

        <div v-if="telegramStatus.linked" class="config-notice">
          ✅ Linked to Telegram{{ telegramStatus.telegram_username ? ' as @' + telegramStatus.telegram_username : '' }}.
        </div>

        <template v-else>
          <div v-if="!telegramCode" class="config-status config-status--warn">
            ⚠ Not linked yet — generate a code below and send it to the bot.
          </div>
          <div v-else class="config-notice">
            <strong>Message the bot to finish linking:</strong>
            <div style="margin-top:8px; font-size:13px;">
              1. Open Telegram and search for
              <strong>{{ telegramCode.bot_username ? '@' + telegramCode.bot_username : 'the InspectPro bot' }}</strong><br>
              2. Send it:
              <code style="background:#f1f5f9; padding:2px 6px; border-radius:5px;">/link {{ telegramCode.code }}</code>
            </div>
            <p class="field-hint" style="margin-top:8px;">Code expires at {{ new Date(telegramCode.expires_at).toLocaleTimeString() }}.</p>
          </div>
        </template>

        <div class="modal-actions">
          <button class="btn-secondary" @click="showTelegramPanel = false">Close</button>
          <button
            v-if="telegramStatus.linked"
            class="btn-secondary"
            :disabled="telegramUnlinking"
            @click="unlinkTelegram"
          >
            {{ telegramUnlinking ? 'Unlinking…' : 'Unlink' }}
          </button>
          <button v-else class="btn-primary" :disabled="telegramGenerating" @click="generateTelegramCode">
            {{ telegramGenerating ? 'Generating…' : (telegramCode ? 'Generate New Code' : 'Generate Code') }}
          </button>
        </div>
      </div>
    </div>

    <!-- Coming Soon modal -->
    <div v-if="comingSoonModal" class="modal-overlay" @click.self="comingSoonModal = false">
      <div class="modal">
        <div class="modal-icon">🔔</div>
        <h3>{{ comingSoonName }}</h3>
        <p>This integration is on the roadmap. We'll notify admins as soon as it's available.</p>
        <button class="btn-primary" @click="comingSoonModal = false">OK</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.integrations { max-width: 1100px; }

.section-header { margin-bottom: 28px; }
h2 { font-size: 22px; font-weight: 700; color: #1e293b; margin: 0 0 6px; }
.section-sub { font-size: 14px; color: #64748b; line-height: 1.5; max-width: 680px; }

/* ─ Category ────────────────────────────────────────────────────────────── */
.category-block { margin-bottom: 36px; }
.int-section { margin-bottom: 28px; }
.int-section-title { font-size: 13px; font-weight: 700; color: #1e293b; margin: 0 0 12px; }
.int-section .category-block:last-child { margin-bottom: 0; }
.int-section--other { border: 1px solid #e8ecf1; border-radius: 12px; padding: 0 18px; background: #fafbfc; }
.int-section--other[open] { padding-bottom: 18px; }
.int-summary { cursor: pointer; padding: 14px 0; font-size: 13px; font-weight: 700; color: #1e293b; list-style-position: inside; }
.int-summary-count { display: inline-block; margin-left: 6px; padding: 1px 8px; border-radius: 999px; background: #e0e7ff; color: #4338ca; font-size: 11px; }
.int-section--other .category-block { margin-bottom: 24px; }
.category-title {
  font-size: 11px; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.7px; color: #94a3b8;
  margin: 0 0 12px; padding-bottom: 8px;
  border-bottom: 1px solid #f1f5f9;
}

/* ─ Grid ─────────────────────────────────────────────────────────────────── */
.cards-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}

/* ─ Card ─────────────────────────────────────────────────────────────────── */
.int-card {
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: box-shadow 0.15s, transform 0.12s;
}
.int-card:hover { box-shadow: 0 3px 12px rgba(0,0,0,0.07); transform: translateY(-1px); }
.int-card--available {
  border-color: #c7d2fe;
  background: linear-gradient(135deg, #fafbff 0%, #f0f4ff 100%);
}

.card-top { display: flex; align-items: center; justify-content: space-between; }

.int-icon {
  width: 40px; height: 40px; border-radius: 9px;
  border: 1px solid;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.int-logo-img { width: 24px; height: 24px; object-fit: contain; }
.int-logo-text { font-size: 11px; font-weight: 800; }

.badge-row { display: flex; gap: 5px; flex-wrap: wrap; justify-content: flex-end; }

.badge {
  font-size: 10px; font-weight: 700;
  padding: 2px 7px; border-radius: 8px;
}
.badge--info    { background: #f0f9ff; color: #0369a1; }
.badge--available { background: #dcfce7; color: #166534; }
.badge--soon    { background: #fef9c3; color: #92400e; }

.int-name { font-size: 14px; font-weight: 700; color: #1e293b; }
.int-desc { font-size: 12px; color: #64748b; line-height: 1.5; margin: 0; flex: 1; }

.int-benefit {
  font-size: 11px; font-weight: 600; color: #0369a1;
  background: #eff6ff;
  border-radius: 6px; padding: 5px 9px;
  display: flex; align-items: center; gap: 5px;
}

.int-connected-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.int-connected-badge {
  font-size: 11px; font-weight: 600; color: #166534;
  background: #dcfce7; border: 1px solid #bbf7d0;
  border-radius: 6px; padding: 5px 9px;
}
.int-reauth-btn {
  padding: 4px 10px;
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 11px; font-weight: 600;
  color: #475569;
  cursor: pointer;
  transition: all 0.15s;
}
.int-reauth-btn:hover { border-color: #6366f1; color: #6366f1; }
.int-reauth-btn--sync:hover { border-color: #0369a1; color: #0369a1; }

.int-btn {
  margin-top: 4px; padding: 7px 14px;
  border-radius: 7px; border: none;
  font-size: 12px; font-weight: 700;
  cursor: pointer; transition: all 0.15s;
  align-self: flex-start;
}
.int-btn--connect { background: #6366f1; color: white; }
.int-btn--connect:hover { background: #4f46e5; }
.int-btn--soon { background: #f1f5f9; color: #64748b; }
.int-btn--soon:hover { background: #e2e8f0; color: #1e293b; }

/* Modal */
.modal-overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.45);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000; padding: 20px;
}
.modal {
  background: white; border-radius: 14px;
  padding: 28px 28px 24px;
  max-width: 400px; width: 100%;
  text-align: center;
  display: flex; flex-direction: column; align-items: center; gap: 12px;
  box-shadow: 0 20px 60px rgba(0,0,0,0.2);
}
.modal-icon { font-size: 40px; }
.modal h3 { font-size: 17px; font-weight: 700; color: #0f172a; margin: 0; }
.modal p { font-size: 13px; color: #64748b; line-height: 1.6; margin: 0; }
.btn-primary {
  padding: 9px 22px; background: #6366f1; color: white;
  border: none; border-radius: 8px;
  font-size: 13px; font-weight: 700; cursor: pointer;
}
.btn-primary:hover { background: #4f46e5; }
.btn-secondary {
  padding: 9px 18px; background: white; color: #374151;
  border: 1px solid #d1d5db; border-radius: 8px;
  font-size: 13px; font-weight: 600; cursor: pointer;
}
.btn-secondary:hover { background: #f9fafb; }

.modal--wide { max-width: 520px; text-align: left; align-items: stretch; }
.modal-sub { font-size: 13px; color: #64748b; line-height: 1.6; margin: 0; }
.config-notice {
  background: #fffbeb; border: 1px solid #fde68a;
  border-radius: 8px; padding: 12px 14px;
  font-size: 12px; color: #92400e; line-height: 1.5;
}
.config-notice a { color: #0369a1; }
.field-hint { font-size: 11px; color: #64748b; margin: 3px 0 0; }
.field-hint code { background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 11px; }
.config-fields { display: flex; flex-direction: column; gap: 12px; width: 100%; }
.config-field { display: flex; flex-direction: column; gap: 5px; }
.config-field label { font-size: 12px; font-weight: 700; color: #374151; }
.config-input {
  padding: 9px 12px; border: 1px solid #d1d5db; border-radius: 8px;
  font-size: 13px; font-family: inherit; color: #1e293b; width: 100%; box-sizing: border-box;
}
.config-input:focus { outline: none; border-color: #6366f1; box-shadow: 0 0 0 3px rgba(99,102,241,.1); }
.config-status {
  font-size: 12px; font-weight: 600; color: #166534;
  background: #dcfce7; border-radius: 7px; padding: 8px 12px; width: 100%; box-sizing: border-box;
}
.config-status--warn { color: #92400e; background: #fffbeb; }
.modal-actions { display: flex; align-items: center; gap: 10px; justify-content: flex-end; width: 100%; }
.saved-badge { font-size: 13px; font-weight: 600; color: #16a34a; }
.int-btn--configured { background: #dcfce7; color: #166534; border: 1px solid #bbf7d0; }
.int-btn--configured:hover { background: #bbf7d0; }
.fade-enter-active, .fade-leave-active { transition: opacity 0.3s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }

@media (max-width: 768px) {
  .cards-grid { grid-template-columns: 1fr; }
}
</style>
