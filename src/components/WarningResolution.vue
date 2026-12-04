<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Job } from '../workflow'

const props = defineProps<{ job: Job; busy: boolean; restoreBlock?: string; restoring?: boolean }>()
const emit = defineEmits<{ restore: [id: string] }>()
const page = ref(1)
const filter = ref('remaining')
const selected = ref('')
const history = computed(() => (props.job.warning_resolution_history ?? []).filter((entry) => entry.id && !entry.restored && entry.state !== 'restored').slice().reverse())
const report = computed(() => props.job.warning_resolution)
const items = computed(() => (report.value?.items ?? []).filter((item) => filter.value === 'all' || (filter.value === 'fixed' ? item.status === 'fixed' : item.status !== 'fixed')))
const pages = computed(() => Math.max(1, Math.ceil(items.value.length / 50)))
const visible = computed(() => items.value.slice((page.value - 1) * 50, page.value * 50))
const numbers = computed(() => new Map(props.job.segments.map((segment, index) => [segment.id, index + 1])))
const state = computed(() => ({ running: 'Đang xử lý', paused: 'Đã lưu và tạm dừng', completed: 'Đã kiểm tra xong', needs_review: 'Còn mục cần xử lý', failed: 'Lượt xử lý chưa hoàn tất', restored: 'Đã hoàn tác' }[report.value?.state ?? 'completed']))
watch([() => props.job.id, () => report.value?.id, filter], () => { page.value = 1 })
watch(pages, (value) => { page.value = Math.min(page.value, value) })
watch(history, (entries) => { if (!entries.some((entry) => entry.id === selected.value)) selected.value = entries[0]?.id ?? '' }, { immediate: true })
function restore() { if (!props.busy && !props.restoreBlock && history.value.some((entry) => entry.id === selected.value)) emit('restore', selected.value) }
const time = (created: number) => new Date(created * 1000).toLocaleString('vi-VN')
</script>

<template>
  <section class="warning-resolution" aria-label="Kết quả xử lý cảnh báo">
    <template v-if="report">
      <div class="warning-resolution-heading"><h3>Kết quả xử lý cảnh báo</h3><span>{{ state }}</span></div>
      <p>Đã sửa: {{ report.summary.fixed }} · Còn lại: {{ report.summary.remaining }} · Chặn tiếp tục: {{ report.summary.blocked }}</p>
      <p class="micro">Đếm từng mục cảnh báo; một đoạn có thể có nhiều mục. Các mục chưa xác minh được vẫn được giữ.</p>
      <details v-if="report.items.length" class="warning-resolution-details">
        <summary>Chi tiết {{ report.items.length }} mục</summary>
        <div class="warning-resolution-tools"><label>Lọc kết quả <select v-model="filter" aria-label="Lọc kết quả xử lý cảnh báo"><option value="remaining">Còn lại</option><option value="fixed">Đã sửa</option><option value="all">Tất cả</option></select></label><span>{{ items.length }} mục · Trang {{ page }} / {{ pages }}</span></div>
        <ol><li v-for="(item, index) in visible" :key="`${item.segment_id}:${item.code}:${index}`" :data-warning-result="item.status"><strong>{{ item.segment_id ? `Đoạn ${numbers.get(item.segment_id) ?? item.segment_id}` : 'Toàn dự án' }} · {{ item.status === 'fixed' ? 'Đã sửa' : item.status === 'pending' ? 'Chờ xử lý' : 'Chưa sửa được' }}</strong><p>{{ item.reason || 'Đang chờ kết quả kiểm tra.' }}</p></li></ol>
        <p v-if="!items.length" class="micro">Không có mục thuộc bộ lọc này.</p>
        <nav aria-label="Phân trang kết quả xử lý cảnh báo"><button class="btn small" :disabled="page <= 1" @click="page--">Trang trước</button><span>{{ page }} / {{ pages }}</span><button class="btn small" :disabled="page >= pages" @click="page++">Trang sau</button></nav>
      </details>
    </template>
    <div v-if="history.length" class="warning-resolution-history"><label>Đợt có thể hoàn tác <select v-model="selected" :disabled="busy" aria-label="Chọn đợt xử lý để hoàn tác"><option v-for="entry in history" :key="entry.id" :value="entry.id">{{ time(entry.created) }}{{ entry.summary ? ` · ${entry.summary.fixed} mục đã sửa` : '' }}</option></select></label><button class="btn small" :disabled="busy || !!restoreBlock || !selected" :aria-busy="restoring" :title="restoreBlock" @click="restore">{{ restoring ? 'Đang hoàn tác…' : 'Hoàn tác đợt xử lý' }}</button><p v-if="restoreBlock" class="micro">{{ restoreBlock }}</p><p class="micro">Khôi phục dữ liệu trước đợt được chọn; giữ các tệp âm thanh và bản xuất trong lịch sử.</p></div>
  </section>
</template>

<style scoped>
.warning-resolution { flex: 0 0 auto; padding: 14px 18px; border-bottom: 1px solid var(--line); background: #f3f8fa; font-size: 12px; line-height: 1.6; }
.warning-resolution-heading, .warning-resolution-tools, .warning-resolution nav { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.warning-resolution h3 { font-size: 13px; }
.warning-resolution-heading > span { color: var(--muted); }
.warning-resolution-details { margin-top: 8px; }
.warning-resolution summary { cursor: pointer; color: var(--accent); }
.warning-resolution-tools { margin: 10px 0; flex-wrap: wrap; }
.warning-resolution select { border: 1px solid var(--line); border-radius: 4px; background: var(--panel); padding: 5px 7px; margin-left: 7px; max-width: 100%; }
.warning-resolution ol { max-height: 240px; overflow-y: auto; padding-left: 22px; margin: 6px 0 10px; }
.warning-resolution li { padding: 6px 5px; border-bottom: 1px solid var(--line); }
.warning-resolution li p { overflow-wrap: anywhere; white-space: pre-wrap; }
.warning-resolution nav { justify-content: flex-start; }
.warning-resolution-history { margin-top: 10px; display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
.warning-resolution-history > p { flex-basis: 100%; }
</style>
