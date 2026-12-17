import axios from 'axios'

// ── BASE URL RESOLUTION ───────────────────────────────────────────────────────
// Set VITE_API_URL in Railway frontend service env vars to point at the backend.
// e.g. VITE_API_URL=https://inspectpro-backend.up.railway.app
const BACKEND_LAN_IP = '192.168.50.2'

function getBaseURL() {
  if (import.meta.env.VITE_API_URL) return import.meta.env.VITE_API_URL
  try {
    if (window.Capacitor?.isNativePlatform?.()) return `http://${BACKEND_LAN_IP}:5000`
  } catch (_) {}
  return ''
}

// ── AXIOS INSTANCE ────────────────────────────────────────────────────────────
const http = axios.create({
  baseURL: getBaseURL(),
  timeout: 30000,
})

// ── TOKEN REFRESH STATE ───────────────────────────────────────────────────────
// Ensures that when multiple requests fail with 401 simultaneously, only one
// refresh call is made — the rest queue up and replay with the new token.
let _isRefreshing = false
let _failedQueue = []

function _processQueue(error, token = null) {
  _failedQueue.forEach(({ resolve, reject }) => error ? reject(error) : resolve(token))
  _failedQueue = []
}

function _clearSession() {
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  if (window.location.pathname !== '/login') window.location.href = '/login'
}

http.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) config.headers.Authorization = `Bearer ${token}`
    return config
  },
  (error) => Promise.reject(error)
)

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const originalRequest = error.config

    // InspectPro has switched this company's access off: sign out and say why (shown on the login page)
    if (status === 403 && error.response?.data?.code === 'account_suspended') {
      if (window.location.pathname !== '/login') sessionStorage.setItem('suspended_msg', error.response.data.error || '')
      _clearSession()
      return Promise.reject(error)
    }

    if (status === 401) {
      // Never retry the refresh endpoint itself — that would loop infinitely.
      if (originalRequest.url?.includes('/api/auth/refresh')) {
        _processQueue(error, null)
        _clearSession()
        return Promise.reject(error)
      }

      // If a refresh is already in flight, queue this request and replay later.
      if (_isRefreshing) {
        return new Promise((resolve, reject) => {
          _failedQueue.push({ resolve, reject })
        }).then((token) => {
          originalRequest.headers.Authorization = `Bearer ${token}`
          return http(originalRequest)
        }).catch((err) => Promise.reject(err))
      }

      _isRefreshing = true

      return new Promise((resolve, reject) => {
        const currentToken = localStorage.getItem('token')
        http.post('/api/auth/refresh', {}, {
          headers: { Authorization: `Bearer ${currentToken}` },
        })
          .then(({ data }) => {
            const newToken = data.token
            localStorage.setItem('token', newToken)
            http.defaults.headers.common.Authorization = `Bearer ${newToken}`
            originalRequest.headers.Authorization = `Bearer ${newToken}`
            _processQueue(null, newToken)
            resolve(http(originalRequest))
          })
          .catch((refreshError) => {
            _processQueue(refreshError, null)
            _clearSession()
            reject(refreshError)
          })
          .finally(() => {
            _isRefreshing = false
          })
      })
    } else if (!error.response) {
      // Network error or timeout — no HTTP response received at all
      error._friendlyMessage = 'Network error — check your connection or try again.'
    } else if (status === 502 || status === 503) {
      // Gateway / service unavailable — most likely a deploy in progress.
      // Retry once after a short delay before surfacing the error.
      const retryCount = originalRequest._retryCount || 0
      if (retryCount < 2 && !originalRequest._noRetry) {
        originalRequest._retryCount = retryCount + 1
        return new Promise((resolve) => setTimeout(resolve, 800 * (retryCount + 1)))
          .then(() => http(originalRequest))
      }
      error._friendlyMessage = 'Server temporarily unavailable — please try again in a moment.'
    } else if (status >= 500) {
      // Server-side error — log detail if the backend sent one
      const detail = error.response?.data?.detail || error.response?.data?.error || ''
      console.error(`Server error ${status}${detail ? ': ' + detail : ''}`, error)
      error._friendlyMessage = `Server error (${status}) — please try again.`
    } else if (status === 403) {
      error._friendlyMessage = 'You do not have permission to do that.'
    }

    return Promise.reject(error)
  }
)

