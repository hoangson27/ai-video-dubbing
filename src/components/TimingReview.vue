<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import { timestamp } from '../workflow'
import { segmentTimingFindings, speechQualityReceipt, timingQualitySummary } from '../review'
import type { Job, Segment, SpeechGroup, TimingFinding, TimingMetrics } from '../workflow'
import type { OperationFeedback } from '../loading'

type Filter = 'all' | 'info' | 'warning' | 'error'
const props = defineProps<{
  job: Job
  busy: boolean
  processing?: boolean
  pausing?: boolean
  drafts: Record<string, string>
  initialFilter?: Filter
  selectedId?: string
  audioId?: string
  audioUrl?: string
  audioLoadingId?: string
  groupAudioKey?: string
  groupAudioUrl?: string
  groupLoadingKey?: string
  error?: string
  notice?: string
  operation?: OperationFeedback | null
}>()
const emit = defineEmits<{
  close: []
  select: [segment: Segment]
  source: [segment: Segment]
  preview: [segment: Segment]
  groupPreview: [group: SpeechGroup]
  propose: [segment: Segment]
  apply: [segment: Segment]
  reapprove: [segment: Segment]
  clear: [segment: Segment]
  pause: []
}>()
const filters: { id: Filter; label: string }[] = [{ id: 'all', label: 'Tất cả' }, { id: 'error', label: 'Cần xử lý thời gian' }, { id: 'warning', label: 'Cần rà soát' }, { id: 'info', label: 'Chi tiết điều chỉnh' }]
const filter = ref<Filter>(props.initialFilter ?? 'error')
const query = ref('')
const page = ref(1)
const pageSize = 50
const selected = ref('')
const panel = ref<HTMLElement | null>(null)
let priorFocus: HTMLElement | null = null
const counts = computed(() => timingQualitySummary(props.job))
const rows = computed(() => props.job.segments.map((segment, index) => ({ segment, number: index + 1, findings: segmentTimingFindings(segment) })))
type Row = (typeof rows.value)[number]
const matches = (row: Row, value: Filter) => value === 'all' || row.findings.some((finding) => finding.severity === value)
const searchable = (value: string) => value.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/gi, 'd').toLocaleLowerCase('vi')
const filtered = computed(() => rows.value.filter((row) => matches(row, filter.value) && searchable([
  row.number, row.segment.id, row.segment.text, row.segment.translation, timestamp(row.segment.start),
].join(' ')).includes(searchable(query.value.trim()))))
const filterCounts = computed(() => Object.fromEntries(filters.map(({ id }) => [id, rows.value.filter((row) => matches(row, id)).length])))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const selectedRow = computed(() => rows.value.find((row) => row.segment.id === selected.value))
const cue = computed(() => selectedRow.value?.segment)
const selectedGroup = computed(() => props.job.speech_groups?.find((group) => group.selected && group.segment_ids.includes(cue.value?.id ?? '')))
const proposal = computed(() => cue.value?.speech_proposal)
const candidate = computed({
  get: () => cue.value ? props.drafts[cue.value.id] ?? proposal.value?.text ?? '' : '',
  set: (value: string) => { if (cue.value) props.drafts[cue.value.id] = value },
})
const manualDraft = computed(() => !!cue.value && props.drafts[cue.value.id] !== undefined && candidate.value.trim() !== (proposal.value?.text ?? '').trim())
const canApply = computed(() => !props.busy && !!cue.value && !!candidate.value.trim() && candidate.value.trim().length <= 2000 && (manualDraft.value || proposal.value?.status === 'proposed'))
const canReapprove = computed(() => !props.busy && cue.value?.speech_override?.status === 'stale' && !!cue.value.speech_override.text.trim())
const currentSpeech = computed(() => {
  const segment = cue.value
  if (!segment) return ''
  const quality = speechQualityReceipt(segment, props.job.options)
  return quality?.spoken_text || (segment.speech_override ? segment.speech_override.text : segment.spoken_text || segment.translation) || 'Chưa có lời đọc.'
})
const candidateStatus = computed(() => manualDraft.value ? 'Bản sửa thủ công chưa duyệt' : proposal.value?.status === 'proposed' ? 'Chờ bạn duyệt'
  : proposal.value?.status === 'stale' ? 'Gợi ý đã hết hạn' : proposal.value?.status === 'rejected' ? 'Chưa có phương án hữu ích' : 'Bạn có thể nhập lời đọc trực tiếp')
