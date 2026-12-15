<script setup>
// The add/edit form for one clerk pay rule. The parent decides where it appears (under the row being
// edited, or below the list for a new rule) and owns saving.
defineProps({
  rule: { type: Object, required: true },
  people: { type: Array, default: () => [] },
  clients: { type: Array, default: () => [] },
  jobs: { type: Array, default: () => [] },
  roles: { type: Object, required: true },
  methods: { type: Object, required: true },
})
defineEmits(['save', 'cancel'])
</script>

<template>
  <div class="form" role="group" aria-label="Rule">
    <h3>{{ rule.id ? 'Edit rule' : 'New rule' }}</h3>
    <div class="grid">
      <label>Applies to
        <select v-model="rule.who">
          <option value="all">Everyone (blanket rule)</option>
          <option value="role">A role</option>
          <option value="person">One person</option>
        </select>
      </label>
      <label v-if="rule.who === 'role'">Role
        <select v-model="rule.role"><option :value="null" disabled>Choose…</option>
          <option v-for="(label, key) in roles" :key="key" :value="key">{{ label }}</option></select>
      </label>
      <label v-if="rule.who === 'person'">Person
        <select v-model="rule.user_id"><option :value="null" disabled>Choose…</option>
          <option v-for="p in people" :key="p.id" :value="p.id">{{ p.name }} ({{ p.role }})</option></select>
      </label>
      <label>Client
        <select v-model="rule.client_id"><option :value="null">Any client</option>
          <option v-for="c in clients" :key="c.id" :value="c.id">{{ c.company || c.name }}</option></select>
      </label>
      <label>Job type
        <select v-model="rule.job"><option value="">Any job</option>
          <option v-for="j in jobs" :key="j" :value="j">{{ j }}</option></select>
      </label>
      <label>Bedrooms from<input v-model.number="rule.min_beds" type="number" min="0" placeholder="any" /></label>
      <label>Bedrooms up to<input v-model.number="rule.max_beds" type="number" min="0" placeholder="any" /></label>
      <label>Pay by
        <select v-model="rule.method"><option v-for="(label, key) in methods" :key="key" :value="key">{{ label }}</option></select>
      </label>
      <label>{{ rule.method === 'percent' ? 'Percentage' : 'Amount (£)' }}
        <input v-model.number="rule.amount" type="number" min="0" step="0.01" />
      </label>
      <label class="wide">Note (optional)<input v-model="rule.note" /></label>
    </div>
    <button class="btn" @click="$emit('save')">Save rule</button>
    <button class="btn ghost" @click="$emit('cancel')">Cancel</button>
  </div>
</template>

<style scoped>
h3 { font-size: var(--text-base); font-weight: 600; margin: 0 0 var(--space-3); }
.form { padding: var(--space-4); border: 1px solid var(--border); border-radius: var(--radius); background: var(--bg-subtle); text-align: left; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: var(--space-3); margin-bottom: var(--space-3); }
.grid .wide { grid-column: 1 / -1; }
label { display: flex; flex-direction: column; gap: 3px; font-size: var(--text-xs); font-weight: 600; color: var(--text-label); text-transform: none; letter-spacing: 0; }
input, select { padding: 7px 9px; border: 1px solid var(--border-input); border-radius: var(--radius-sm); font: inherit; font-size: var(--text-sm); background: #fff; }
.btn { padding: 8px 16px; border: none; border-radius: var(--radius-sm); background: var(--primary); color: #fff; font: inherit; font-size: var(--text-sm); font-weight: 600; cursor: pointer; margin-right: 8px; }
.btn:hover { background: var(--primary-hover); }
.btn.ghost { background: #fff; color: var(--text-label); border: 1px solid var(--border-input); }
</style>
