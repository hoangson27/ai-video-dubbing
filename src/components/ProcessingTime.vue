<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { formatProcessingDuration, processingTime } from '../timing'
import type { ProcessingTiming } from '../workflow'
const props = defineProps<{ timing?: ProcessingTiming; active: boolean; compact?: boolean }>()
const now = ref(Date.now())
const value = computed(() => processingTime(props.timing, props.active, now.value))
let interval: number | undefined
onMounted(() => { interval = window.setInterval(() => { now.value = Date.now() }, 1000) })
onBeforeUnmount(() => { if (interval !== undefined) window.clearInterval(interval) })
const statuses: Record<ProcessingTiming['status'], string> = {
  running: 'Đang xử lý', ready: 'Đã dừng sau bước', paused: 'Tạm dừng', completed: 'Đã hoàn tất',
  cancelled: 'Đã hủy', failed: 'Gặp lỗi', interrupted: 'Gián đoạn',
}
const status = computed(() => value.value.interrupted && !value.value.running ? 'Có lượt bị gián đoạn' : props.timing ? statuses[props.timing.status] : '')
function moment(seconds: number | null) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) return '—'
  const date = new Date(seconds * 1000)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('vi-VN')
}
</script>

<template>
  <section class="processing-time" :class="{ compact }" aria-label="Thời gian xử lý video">
    <p v-if="compact" class="timing-compact" :title="timing ? status + ' · Bắt đầu: ' + moment(timing.started_at) + ' · Kết thúc lượt: ' + (value.running ? 'Đang chạy' : moment(timing.finished_at)) + '. Không tính thời gian tạm dừng và chỉnh sửa.' : undefined">
      <template v-if="timing">
        <span>Tổng <strong role="timer">{{ formatProcessingDuration(value.totalMs) }}</strong></span>
        <span>{{ value.running ? 'Lượt đang chạy' : 'Lượt gần nhất' }} <strong>{{ formatProcessingDuration(value.runMs) }}</strong></span>
      </template>
      <span v-else>Chưa có dữ liệu thời gian.</span>
    </p>
    <template v-else>
    <div class="timing-heading"><strong>Thời gian xử lý video</strong><span v-if="timing" class="micro">{{ status }}</span></div>
    <template v-if="timing">
      <dl class="timing-grid">
        <div><dt>{{ value.interrupted ? 'Tổng thời gian đã ghi nhận' : 'Tổng thời gian xử lý' }}</dt><dd class="timing-clock" role="timer" :title="(value.totalMs / 1000).toFixed(2) + ' giây'">{{ formatProcessingDuration(value.totalMs) }}</dd></div>
        <div><dt>{{ value.running ? 'Lượt đang chạy' : 'Lượt gần nhất' }} · {{ timing.run_count }}</dt><dd class="timing-clock" :title="(value.runMs / 1000).toFixed(2) + ' giây'">{{ formatProcessingDuration(value.runMs) }}</dd></div>
        <div><dt>Bắt đầu xử lý</dt><dd>{{ moment(timing.started_at) }}</dd></div>
        <div><dt>Kết thúc lượt</dt><dd>{{ value.running ? 'Đang chạy' : moment(timing.finished_at) }}</dd></div>
      </dl>
      <p class="micro timing-note">Không tính thời gian tạm dừng và chỉnh sửa. Mỗi lượt tự động tính từ lúc xử lý đến khi dừng hoặc xuất xong video.</p>
      <p v-if="value.interrupted" class="micro warn-text">Có lượt bị gián đoạn; tổng chỉ gồm thời gian đã kịp lưu.</p>
    </template>
    <p v-else class="micro timing-note">Chưa có dữ liệu thời gian. Đồng hồ được lưu từ lượt xử lý tiếp theo.</p>
    </template>
  </section>
</template>

<style scoped>
.processing-time { margin: 14px 0; padding: 14px; border: 1px solid var(--line); border-radius: 8px; background: var(--field); }
.timing-heading { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
.timing-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 12px 0 0; }
.timing-grid dt { color: var(--muted); font-size: 12px; }
.timing-grid dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.timing-grid .timing-clock { font-size: clamp(20px, 3vw, 26px); line-height: 1.4; font-weight: 650; color: var(--accent); }
.timing-note { margin: 10px 0 0; }
.processing-time.compact { margin: 0; padding: 0; border: 0; background: transparent; }
.timing-compact { display: flex; align-items: baseline; gap: 14px; margin: 0; white-space: nowrap; color: var(--muted); font-size: 12px; }
.timing-compact strong { color: var(--text); font-weight: 650; font-variant-numeric: tabular-nums; }
</style>
