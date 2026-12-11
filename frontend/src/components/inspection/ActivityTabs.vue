<script setup>
// Bottom of the page: internal notes, plus (admins) the activity timeline and
// the transcription log export, as tabs so they don't each need a card.
import { ref, computed } from 'vue'
import { BaseCard, BaseButton, InlineField } from '../ui'

const props = defineProps({
  inspection:      { type: Object, required: true },
  canEdit:         { type: Boolean, default: false },
  isAdmin:         { type: Boolean, default: false },
  activityLog:     { type: Array, default: () => [] },
  activityLoading: { type: Boolean, default: false },
  transcriptCount: { type: Number, default: 0 },
  saveField:       { type: Function, required: true },
})
defineEmits(['export-transcription'])

const tabs = computed(() => [
  { key: 'notes', label: 'Internal notes' },
  ...(props.isAdmin ? [
    { key: 'activity', label: 'Activity', count: props.activityLog.length || null },
    { key: 'transcription', label: 'Transcription', count: props.transcriptCount || null },
  ] : []),
])
const active = ref('notes')

const META = {
  created:       { label: 'Created',             icon: '✦' },
  details_added: { label: 'Details added',       icon: '✎' },
  fetched:       { label: 'Fetched to app',      icon: '↓' },
  started:       { label: 'Started',             icon: '▶' },
  synced:        { label: 'Synced',              icon: '↻' },
  completed:     { label: 'Completed',           icon: '✓' },
  email_sent:    { label: 'Report emailed',      icon: '✉' },
  email_failed:  { label: 'Report email failed', icon: '⚠' },
}
const meta = t => META[t] || { label: t, icon: '•' }

function when(dateString) {
  if (!dateString) return ''
  // Stored as UTC but serialised without a zone suffix — add 'Z' so the
  // London conversion is right.
  const utc = /(Z|[+-]\d{2}:?\d{2})$/.test(dateString) ? dateString : `${dateString}Z`
  return new Date(utc).toLocaleString('en-GB', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/London',
  })
}
</script>

<template>
  <BaseCard>
    <template #header>
      <div class="at-tabs" role="tablist">
        <button
          v-for="t in tabs"
          :key="t.key"
          type="button"
          role="tab"
          :aria-selected="active === t.key"
          :class="['at-tab', { 'is-active': active === t.key }]"
          @click="active = t.key"
        >
          {{ t.label }}<span v-if="t.count" class="at-count">{{ t.count }}</span>
        </button>
      </div>
    </template>

    <div v-if="active === 'notes'" role="tabpanel">
      <InlineField
        type="textarea"
        :model-value="inspection.internal_notes"
        :readonly="!canEdit"
        :placeholder="canEdit ? 'No notes yet — click to add' : 'No notes'"
        :save="v => saveField('internal_notes', v)"
      />
    </div>

    <div v-else-if="active === 'activity'" role="tabpanel">
      <p v-if="activityLoading" class="at-muted">Loading…</p>
      <p v-else-if="!activityLog.length" class="at-muted">No activity recorded yet.</p>
      <ol v-else class="at-log">
        <li v-for="e in activityLog" :key="e.id" class="at-event">
          <span :class="['at-icon', `at-icon--${e.event_type}`]" aria-hidden="true">{{ meta(e.event_type).icon }}</span>
          <div class="at-event__body">
            <div class="at-event__line">
              <strong>{{ meta(e.event_type).label }}</strong>
              <span v-if="e.user_name" class="at-muted"> — {{ e.user_name }}</span>
              <time class="at-time">{{ when(e.created_at) }}</time>
            </div>
            <div v-if="e.detail" :class="['at-detail', { 'is-failed': e.event_type === 'email_failed' }]">{{ e.detail }}</div>
          </div>
        </li>
      </ol>
    </div>

    <div v-else-if="active === 'transcription'" role="tabpanel" class="at-trans">
      <p class="at-muted">
        {{ transcriptCount ? `${transcriptCount} transcript${transcriptCount !== 1 ? 's' : ''} stored for this inspection.` : 'No transcripts stored for this inspection.' }}
      </p>
      <BaseButton size="sm" :disabled="!transcriptCount" @click="$emit('export-transcription')">Export transcription</BaseButton>
    </div>
  </BaseCard>
</template>

<style scoped>
.at-tabs { display: flex; gap: var(--space-1); margin: -12px 0 -13px; overflow-x: auto; }
.at-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 14px 10px 12px;
  border: none;
  border-bottom: 2px solid transparent;
  background: none;
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-sm);
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}
.at-tab:hover { color: var(--text); }
.at-tab.is-active { color: var(--primary); border-bottom-color: var(--primary); }
.at-tab:focus-visible { outline: none; box-shadow: inset 0 0 0 2px var(--primary-ring); border-radius: 4px; }
.at-count { padding: 0 6px; border-radius: 999px; background: var(--border-light); color: var(--text-muted); font-size: var(--text-xs); }

.at-muted { margin: 0; font-size: var(--text-sm); color: var(--text-muted); }
.at-trans { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); flex-wrap: wrap; }

.at-log { list-style: none; margin: 0; padding: 0; max-height: 360px; overflow-y: auto; }
.at-event { display: flex; gap: var(--space-3); padding: 8px 0; }
.at-event + .at-event { border-top: 1px solid var(--border-light); }
.at-icon { display: grid; place-items: center; width: 24px; height: 24px; flex-shrink: 0; border-radius: 50%; background: var(--border-light); color: var(--text-muted); font-size: 12px; }
.at-icon--completed, .at-icon--email_sent { background: var(--success-soft); color: var(--success); }
.at-icon--email_failed { background: var(--danger-soft); color: var(--danger); }
.at-icon--synced, .at-icon--fetched, .at-icon--started { background: var(--primary-soft); color: var(--primary); }
.at-event__body { flex: 1; min-width: 0; }
.at-event__line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px; font-size: var(--text-base); }
.at-time { margin-left: auto; font-size: 12px; color: var(--text-faint); white-space: nowrap; }
.at-detail { margin-top: 2px; font-size: var(--text-sm); color: var(--text-muted); overflow-wrap: anywhere; }
.at-detail.is-failed { color: var(--danger); }
</style>