const timingState = (segment: Segment) => !segment.timing_quality ? 'Chưa kiểm tra theo chính sách mới'
  : segment.timing_quality.status === 'stale' ? 'Cần kiểm tra lại sau thay đổi'
  : segment.timing_quality?.status === 'pending' ? 'Chờ đo giọng đọc'
    : segmentTimingFindings(segment).some((finding) => finding.severity === 'error') ? 'Cần xử lý thời gian'
      : segmentTimingFindings(segment).some((finding) => finding.severity === 'warning') ? 'Cần rà soát'
        : segment.timing_quality?.status === 'adjusted' ? (segment.timing_quality.metrics.rendered_seconds !== undefined ? 'Đã tự điều chỉnh' : 'Có phương án tự căn')
          : segment.timing_quality.metrics.rendered_seconds !== undefined ? 'Đủ khung thời gian' : 'Có thể vừa khung; chờ căn thực tế'
const severityLabel = (finding: TimingFinding) => finding.severity === 'error' ? 'Cần xử lý thời gian' : finding.severity === 'warning' ? 'Cần rà soát' : 'Thông tin điều chỉnh'
const actionLabels: Record<string, string> = {
  review_source_boundaries: 'Nghe nguồn và kiểm tra lại mốc thời gian.',
  review_spoken_text: 'Đối chiếu nghĩa và sửa lời đọc cho vừa khung.',
  regenerate_audio: 'Tạo lại giọng hoặc nhập bản thu hợp lệ trong Giọng đọc.',
  generate_audio: 'Tạo giọng để kiểm tra thời lượng thực tế.',
  listen_audio: 'Nghe đủ lời đọc để kiểm tra nhịp và nội dung.',
}
function metricsText(metrics: TimingMetrics) {
  const seconds = (value: number | undefined) => Number.isFinite(value) ? `${value!.toFixed(2).replace('.', ',')} s` : ''
  return [metrics.audio_seconds !== undefined ? `Audio ${seconds(metrics.audio_seconds)}` : '', metrics.source_seconds !== undefined ? `Mốc nguồn ${seconds(metrics.source_seconds)}` : '',
    metrics.available_seconds !== undefined ? `Khung dùng được ${seconds(metrics.available_seconds)}` : '', metrics.speed !== undefined ? `Tốc độ ${metrics.speed.toFixed(2).replace('.', ',')}×` : '',
    typeof metrics.required_speed === 'number' && Number.isFinite(metrics.required_speed) ? `Cần ${metrics.required_speed.toFixed(2).replace('.', ',')}×` : '', metrics.shortage_seconds ? `Còn thiếu ${seconds(metrics.shortage_seconds)}` : '',
    metrics.used_gap_seconds ? `Đã dùng khoảng nghỉ ${seconds(metrics.used_gap_seconds)}` : ''].filter(Boolean).join(' · ')
}
function selectRow(row: Row) { selected.value = row.segment.id; emit('select', row.segment) }
function selectFirst() { selected.value = filtered.value[0]?.segment.id ?? '' }
watch([filter, query], () => { page.value = 1; selectFirst() }, { flush: 'sync' })
watch(pageCount, (value) => { page.value = Math.min(page.value, value) })
watch(() => props.job.id, () => {
  filter.value = props.initialFilter ?? 'error'; page.value = 1; query.value = ''
  const preferred = filtered.value.find((row) => row.segment.id === props.selectedId)
  selected.value = preferred?.segment.id ?? filtered.value[0]?.segment.id ?? ''
}, { immediate: true, flush: 'sync' })
watch(rows, () => { if (!rows.value.some((row) => row.segment.id === selected.value)) selectFirst() })
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); emit('close'); return }
  if (event.key !== 'Tab' || !panel.value?.querySelectorAll) return
  const controls = [...panel.value.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), audio, [tabindex="0"]')]
  const first = controls[0], last = controls.at(-1)
  if (!first || !last) return
  const active = typeof document === 'undefined' ? null : document.activeElement
  if (event.shiftKey && (active === first || active === panel.value)) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus() }
}
onMounted(async () => { priorFocus = typeof document === 'undefined' ? null : document.activeElement as HTMLElement | null; await nextTick(); panel.value?.focus?.({ preventScroll: true }) })
onBeforeUnmount(() => { if (priorFocus?.isConnected) priorFocus.focus?.({ preventScroll: true }) })
</script>

