<script setup lang="ts">
import { stageStatusLabels } from '../workflow'
import LoadingSpinner from './LoadingSpinner.vue'
import type { StageStatus } from '../workflow'
import type { StudioColumnId } from '../studio'

defineProps<{ id: StudioColumnId; title: string; description: string; status: StageStatus }>()

const statusIcons: Record<StageStatus, string> = {
  pending: '○', running: '↻', ready: '✓', stale: '↻', failed: '!', paused: 'Ⅱ',
}
</script>

<template>
  <article :id="'column-' + id" class="workflow-column" :data-column="id" :aria-labelledby="'column-' + id + '-heading'">
    <header class="column-heading">
      <div>
        <h2 :id="'column-' + id + '-heading'">{{ title }}</h2>
        <p class="column-description">{{ description }}</p>
      </div>
      <div class="column-heading-meta">
        <slot name="summary" />
        <span class="column-status" :class="status" :aria-busy="status === 'running'"><LoadingSpinner v-if="status === 'running'" :size="14" /><span v-else aria-hidden="true">{{ statusIcons[status] }}</span>{{ stageStatusLabels[status] }}</span>
      </div>
    </header>
    <div class="column-body"><slot /></div>
    <footer v-if="$slots.actions" class="column-actions"><slot name="actions" /></footer>
  </article>
</template>

<style scoped>
.workflow-column { display: flex; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; color: var(--text); background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
.column-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex: none; padding: 12px 18px; border-bottom: 1px solid var(--line); }
.column-heading h2 { margin: 0; font-size: 17px; font-weight: 650; }
.column-heading-meta { display: flex; align-items: center; justify-content: flex-end; gap: 8px 18px; flex-wrap: wrap; }
.column-description { margin-top: 3px; color: var(--muted); font-size: 12px; line-height: 1.5; }
.column-status { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: 12px; font-weight: 600; }
.column-status > span { display: inline-grid; width: 15px; place-items: center; font-size: 15px; }
.column-status.running { color: var(--accent); }
.column-status.ready { color: var(--mint); }
.column-status.stale, .column-status.paused { color: var(--amber); }
.column-status.failed { color: var(--error); }
.column-body { flex: 1; min-height: 0; padding: 14px; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; container-type: size; }
.column-split .column-body { overflow: hidden; }
.column-actions { flex: none; padding: 12px 14px; border-top: 1px solid var(--line); }
@media (max-height: 650px) {
  .column-description { display: none; }
  .column-actions { padding-block: 8px; }
}
</style>