// ── API ───────────────────────────────────────────────────────────────────────
const api = {
  // Expose the raw axios instance for one-off calls (e.g. Google OAuth status/disconnect)
  http,

  // Plain verbs for one-off calls written as api.post('/api/...'): password reset, forgot password,
  // signing links, the Transcription save and sending a report to review all call these.
  get(url, config)         { return http.get(url, config) },
  post(url, data, config)  { return http.post(url, data, config) },
  put(url, data, config)   { return http.put(url, data, config) },
  delete(url, config)      { return http.delete(url, config) },

  // Token management
  getToken()    { return localStorage.getItem('token') },
  setToken(t)   { localStorage.setItem('token', t) },
  removeToken() { localStorage.removeItem('token'); localStorage.removeItem('user') },

  // ── Auth ──────────────────────────────────────────────────────────────────
  login(data)          { return http.post('/api/auth/login', data) },
  register(data)       { return http.post('/api/auth/register', data) },
  getCurrentUser()     { return http.get('/api/auth/me') },
  changePassword(data) { return http.post('/api/users/me/change-password', data) },

  // ── Dashboard ─────────────────────────────────────────────────────────────
  getReportTypes()          { return http.get('/api/report-types') },
  createReportType(d)       { return http.post('/api/report-types', d) },
  updateReportType(id, d)   { return http.put(`/api/report-types/${id}`, d) },
  deleteReportType(id)      { return http.delete(`/api/report-types/${id}`) },
  getSetupStatus()     { return http.get('/api/setup/status').then(r => r.data) },
  getPlatformStatus() { return http.get('/api/platform/status') },
  getDashboardStats() { return http.get('/api/dashboard/stats') },

  // ── Users ─────────────────────────────────────────────────────────────────
  getUsers()            { return http.get('/api/users') },
  getUser(id)           { return http.get(`/api/users/${id}`) },
  createUser(data)      { return http.post('/api/users', data) },
  updateUser(id, data)  { return http.put(`/api/users/${id}`, data) },
  deleteUser(id)        { return http.delete(`/api/users/${id}`) },

  // ── Clients ───────────────────────────────────────────────────────────────
  getClients(params)            { return http.get('/api/clients', { params }) },
  getClient(id)                 { return http.get(`/api/clients/${id}`) },
  createClient(data)            { return http.post('/api/clients', data) },
  updateClient(id, data)        { return http.put(`/api/clients/${id}`, data) },
  deleteClient(id)              { return http.delete(`/api/clients/${id}`) },
  pushClientCredentials(id)     { return http.post(`/api/clients/${id}/push-credentials`) },

  // ── Properties ────────────────────────────────────────────────────────────
  getProperties(params)          { return http.get('/api/properties', { params }) },
  getProperty(id)                { return http.get(`/api/properties/${id}`) },
  createProperty(data)           { return http.post('/api/properties', data) },
  updateProperty(id, data)       { return http.put(`/api/properties/${id}`, data) },
  deleteProperty(id)             { return http.delete(`/api/properties/${id}`) },
  uploadPropertyPhoto(id, photo) { return http.post(`/api/properties/${id}/photo`, { photo }) },

  // ── Address Lookup ────────────────────────────────────────────────────────
  addressFindByPostcode(postcode) { return http.get(`/api/address/find/${encodeURIComponent(postcode)}`) },
  addressAutocomplete(q)          { return http.get('/api/address/autocomplete', { params: { q } }) },
  addressGet(url)                 { return http.get('/api/address/get', { params: { url } }) },

  // ── Inspections ───────────────────────────────────────────────────────────
  getInspections(params)             { return http.get('/api/inspections', { params }) },
  getInspection(id)                  { return http.get(`/api/inspections/${id}`) },
  createInspection(data)             { return http.post('/api/inspections', data) },
  updateInspection(id, data, config) { return http.put(`/api/inspections/${id}`, data, config) },
  deleteInspection(id)               { return http.delete(`/api/inspections/${id}`) },
  updateInspectionStatus(id, status) { return http.patch(`/api/inspections/${id}/status`, { status }) },
  getInspectionReport(id)            { return http.get(`/api/inspections/${id}/report`) },
  saveInspectionReport(id, data)     { return http.put(`/api/inspections/${id}/report`, data) },
  getLinkedCheckIn(id)               { return http.get(`/api/inspections/${id}/linked-checkin`) },
  getPropertyHistory(propertyId)     { return http.get(`/api/inspections/property/${propertyId}/history`) },
  applySourceInspection(id, sourceId) { return http.post(`/api/inspections/${id}/apply-source/${sourceId}`) },
  applyPdfImport(id, data, cfg = {}) { return http.post(`/api/inspections/${id}/apply-pdf-import`, data, cfg) },
  applyPdfImportStatus(id, jobId)   { return http.get(`/api/inspections/${id}/apply-pdf-import-status/${jobId}`) },
  sharePdf(id, emails, notes = '')   { return http.post(`/api/inspections/${id}/share-pdf`, { emails, notes }) },
  saveAsTemplate(id, data)           { return http.post(`/api/inspections/${id}/save_as_template`, data) },
  getInspectionActivity(id)          { return http.get(`/api/inspections/${id}/activity`) },

  // ── Templates ─────────────────────────────────────────────────────────────
  getTemplates()            { return http.get('/api/templates') },
  getTemplate(id)           { return http.get(`/api/templates/${id}`) },
  createTemplate(data)      { return http.post('/api/templates', data) },
  copyTemplate(id)          { return http.post(`/api/templates/${id}/copy`) },
  updateTemplate(id, data)  { return http.put(`/api/templates/${id}`, data) },
  deleteTemplate(id)        { return http.delete(`/api/templates/${id}`) },
  reorderSection(id, dir)   { return http.post(`/api/templates/sections/${id}/reorder`, { direction: dir }) },
  reorderItem(id, dir)      { return http.post(`/api/templates/items/${id}/reorder`, { direction: dir }) },
  addSection(templateId, data)   { return http.post(`/api/templates/${templateId}/sections`, data) },
  duplicateSection(sectionId)    { return http.post(`/api/templates/sections/${sectionId}/duplicate`) },
  updateSection(sectionId, data) { return http.put(`/api/templates/sections/${sectionId}`, data) },
  deleteSection(sectionId)       { return http.delete(`/api/templates/sections/${sectionId}`) },
  addItem(sectionId, data)       { return http.post(`/api/templates/sections/${sectionId}/items`, data) },
  updateItem(itemId, data)       { return http.put(`/api/templates/items/${itemId}`, data) },
  duplicateItem(itemId)          { return http.post(`/api/templates/items/${itemId}/duplicate`) },
  deleteItem(itemId)             { return http.delete(`/api/templates/items/${itemId}`) },

  // ── Section Library (presets) ─────────────────────────────────────────────
  getSectionPresets()                    { return http.get('/api/section-presets') },
  createSectionPreset(data)              { return http.post('/api/section-presets', data) },
  saveSectionAsPreset(sectionId, data)   { return http.post(`/api/section-presets/from-section/${sectionId}`, data) },
  addPresetToTemplate(presetId, templateId, data = {}) {
    return http.post(`/api/section-presets/${presetId}/add-to-template/${templateId}`, data)
  },
  updateSectionPreset(presetId, data)    { return http.put(`/api/section-presets/${presetId}`, data) },
  deleteSectionPreset(presetId)          { return http.delete(`/api/section-presets/${presetId}`) },

  // ── Transcription ─────────────────────────────────────────────────────────
  getTranscribeStatus()           { return http.get('/api/transcribe/status') },
  getTranscribeUsage(period = 30) { return http.get(`/api/transcribe/usage?period=${period}`) },
  transcribeItem(data)            { return http.post('/api/transcribe/item', data) },
  transcribeFull(data)            { return http.post('/api/transcribe/full', data) },

  // ── Actions ───────────────────────────────────────────────────────────────
  getActions()       { return http.get('/api/actions') },
  saveActions(data)  { return http.put('/api/actions', data) },

  // ── System settings ───────────────────────────────────────────────────────
  getSystemSettings()        { return http.get('/api/system-settings') },
  updateSystemSettings(data) { return http.put('/api/system-settings', data) },

  // ── Fixed sections ────────────────────────────────────────────────────────
  getFixedSections()           { return http.get('/api/fixed-sections') },
  updateFixedSections(data)    { return http.put('/api/fixed-sections', data) },

  // ── Midterm sections ──────────────────────────────────────────────────────
  getMidtermSections()         { return http.get('/api/midterm-sections') },
  updateMidtermSections(data)  { return http.put('/api/midterm-sections', data) },

  // ── Heads-Up Report sections ──────────────────────────────────────────────
  getHeadsUpSections()         { return http.get('/api/heads-up-sections') },
  updateHeadsUpSections(data)  { return http.put('/api/heads-up-sections', data) },

  // ── AI proxy ──────────────────────────────────────────────────────────────
  claudeProxy(payload) {
    return http.post('/api/ai/claude', payload, { timeout: 120000 })
  },
  transcribeAudio(audioBlob, prompt = '') {
    const form = new FormData()
    form.append('file', audioBlob, audioBlob.name || 'audio.webm')
    if (prompt) form.append('prompt', prompt)
    return http.post('/api/ai/transcribe', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 90000,
    })
  },
  checkAiStatus() { return http.get('/api/ai/status') },
  // POST: upload PDF, returns {job_id} immediately (background thread does the work)
  pdfImport(file, templateStructure, inspectionId) {
    const form = new FormData()
    form.append('file', file, file.name || 'report.pdf')
    if (templateStructure) form.append('templateStructure', templateStructure)
    if (inspectionId)      form.append('inspectionId', String(inspectionId))
    return http.post('/api/ai/pdf-import', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 30000,
    })
  },
  // GET: poll for job result — returns {status: processing|done|error, result?, error?}
  pdfImportStatus(jobId) {
    return http.get('/api/ai/pdf-import-status/' + jobId, { timeout: 10000 })
  },

  // ── Email notifications ───────────────────────────────────────────────────
  getEmailGlobalSettings()             { return http.get('/api/email/settings') },
  saveEmailGlobalSettings(data)        { return http.put('/api/email/settings', data) },
  getClientEmailSettings(clientId)     { return http.get(`/api/email/client/${clientId}/settings`) },

  // Billing / Finance (admin + manager)
  getBillingSettings()                 { return http.get('/api/billing/settings') },
  saveBillingSettings(data)            { return http.put('/api/billing/settings', data) },
  getBillingProfiles()                 { return http.get('/api/billing/profiles') },
  saveBillingProfile(clientId, data)   { return http.put(`/api/billing/profiles/${clientId}`, data) },
  sendTestEmail(clientId, body)        { return http.post(`/api/billing/profiles/${clientId}/test-email`, body) },
  getEmailDefaults()                   { return http.get('/api/billing/email-defaults') },
  getRateCard()                        { return http.get('/api/billing/rate-card') },
  saveRateCard(lines)                  { return http.put('/api/billing/rate-card', { lines }) },
  getClientRates(clientId)             { return http.get(`/api/billing/rate-card/client/${clientId}`) },
  saveClientRates(clientId, data)      { return http.put(`/api/billing/rate-card/client/${clientId}`, data) },
  getFinanceLedger(params)             { return http.get('/api/billing/ledger', { params }) },
  getFinanceSummary()                  { return http.get('/api/billing/summary') },
  updateFinanceRow(id, data)           { return http.put(`/api/billing/ledger/${id}`, data) },
  updateHistoryRow(id, data)           { return http.put(`/api/billing/history/${id}`, data) },
  getClerkTariff()                     { return http.get('/api/billing/tariff') },
  addTariffRule(data)                  { return http.post('/api/billing/tariff', data) },
  updateTariffRule(id, data)           { return http.put(`/api/billing/tariff/${id}`, data) },
  deleteTariffRule(id)                 { return http.delete(`/api/billing/tariff/${id}`) },
  generateInvoice(inspectionId)        { return http.post(`/api/billing/invoices/${inspectionId}/generate`) },
  sendInvoice(inspectionId)            { return http.post(`/api/billing/invoices/${inspectionId}/send`) },
  markInvoice(inspectionId, status)    { return http.post(`/api/billing/invoices/${inspectionId}/mark`, { status }) },
  downloadInvoice(inspectionId, kind = 'pdf') {
    return http.get(`/api/billing/invoices/${inspectionId}/file`, { params: { kind }, responseType: 'blob' })
  },
  runPreInspection(dry = true)         { return http.post('/api/billing/pre-inspection/run', null, { params: dry ? { dry: 1 } : {} }) },
  runInvoices(dry = true)              { return http.post('/api/billing/invoices/run', null, { params: dry ? { dry: 1 } : {} }) },
  saveClientEmailSettings(clientId, prefs) { return http.put(`/api/email/client/${clientId}/settings`, prefs) },
  sendTestEmail(to)                    { return http.post('/api/email/test', { to }) },
  triggerClerkSummaries()              { return http.post('/api/email/clerk-summary/run') },
  triggerConfirmationEmails()          { return http.post('/api/email/confirmation/run') },

  // ── PDF ───────────────────────────────────────────────────────────────────
  previewPdf(inspectionId)             { return http.get(`/api/inspections/${inspectionId}/preview-pdf`, { responseType: 'blob', timeout: 120_000 }) },

  // ── Photo recovery ───────────────────────────────────────────────────────
  // Lists S3 photos still in storage but no longer referenced by report_data —
  // e.g. a stale mobile sync overwrote the pointer. Admin/manager only.
  getOrphanedPhotos(inspectionId)      { return http.get(`/api/photos/orphaned/${inspectionId}`) },
  // Attaches one or more orphaned photos directly onto a room item's _photos —
  // no download/re-upload needed, the file is already hosted and valid.
  reassignOrphanedPhotos(inspectionId, keys, sectionKey, itemId) {
    return http.post(`/api/photos/orphaned/${inspectionId}/reassign`, { keys, section_key: sectionKey, item_id: itemId })
  },
}

export default api