<template>
  <div class="dialog-backdrop timing-backdrop" @click.self="$emit('close')">
    <section ref="panel" class="timing-review" role="dialog" aria-modal="true" aria-labelledby="timing-review-heading" tabindex="-1" @keydown="onKeydown">
      <header class="timing-heading"><div><h2 id="timing-review-heading">Căn lời đọc</h2><p>{{ job.title || job.source }}</p><p>Đoạn có điều chỉnh: {{ counts.adjusted }} · Cần xử lý: {{ counts.blocked }} · Cần rà soát: {{ counts.review }} · Chờ kiểm tra: {{ counts.pending }}</p></div><button class="btn icon-btn" aria-label="Đóng căn lời đọc" @click="$emit('close')"><StudioIcon name="close" :size="20" /></button></header>
      <div class="timing-controls"><nav aria-label="Lọc kết quả thời gian"><button v-for="item in filters" :key="item.id" class="btn small" :data-timing-filter="item.id" :aria-pressed="filter === item.id" @click="filter = item.id">{{ item.label }} <span>{{ filterCounts[item.id] }}</span></button></nav><input v-model="query" type="search" aria-label="Tìm đoạn căn lời đọc" placeholder="Tìm số đoạn, lời gốc hoặc bản dịch" /></div>
      <div v-if="processing" class="notice warn timing-processing"><span>Đang xử lý. Tạm dừng để sửa lời đọc hoặc mốc nguồn.</span><button class="btn small" :disabled="pausing" @click="$emit('pause')">{{ pausing ? 'Đang chờ tạm dừng' : 'Tạm dừng để chỉnh sửa' }}</button></div>
      <div class="timing-body">
        <aside class="timing-sidebar" aria-label="Các đoạn căn lời đọc"><p class="timing-list-summary">{{ filtered.length }} đoạn · Trang {{ page }} / {{ pageCount }}</p><ol><li v-for="row in visible" :key="row.segment.id"><button :data-timing-id="row.segment.id" :aria-current="selected === row.segment.id ? 'true' : undefined" @click="selectRow(row)"><strong>Đoạn {{ row.number }} <time>{{ timestamp(row.segment.start) }}</time></strong><span>{{ row.segment.translation || row.segment.text }}</span><small>{{ timingState(row.segment) }}</small></button></li></ol><p v-if="!filtered.length" class="timing-empty">Không có đoạn thuộc bộ lọc này.</p><nav class="timing-pagination" aria-label="Phân trang thời gian"><button class="btn small" aria-label="Trang trước thời gian" :disabled="page <= 1" @click="page--">Trước</button><span>{{ page }} / {{ pageCount }}</span><button class="btn small" aria-label="Trang sau thời gian" :disabled="page >= pageCount" @click="page++">Sau</button></nav></aside>
        <section v-if="selectedRow && cue" class="timing-detail" aria-label="Chi tiết căn lời đọc">
          <div class="timing-detail-heading"><div><h3>Đoạn {{ selectedRow.number }}</h3><p>{{ timestamp(cue.start) }}–{{ timestamp(cue.end) }}</p></div><span class="chip neutral">{{ timingState(cue) }}</span></div>
          <p v-if="cue.timing_quality?.status === 'stale'" class="notice warn">Số đo cũ đã hết hạn. Tạo hoặc kiểm tra lại giọng sau thay đổi; các lỗi cũ không được tính cho bản hiện tại.</p>
          <p v-else-if="cue.timing_quality?.status === 'pending'" class="micro">Thời gian sẽ được kiểm tra khi có giọng đọc hiện hành.</p>
          <p v-if="metricsText(cue.timing_quality?.metrics || {})" class="timing-metrics">{{ metricsText(cue.timing_quality?.metrics || {}) }}</p>
          <ul class="timing-findings"><li v-for="finding in selectedRow.findings" :key="finding.key" :class="finding.severity"><strong>{{ severityLabel(finding) }}</strong><p>{{ finding.message }}</p><p v-if="finding.segment_ids.length > 1" class="timing-group">{{ finding.phase === 'aligned' ? 'Đã căn liền' : 'Phương án căn liền' }} {{ finding.segment_ids.length }} đoạn. Nghe lại toàn nhóm để kiểm tra nhịp lời.</p><p v-if="metricsText(finding.metrics)" class="timing-metrics">{{ metricsText(finding.metrics) }}</p><p v-if="finding.action">{{ actionLabels[finding.action] || finding.action }}</p></li></ul>
          <div class="timing-audio"><button class="btn small" :disabled="!cue.audio_path || audioLoadingId === cue.id" :aria-busy="audioLoadingId === cue.id" @click="$emit('preview', cue)"><LoadingSpinner v-if="audioLoadingId === cue.id" :size="15" /><StudioIcon v-else name="play" :size="15" />{{ audioLoadingId === cue.id ? 'Đang mở lời đọc…' : 'Nghe đủ câu' }}</button><button class="text-button" @click="$emit('source', cue)">Nghe nguồn và kiểm tra mốc</button><audio v-if="audioId === cue.id && audioUrl" :key="audioUrl" :src="audioUrl" controls autoplay aria-label="Toàn bộ âm thanh của đoạn" /></div>
          <div v-if="selectedGroup" class="timing-audio"><button class="btn small" :disabled="groupLoadingKey === selectedGroup.key" :aria-busy="groupLoadingKey === selectedGroup.key" @click="$emit('groupPreview', selectedGroup)"><LoadingSpinner v-if="groupLoadingKey === selectedGroup.key" :size="15" />{{ groupLoadingKey === selectedGroup.key ? 'Đang mở nhóm…' : `Nghe đủ nhóm ${selectedGroup.segment_ids.length} đoạn` }}</button><span class="micro">Đã chuẩn bị lời đọc nhóm {{ selectedGroup.segment_ids.length }} đoạn. Nghe nhịp của toàn nhóm.</span><audio v-if="groupAudioKey === selectedGroup.key && groupAudioUrl" :key="groupAudioUrl" :src="groupAudioUrl" controls autoplay aria-label="Toàn bộ âm thanh nhóm" /></div>
          <section class="timing-source"><h4>Lời gốc</h4><p>{{ cue.text }}</p></section>
          <div class="speech-comparison"><section><h4>Bản dịch / phụ đề</h4><p>{{ cue.translation }}</p></section><section><h4>Lời đọc hiện tại</h4><p>{{ currentSpeech }}</p><small v-if="cue.speech_override">{{ cue.speech_override.status === 'approved' ? 'Lời đọc đã duyệt' : 'Lời đọc đã duyệt cần duyệt lại' }}</small></section><label><strong>Ứng viên lời đọc</strong><textarea v-model="candidate" :disabled="busy" maxlength="2000" rows="5" aria-label="Ứng viên lời đọc" /><small>{{ candidateStatus }}</small></label></div>
          <p v-if="proposal?.reason" class="micro timing-helper-reason">{{ proposal.reason }} Bạn vẫn có thể nhập lời đọc trực tiếp.</p>
          <p class="micro timing-approval-note">Đối chiếu nghĩa, tên, số và phủ định trước khi áp dụng. Gợi ý chưa duyệt không thay bản dịch, phụ đề hoặc giọng đọc.</p>
          <p v-if="cue.audio_manual || cue.manual_take_pending" class="notice warn">Đoạn này có bản thu thủ công. Sau khi thay lời đọc, cần chọn hoặc xác nhận lại bản thu, hoặc chuyển sang tạo giọng TTS trong Giọng đọc. Bản thu cũ được giữ trong lịch sử.</p>
          <div class="timing-editor-actions"><button class="btn" :disabled="busy" @click="$emit('propose', cue)">Gợi ý lời đọc ngắn hơn</button><button class="btn primary" :disabled="!canApply" @click="canApply && $emit('apply', cue)">Áp dụng lời đọc</button><button v-if="cue.speech_override?.status === 'stale'" class="btn" :disabled="!canReapprove" @click="canReapprove && $emit('reapprove', cue)">Duyệt lại lời đọc hiện tại</button><button v-if="cue.speech_override" class="text-button" :disabled="busy" @click="$emit('clear', cue)">Dùng lại lời đọc từ bản dịch</button></div>
        </section>
        <section v-else class="timing-detail timing-empty">Chọn bộ lọc khác để xem kết quả hoặc sửa lời đọc.</section>
      </div>
      <footer class="timing-footer"><p v-if="error" role="alert" class="timing-error">{{ error }}</p><p v-else-if="busy && operation" role="status"><LoadingSpinner :size="14" />{{ operation.label }}</p><p v-else-if="notice" role="status">{{ notice }}</p><p v-else>Thông tin điều chỉnh không được tính là cảnh báo. Sau khi duyệt lời đọc, tạo lại giọng và đo lại thời gian.</p><button class="btn" @click="$emit('close')">Đóng</button></footer>
    </section>
  </div>
