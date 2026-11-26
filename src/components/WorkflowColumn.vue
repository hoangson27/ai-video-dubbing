<script setup lang="ts">
import { stageStatusLabels } from '../workflow'
import LoadingSpinner from './LoadingSpinner.vue'
import type { StageStatus } from '../workflow'
import type { StudioColumnId } from '../studio'

defineProps<{ id: StudioColumnId; title: string; description: string; index: number; status: StageStatus }>()

const statusIcons: Record<StageStatus, string> = {
  pending: '○', running: '↻', ready: '✓', stale: '↻', failed: '!', paused: 'Ⅱ',
}
</script>

<template>
  <article :id="'column-' + id" class="workflow-column" :data-column="id" :aria-labelledby="'column-' + id + '-heading'">
    <header class="column-heading">
      <div class="column-title"><span class="column-number" aria-hidden="true">{{ index + 1 }}</span><h2 :id="'column-' + id + '-heading'">{{ title }}</h2></div>
      <p class="column-description">{{ description }}</p>
      <span class="column-status" :class="status" :aria-busy="status === 'running'"><LoadingSpinner v-if="status === 'running'" :size="14" /><span v-else aria-hidden="true">{{ statusIcons[status] }}</span>{{ stageStatusLabels[status] }}</span>
    </header>
    <div class="column-body"><slot /></div>
    <footer v-if="$slots.actions" class="column-actions"><slot name="actions" /></footer>
  </article>
</template>

<style scoped>
.workflow-column { display: flex; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; color: var(--text); background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
.column-heading { flex: none; padding: 16px; border-bottom: 1px solid var(--line); }
.column-title { display: flex; align-items: center; gap: 9px; }
.column-number { display: grid; place-items: center; width: 24px; height: 24px; flex: none; border-radius: 6px; background: var(--field); color: var(--muted); font-size: 12px; font-weight: 700; }
.column-title h2 { margin: 0; font-size: 16px; font-weight: 650; }
.column-description { margin: 6px 0 10px; color: var(--muted); font-size: 12px; line-height: 1.5; }
.column-status { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: 12px; font-weight: 600; }
.column-status > span { display: inline-grid; width: 15px; place-items: center; font-size: 15px; }
.column-status.running { color: var(--accent); }
.column-status.ready { color: var(--mint); }
.column-status.stale, .column-status.paused { color: var(--amber); }
.column-status.failed { color: var(--error); }
.column-body { flex: 1; min-height: 0; padding: 14px; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; }
.column-actions { flex: none; padding: 12px 14px; border-top: 1px solid var(--line); }
</style>