</template>

<style scoped>
.timing-backdrop { z-index: 40; padding: 22px; }
.timing-review { width: min(1480px, 100%); height: min(940px, calc(100dvh - 44px)); display: flex; flex-direction: column; overflow: hidden; border-radius: 10px; background: var(--panel); box-shadow: 0 18px 80px #172b3a33; color: var(--text); }
.timing-review:focus { outline: none; }
.timing-heading, .timing-detail-heading, .timing-footer { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; padding: 18px 24px; }
.timing-heading h2 { font-size: 22px; font-weight: 660; }
.timing-heading p, .timing-detail-heading p { color: var(--muted); font-size: 12px; line-height: 1.7; margin-top: 4px; }
.timing-heading p:first-of-type { max-width: 100ch; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.timing-controls { padding: 0 24px 14px; border-bottom: 1px solid var(--line); }
.timing-controls nav { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.timing-controls button[aria-pressed=true] { color: var(--accent); border-color: var(--accent); background: #edf6fa; }
.timing-controls button span { margin-left: 6px; font-size: 11px; }
.timing-controls input { width: min(650px, 100%); padding: 8px 10px; border: 1px solid var(--line); background: var(--field); border-radius: 5px; }
.timing-processing { margin: 10px 24px; display: flex; justify-content: space-between; align-items: center; }
.timing-body { display: grid; grid-template-columns: minmax(260px, 30%) minmax(0, 1fr); flex: 1; min-height: 0; }
.timing-sidebar { display: flex; flex-direction: column; min-height: 0; background: #f8fafc; border-right: 1px solid var(--line); }
.timing-list-summary { padding: 12px 16px; color: var(--muted); font-size: 11px; border-bottom: 1px solid var(--line); }
.timing-sidebar ol { list-style: none; margin: 0; padding: 0; overflow-y: auto; flex: 1; }
.timing-sidebar li > button { display: grid; gap: 7px; padding: 13px 16px; text-align: left; width: 100%; border: 0; border-bottom: 1px solid var(--line); border-left: 3px solid transparent; background: transparent; color: var(--text); }
.timing-sidebar li > button[aria-current=true] { background: #eaf3f7; border-left-color: var(--accent); }
.timing-sidebar strong { font-size: 12px; color: var(--accent); }
.timing-sidebar time { margin-left: 10px; color: var(--muted); font-size: 10px; font-weight: 400; }
.timing-sidebar li span { font-size: 12px; line-height: 1.55; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
.timing-sidebar small { font-size: 10px; color: var(--muted); }
.timing-pagination { display: flex; align-items: center; justify-content: space-between; padding: 11px 14px; border-top: 1px solid var(--line); font-size: 11px; }
.timing-detail { padding: 18px 24px; overflow-y: auto; min-width: 0; }
.timing-detail-heading { padding: 0 0 12px; flex-wrap: wrap; }
.timing-detail h3 { font-size: 19px; }
.timing-detail h4 { font-size: 12px; font-weight: 650; margin-bottom: 7px; }
.timing-findings { display: grid; gap: 8px; list-style: none; padding: 0; margin: 10px 0 14px; }
.timing-findings li { padding: 11px 13px; background: #eef6f9; border-left: 3px solid var(--accent); font-size: 12px; line-height: 1.65; }
.timing-findings .warning { background: #fffaf1; border-color: var(--amber); }
.timing-findings .error { background: #fff5f3; border-color: var(--error); }
.timing-findings p { margin-top: 4px; overflow-wrap: anywhere; }
.timing-metrics, .timing-group { color: var(--muted); font-size: 12px; line-height: 1.7; }
.timing-audio { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin: 14px 0; }
.timing-audio audio { width: 100%; height: 38px; }
.timing-source { margin: 14px 0 18px; }
.timing-source p, .speech-comparison section p { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.7; }
.timing-source p { padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--field); }
.speech-comparison { display: grid; grid-template-columns: 1fr 1fr 1.2fr; gap: 12px; }
.speech-comparison > section, .speech-comparison > label { min-width: 0; padding: 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--field); }
.speech-comparison label { display: flex; flex-direction: column; gap: 7px; font-size: 12px; background: var(--panel); }
.speech-comparison textarea { width: 100%; min-height: 140px; resize: vertical; padding: 9px 10px; border: 1px solid #a6bdca; border-radius: 5px; font-size: 13px; line-height: 1.7; color: var(--text); background: var(--panel); }
.speech-comparison small { display: block; margin-top: 7px; font-size: 11px; line-height: 1.6; color: var(--muted); }
.timing-helper-reason, .timing-approval-note { margin-top: 12px; line-height: 1.7; }
.timing-editor-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 16px; padding-bottom: 10px; }
.timing-footer { align-items: center; border-top: 1px solid var(--line); background: #f8fafc; padding: 13px 24px; }
.timing-footer p { display: flex; align-items: center; gap: 7px; font-size: 11px; color: var(--muted); line-height: 1.7; max-height: 55px; overflow-y: auto; }
.timing-footer p.timing-error { color: var(--error); }
.timing-empty { padding: 25px 16px; color: var(--muted); font-size: 12px; }
@media (max-width: 1100px) { .speech-comparison { grid-template-columns: 1fr 1fr; } .speech-comparison > label { grid-column: 1 / -1; } }
@media (max-width: 760px) { .timing-backdrop { padding: 10px; } .timing-review { height: calc(100dvh - 20px); } .timing-body { grid-template-columns: minmax(180px, 30%) minmax(0, 1fr); } .timing-heading, .timing-footer, .timing-detail { padding: 14px; } .timing-controls { padding: 0 14px 12px; } .speech-comparison { grid-template-columns: 1fr; } }
</style>
