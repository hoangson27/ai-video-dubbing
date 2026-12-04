<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import { hasConfirmedManualTake, hasDraftChange, sourceDraftChanged, timestamp } from '../workflow'
import { canRepairTranslation, segmentReviewWarnings, speechReviewState, textQualitySummary } from '../review'
import type { Job, Segment, SourceDraft } from '../workflow'
import type { ReviewWarning } from '../review'
import type { OperationFeedback } from '../loading'

const props = defineProps<{
  job: Job
  busy: boolean
  processing?: boolean
  pausing?: boolean
  error?: string
  notice?: string
  selectedId?: string
  operation?: OperationFeedback | null
  sourceDrafts?: Record<string, SourceDraft>
  textOptionsDirty?: boolean
  repairBlock?: string
  resumeRepairLabel?: string
}>()
const drafts = defineModel<Record<string, string>>('drafts', { required: true })
const emit = defineEmits<{
  close: []
  select: [segment: Segment]
  save: [segment: Segment]
  saveAll: [segments: Segment[]]
  pause: []
  source: [segment: Segment]
  repair: [ids: string[]]
  resumeRepair: []
}>()

type Filter = 'all' | 'required' | 'translation' | 'source' | 'timing' | 'changed'
interface ReviewRow { segment: Segment; number: number; warnings: ReviewWarning[]; changed: boolean }
const filters: { id: Filter; label: string }[] = [
  { id: 'all', label: 'Tất cả' }, { id: 'required', label: 'Cần sửa để tạo giọng' },
  { id: 'translation', label: 'Nội dung dịch' }, { id: 'source', label: 'Lời gốc' },
  { id: 'timing', label: 'Thời gian và đồng bộ' }, { id: 'changed', label: 'Chưa lưu' },
]
const filter = ref<Filter>('all')
const query = ref('')
const page = ref(1)
const pageSize = 50
const selected = ref('')
const repairSelection = ref(new Set<string>())
const panel = ref<HTMLElement | null>(null)
const cueList = ref<HTMLOListElement | null>(null)
let priorFocus: HTMLElement | null = null
const diagnosedSegments = computed(() => props.job.segments.map((segment, index) => ({
  segment, number: index + 1, warnings: segmentReviewWarnings(segment, props.job.options),
})))
const rows = computed<ReviewRow[]>(() => diagnosedSegments.value.map((row) => ({
  ...row, changed: hasDraftChange(drafts.value[row.segment.id], row.segment.translation),
})))
const dirtyRows = computed(() => rows.value.filter((row) => row.changed))
const warningRows = computed(() => rows.value.filter((row) => row.warnings.length))
const reviewRows = computed(() => rows.value.filter((row) => row.warnings.length || row.changed))
const required = (row: ReviewRow) => row.warnings.some((warning) => warning.impact === 'required')
function matches(row: ReviewRow, key: Filter) {
  if (key === 'all') return true
  if (key === 'changed') return row.changed
  if (key === 'required') return required(row)
  return row.warnings.some((warning) => warning.category === key)
}
const filterCounts = computed(() => Object.fromEntries(filters.map(({ id }) => [id, reviewRows.value.filter((row) => matches(row, id)).length])))
const searchable = (value: string) => value.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/gi, 'd').toLocaleLowerCase('vi')
const filteredRows = computed(() => {
  const term = searchable(query.value.trim())
  return reviewRows.value.filter((row) => matches(row, filter.value) && (!term || searchable([
    row.number, row.segment.id, row.segment.text, row.segment.translation, drafts.value[row.segment.id], timestamp(row.segment.start),
  ].join(' ')).includes(term)))
})
const pageCount = computed(() => Math.max(1, Math.ceil(filteredRows.value.length / pageSize)))
const visibleRows = computed(() => filteredRows.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const selectedRow = computed(() => rows.value.find((row) => row.segment.id === selected.value))
const selectedText = computed(() => selectedRow.value ? textFor(selectedRow.value.segment) : '')
const sourceChanged = (segment: Segment) => sourceDraftChanged(props.sourceDrafts?.[segment.id], segment)
const selectedOptionsDirty = computed(() => !!props.textOptionsDirty || !!(selectedRow.value && sourceChanged(selectedRow.value.segment)))
const selectedState = computed(() => selectedRow.value ? speechReviewState(selectedRow.value.segment, props.job.options,
  selectedRow.value.segment.speech_quality ? selectedText.value : undefined, selectedOptionsDirty.value) : null)
const draftState = computed(() => selectedRow.value ? speechReviewState({ ...selectedRow.value.segment,
  translation_stale: false, audio_path: selectedRow.value.changed ? null : selectedRow.value.segment.audio_path,
}, props.job.options, selectedText.value, selectedOptionsDirty.value) : null)
const qualityCounts = computed(() => textQualitySummary(props.job))
const repairable = (row: ReviewRow) => !props.job.legacy && !row.changed && !sourceChanged(row.segment) && canRepairTranslation(row.segment, row.warnings)
const chosenRepairs = computed(() => rows.value.filter((row) => repairSelection.value.has(row.segment.id) && repairable(row)))
const repairing = computed(() => props.operation?.action === 'repair-translations' && props.operation.target === props.job.id)
const repairDisabled = computed(() => props.busy || !!props.repairBlock || !!props.textOptionsDirty)
function textFor(segment: Segment) { return drafts.value[segment.id] ?? segment.translation ?? '' }
function invalidText(segment: Segment) {
  const text = textFor(segment).trim()
  return !text ? 'Nhập bản dịch trước khi lưu.' : text.length > 2000 ? 'Bản dịch tối đa 2.000 ký tự. Rút gọn bản sửa trước khi lưu.' : ''
}
const canConfirm = computed(() => !!selectedRow.value && !selectedRow.value.changed && !invalidText(selectedRow.value.segment) && !!(
  selectedRow.value.segment.translation_stale || selectedRow.value.segment.translation_generation_issue
  || (selectedRow.value.segment.translation_needs_review && !selectedRow.value.segment.translation_error)
))
const canSave = computed(() => !!selectedRow.value && !props.busy && !invalidText(selectedRow.value.segment)
  && (selectedRow.value.changed || canConfirm.value))
const invalidDirtyRow = computed(() => dirtyRows.value.find((row) => invalidText(row.segment)))
const canSaveAll = computed(() => !props.busy && dirtyRows.value.length > 0 && !invalidDirtyRow.value)
const canNext = computed(() => filteredRows.value.some((row) => row.segment.id !== selected.value))
const savingSelected = computed(() => props.operation?.action === 'save-translation' && props.operation.target === selected.value)
const savingAll = computed(() => props.operation?.action === 'save-translations' && props.operation.target === props.job.id)
const saving = computed(() => savingAll.value || (props.operation?.action === 'save-translation' && props.job.segments.some((row) => row.id === props.operation?.target)))

function revealSelection(id: string) {
  selected.value = id
  const index = filteredRows.value.findIndex((row) => row.segment.id === id)
  if (index >= 0) page.value = Math.floor(index / pageSize) + 1
}
function selectRow(row: ReviewRow) {
  revealSelection(row.segment.id)
  emit('select', row.segment)
}
function selectFirst() {
  const row = filteredRows.value[0]
  if (row) selectRow(row)
  else selected.value = ''
}
watch([filter, query], () => { page.value = 1; selectFirst() }, { flush: 'sync' })
watch(pageCount, (count) => { page.value = Math.min(page.value, count) })
watch(() => props.job.id, () => {
  repairSelection.value = new Set()
  filter.value = 'all'
  query.value = ''
  page.value = 1
  const preferred = reviewRows.value.find((row) => row.segment.id === props.selectedId)
    ?? reviewRows.value.find(required) ?? reviewRows.value[0]
  revealSelection(preferred?.segment.id ?? '')
}, { immediate: true, flush: 'sync' })
watch(() => props.selectedId, (id) => {
  if (id && rows.value.some((row) => row.segment.id === id)) revealSelection(id)
})
watch([selected, page], async () => {
  const id = selected.value, jobId = props.job.id, currentPage = page.value
  await nextTick()
  if (id !== selected.value || jobId !== props.job.id || currentPage !== page.value) return
  const list = cueList.value
  const row = list?.querySelector?.<HTMLElement>('[aria-current="true"]')
  if (!list?.getBoundingClientRect || !row?.getBoundingClientRect) return
  const bounds = list.getBoundingClientRect(), target = row.getBoundingClientRect()
  if (target.top < bounds.top) list.scrollTop += target.top - bounds.top
  else if (target.bottom > bounds.bottom) list.scrollTop += target.bottom - bounds.bottom
}, { immediate: true, flush: 'post' })
watch(rows, () => {
  if (!rows.value.some((row) => row.segment.id === selected.value)) selectFirst()
})
function nextWarning() {
  const index = selectedRow.value?.number ?? 0
  const next = filteredRows.value.find((row) => row.number > index) ?? filteredRows.value[0]
  if (!next) return
  page.value = Math.floor(filteredRows.value.indexOf(next) / pageSize) + 1
  selectRow(next)
}
function saveSelected() { if (canSave.value && selectedRow.value) emit('save', selectedRow.value.segment) }
function saveAll() { if (canSaveAll.value) emit('saveAll', dirtyRows.value.map((row) => row.segment)) }
function toggleRepair(row: ReviewRow) {
  if (!repairDisabled.value && repairable(row) && !repairSelection.value.delete(row.segment.id)) repairSelection.value.add(row.segment.id)
}
function repairSelected() {
  if (repairDisabled.value) return
  if (props.resumeRepairLabel) emit('resumeRepair')
  else if (chosenRepairs.value.length) emit('repair', chosenRepairs.value.map((row) => row.segment.id))
}
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); emit('close'); return }
  if (event.key !== 'Tab' || !panel.value?.querySelectorAll) return
  const controls = [...panel.value.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), [tabindex="0"]')]
  const first = controls[0], last = controls.at(-1)
  if (!first || !last) { event.preventDefault(); panel.value.focus(); return }
  const active = typeof document === 'undefined' ? null : document.activeElement
  if (event.shiftKey && (active === first || active === panel.value)) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus() }
}
onMounted(async () => {
  priorFocus = typeof document === 'undefined' ? null : document.activeElement as HTMLElement | null
  await nextTick()
  panel.value?.focus?.({ preventScroll: true })
})
onBeforeUnmount(() => { if (priorFocus?.isConnected) priorFocus.focus?.({ preventScroll: true }) })
</script>

<template>
  <div class="dialog-backdrop review-backdrop" @click.self="$emit('close')">
    <section ref="panel" class="translation-review" role="dialog" aria-modal="true" aria-labelledby="translation-review-heading" tabindex="-1" @keydown="onKeydown">
      <header class="review-heading">
        <div><h2 id="translation-review-heading">Rà soát bản dịch</h2><p class="review-project" :title="job.title || job.source">{{ job.title || job.source }}</p>
          <p v-if="job.text_quality_summary" class="review-subtitle">Kết quả đã lưu · {{ qualityCounts.processed }} có kết quả · {{ qualityCounts.ready }} đủ điều kiện tạo giọng · {{ qualityCounts.blocked }} cần sửa · {{ qualityCounts.review }} cần rà soát</p>
          <p class="review-subtitle">{{ warningRows.length }} đoạn có cảnh báo<span v-if="dirtyRows.length"> · {{ dirtyRows.length }} bản sửa chưa lưu</span>.</p>
        </div>
        <button class="btn icon-btn" aria-label="Đóng rà soát bản dịch" @click="$emit('close')"><StudioIcon name="close" :size="20" /></button>
      </header>
      <div class="review-controls">
        <nav class="review-filters" aria-label="Lọc cảnh báo bản dịch">
          <button v-for="item in filters" :key="item.id" type="button" :data-review-filter="item.id" :aria-pressed="filter === item.id" :class="{ required: item.id === 'required' }" @click="filter = item.id">{{ item.label }} <span>{{ filterCounts[item.id] }}</span></button>
        </nav>
        <label class="review-search"><span>Tìm đoạn</span><input v-model="query" type="search" aria-label="Tìm cảnh báo" placeholder="Số đoạn, thời gian, lời gốc hoặc bản dịch" /></label>
      </div>
      <div v-if="processing" class="review-messages">
        <div v-if="processing" class="notice warn review-processing"><span>Đang xử lý video. Bạn có thể xem cảnh báo; tạm dừng để chỉnh sửa.</span><button class="btn small" :disabled="pausing" :aria-busy="pausing" @click="$emit('pause')"><template v-if="pausing"><LoadingSpinner :size="15" />Đang chờ tạm dừng</template><template v-else>Tạm dừng để chỉnh sửa</template></button></div>
      </div>
      <div class="review-body">
        <aside class="review-sidebar" aria-label="Các đoạn cần rà soát">
          <div class="review-list-summary"><strong>{{ filteredRows.length }} đoạn</strong><span>Trang {{ page }} / {{ pageCount }}</span></div>
          <ol ref="cueList" class="review-list">
            <li v-for="row in visibleRows" :key="row.segment.id">
              <button class="review-row" :data-review-id="row.segment.id" :data-required="required(row)" :aria-current="selected === row.segment.id ? 'true' : undefined" @click="selectRow(row)">
                <span class="review-row-heading"><strong>Đoạn {{ row.number }}</strong><time>{{ timestamp(row.segment.start) }}–{{ timestamp(row.segment.end) }}</time></span>
                <span class="review-row-text">{{ textFor(row.segment) || row.segment.text }}</span>
                <span class="review-row-status"><span v-if="required(row)" class="review-impact required"><StudioIcon name="alert" :size="13" />Cần sửa để tạo giọng</span><span v-else-if="row.warnings.length" class="review-impact advisory">Cần xem lại</span><span v-if="row.changed" class="review-unsaved">Chưa lưu</span><span v-else-if="repairSelection.has(row.segment.id) && repairable(row)" class="review-unsaved">Đã chọn để sửa</span></span>
              </button>
            </li>
          </ol>
          <p v-if="!filteredRows.length" class="review-list-empty">{{ query ? 'Không tìm thấy đoạn phù hợp.' : filter === 'changed' ? 'Không có bản sửa chưa lưu.' : 'Không có đoạn thuộc bộ lọc này.' }}</p>
          <nav class="review-pagination" aria-label="Phân trang cảnh báo"><button class="btn small" aria-label="Trang trước cảnh báo" :disabled="page <= 1" @click="page--">Trước</button><span>{{ filteredRows.length ? (page - 1) * pageSize + 1 : 0 }}–{{ Math.min(page * pageSize, filteredRows.length) }} / {{ filteredRows.length }}</span><button class="btn small" aria-label="Trang sau cảnh báo" :disabled="page >= pageCount" @click="page++">Sau</button></nav>
        </aside>
        <section v-if="selectedRow" class="review-detail" aria-label="Chi tiết đoạn đang chọn">
          <div class="review-detail-heading"><div><h3>Đoạn {{ selectedRow.number }}</h3><p>{{ timestamp(selectedRow.segment.start) }}–{{ timestamp(selectedRow.segment.end) }} · {{ (selectedRow.segment.end - selectedRow.segment.start).toFixed(2) }} giây</p></div><span class="chip" :class="selectedState?.needsFix ? 'error' : 'neutral'">{{ selectedState?.label }}</span></div>
          <div class="review-speech-state" :class="{ required: selectedState?.needsFix }"><strong>Ảnh hưởng đến tạo giọng</strong><p>{{ selectedState?.detail }}</p></div>
          <p v-if="hasConfirmedManualTake(selectedRow.segment)" class="review-resolved"><StudioIcon name="check" :size="17" />{{ selectedRow.changed || selectedOptionsDirty ? 'Bản thu xác nhận cho nội dung đã lưu.' : 'Có bản thu đã xác nhận cho bản xuất.' }}</p>
          <section class="review-source"><div class="review-field-heading"><h4>Lời gốc</h4><button class="text-button" :disabled="busy" @click="$emit('source', selectedRow.segment)">Sửa lời gốc trên bàn làm việc</button></div><p tabindex="0" aria-label="Lời gốc của đoạn đang chọn">{{ selectedRow.segment.text }}</p></section>
          <label class="review-translation">Bản dịch tiếng Việt<textarea v-model="drafts[selectedRow.segment.id]" :data-review-editor-id="selectedRow.segment.id" aria-label="Bản dịch đang chỉnh sửa" :disabled="busy" maxlength="2000" rows="4" /></label>
          <div class="review-editor-meta"><span>{{ selectedRow.changed ? 'Bản sửa chưa lưu' : 'Nội dung đã lưu' }}</span><span :class="{ invalid: selectedText.trim().length > 2000 }">{{ selectedText.trim().length.toLocaleString('vi') }} / 2.000 ký tự</span></div>
          <section v-if="selectedState?.spokenText !== undefined" class="review-source"><div class="review-field-heading"><h4>Lời đọc dự kiến</h4></div><p>{{ selectedState.spokenText || 'Không có lời đọc' }}</p></section>
          <div class="review-editor-actions"><button class="btn primary" :aria-busy="savingSelected" :disabled="!canSave" @click="saveSelected"><LoadingSpinner v-if="savingSelected" :size="17" /><StudioIcon v-else name="check" :size="17" />{{ savingSelected ? operation?.label : canConfirm ? 'Xác nhận bản dịch' : 'Lưu đoạn' }}</button><button class="btn" :disabled="!canNext" @click="nextWarning">Đoạn cảnh báo tiếp</button><button v-if="!resumeRepairLabel && repairable(selectedRow)" class="btn" type="button" :disabled="repairDisabled" :title="repairBlock" :aria-pressed="repairSelection.has(selectedRow.segment.id)" @click="toggleRepair(selectedRow)">{{ repairSelection.has(selectedRow.segment.id) ? 'Bỏ chọn sửa đoạn' : 'Chọn đoạn để sửa' }}</button><span v-if="canConfirm && !savingSelected" class="review-confirm-help">Giữ nguyên nội dung và xác nhận bạn đã rà soát đoạn này.</span></div>
          <p v-if="selectedRow.changed && invalidText(selectedRow.segment)" class="review-validation">{{ invalidText(selectedRow.segment) }}</p>
          <div v-if="selectedRow.changed" class="review-draft-state" :class="{ required: draftState?.needsFix }"><strong>Sau khi lưu bản sửa</strong><p>{{ draftState?.detail }}</p><p v-if="selectedRow.segment.audio_path">Giọng đã có của đoạn này sẽ cần cập nhật theo bản dịch mới.</p></div>
          <div v-if="selectedRow.warnings.length" class="review-warning-details"><h4>{{ selectedRow.changed || selectedOptionsDirty ? 'Lý do trên bản đã lưu' : 'Lý do và hướng xử lý' }}</h4><ul class="review-reasons" aria-label="Lý do cần kiểm tra">
            <li v-for="warning in selectedRow.warnings" :key="warning.code + warning.impact + warning.detail" :class="warning.impact"><StudioIcon :name="warning.impact === 'required' ? 'alert' : 'lines'" :size="17" /><div><h4>{{ warning.title }}</h4><p>{{ warning.detail }}</p><p class="review-reason-impact">{{ warning.tts }}</p><p v-if="warning.action" class="review-reason-action">{{ warning.action }}</p></div></li>
          </ul></div>
          <p v-else-if="!selectedRow.changed" class="review-resolved"><StudioIcon name="check" :size="17" />Không còn cảnh báo cho đoạn này.</p>
        </section>
        <section v-else class="review-detail review-empty"><StudioIcon name="check" :size="32" /><h3>{{ warningRows.length || dirtyRows.length ? 'Chọn một đoạn để rà soát' : 'Không còn cảnh báo bản dịch' }}</h3><p>{{ warningRows.length || dirtyRows.length ? 'Đổi bộ lọc hoặc tìm kiếm để xem các đoạn khác.' : 'Bạn có thể đóng màn hình này để tiếp tục trên bàn làm việc.' }}</p></section>
      </div>
      <footer class="review-footer">
        <div class="review-footer-copy">
          <p v-if="error" class="review-validation" role="alert">{{ error }}</p>
          <p v-else-if="saving || repairing" class="review-feedback" role="status"><LoadingSpinner :size="14" />{{ operation?.label }}</p>
          <p v-else-if="notice" class="review-feedback" role="status"><StudioIcon name="check" :size="14" />{{ notice }}</p>
          <p v-else>Các bộ lọc dựa trên dữ liệu đã lưu.</p>
          <p v-if="invalidDirtyRow" class="review-validation">Đoạn {{ invalidDirtyRow.number }}: {{ invalidText(invalidDirtyRow.segment) }}</p>
          <p v-else-if="dirtyRows.length && !saving">Có {{ dirtyRows.length }} bản dịch đã sửa cần lưu.</p>
        </div>
        <div class="review-footer-actions"><button class="btn" @click="$emit('close')">Đóng</button><button v-if="resumeRepairLabel || chosenRepairs.length || repairing" class="btn" type="button" :aria-busy="repairing" :title="repairBlock" :disabled="repairDisabled || (!resumeRepairLabel && !chosenRepairs.length)" @click="repairSelected"><LoadingSpinner v-if="repairing" :size="17" />{{ repairing ? operation?.label : resumeRepairLabel || `Sửa các đoạn đã chọn (${chosenRepairs.length})` }}</button><button class="btn primary" :aria-busy="savingAll" :disabled="!canSaveAll" @click="saveAll"><LoadingSpinner v-if="savingAll" :size="17" /><StudioIcon v-else name="check" :size="17" />{{ savingAll ? operation?.label : `Lưu tất cả bản sửa (${dirtyRows.length})` }}</button></div>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.review-backdrop { z-index: 40; padding: 22px; }
.translation-review { display: flex; flex-direction: column; width: min(1480px, 100%); height: min(940px, calc(100dvh - 44px)); overflow: hidden; border-radius: 10px; background: var(--panel); color: var(--text); box-shadow: 0 18px 80px #172b3a33; }
.translation-review:focus { outline: none; }
.review-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; padding: 20px 24px 15px; }
.review-heading > div { min-width: 0; }
.review-heading h2 { font-size: 22px; line-height: 1.25; font-weight: 660; }
.review-project { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; color: var(--muted); margin-top: 5px; max-width: 110ch; }
.review-subtitle { font-size: 12px; color: var(--muted); margin-top: 8px; }
.review-controls { padding: 0 24px 14px; border-bottom: 1px solid var(--line); }
.review-filters { display: flex; gap: 6px; overflow-x: auto; padding: 3px 2px 10px; }
.review-filters button { display: inline-flex; align-items: center; justify-content: center; gap: 7px; flex: none; min-height: 34px; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; color: var(--muted); background: var(--panel); font-size: 12px; font-weight: 600; }
.review-filters button span { min-width: 19px; padding: 0 4px; border-radius: 3px; background: var(--field); color: var(--text); font-size: 11px; }
.review-filters button[aria-pressed=true] { color: var(--accent); border-color: var(--accent); background: #edf6fa; }
.review-filters button.required { color: var(--error); }
.review-filters button.required[aria-pressed=true] { border-color: var(--error); background: #fff2f0; }
.review-search { display: flex; align-items: center; gap: 12px; color: var(--muted); font-size: 12px; }
.review-search input { width: 100%; max-width: 650px; min-width: 0; border: 1px solid var(--line); border-radius: 5px; padding: 8px 10px; background: var(--field); color: var(--text); }
.review-messages { display: grid; gap: 7px; padding: 10px 24px; border-bottom: 1px solid var(--line); }
.review-messages .notice { font-size: 12px; padding: 8px 10px; }
.review-processing { align-items: center; justify-content: space-between; }
.review-body { display: grid; grid-template-columns: minmax(270px, 34%) minmax(0, 1fr); flex: 1; min-height: 0; }
.review-sidebar { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid var(--line); background: #f8fafc; }
.review-list-summary { display: flex; justify-content: space-between; gap: 10px; padding: 13px 16px; color: var(--muted); font-size: 11px; border-bottom: 1px solid var(--line); }
.review-list-summary strong { color: var(--text); font-weight: 600; }
.review-list { list-style: none; padding: 0; margin: 0; overflow-y: auto; flex: 1; min-height: 0; }
.review-list li { margin: 0; }
.review-row { display: grid; width: 100%; gap: 7px; padding: 13px 16px; border: 0; border-bottom: 1px solid var(--line); border-left: 3px solid transparent; color: var(--text); background: transparent; text-align: left; }
.review-row:hover { background: #eef4f8; }
.review-row[aria-current=true] { border-left-color: var(--accent); background: #eaf3f7; }
.review-row[data-required=true][aria-current=true] { border-left-color: var(--error); }
.review-row:focus-visible { outline-offset: -3px; }
.review-row-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 5px 12px; }
.review-row-heading strong { color: var(--accent); font-size: 12px; }
.review-row-heading time { color: var(--muted); font-size: 10px; }
.review-row-text { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; font-size: 12px; line-height: 1.55; }
.review-row-status { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.review-impact { display: inline-flex; align-items: center; gap: 4px; font-size: 10px; font-weight: 600; }
.review-impact.required { color: var(--error); }
.review-impact.advisory, .review-unsaved { color: var(--amber); font-size: 10px; }
.review-unsaved { margin-left: auto; }
.review-list-empty { padding: 25px 16px; font-size: 12px; color: var(--muted); }
.review-pagination { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 11px 14px; border-top: 1px solid var(--line); color: var(--muted); font-size: 10px; background: var(--panel); }
.review-detail { overflow-y: auto; min-width: 0; padding: 18px 24px; }
.review-detail-heading { display: flex; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; gap: 10px; }
.review-detail-heading h3 { font-size: 19px; font-weight: 650; }
.review-detail-heading p { margin-top: 3px; font-size: 11px; color: var(--muted); }
.review-detail-heading .chip { max-width: 100%; white-space: normal; }
.review-speech-state { padding: 11px 13px; margin-top: 14px; border-left: 3px solid var(--accent); background: #eef6f9; font-size: 12px; }
.review-speech-state.required { border-color: var(--error); background: #fff2f0; }
.review-speech-state strong { display: block; font-size: 12px; margin-bottom: 3px; }
.review-speech-state p { color: var(--muted); line-height: 1.65; }
.review-reasons { display: grid; gap: 0; list-style: none; padding: 0; margin: 12px 0 18px; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
.review-warning-details { margin-top: 14px; }
.review-warning-details > h4 { font-size: 12px; font-weight: 650; }
.review-reasons li { display: flex; align-items: flex-start; gap: 9px; padding: 11px 13px; font-size: 12px; background: #fffaf1; }
.review-reasons li + li { border-top: 1px solid var(--line); }
.review-reasons li.required { background: #fff5f3; }
.review-reasons svg { color: var(--amber); margin-top: 2px; }
.review-reasons .required svg { color: var(--error); }
.review-reasons h4 { font-size: 12px; margin: 0 0 3px; font-weight: 650; }
.review-reasons p { line-height: 1.6; overflow-wrap: anywhere; }
.review-reason-impact { margin-top: 5px; color: var(--text); font-weight: 600; }
.review-reason-action { margin-top: 3px; color: var(--muted); }
.review-source { margin-top: 18px; }
.review-field-heading { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: 5px 12px; margin-bottom: 7px; }
.review-source h4 { font-size: 12px; margin: 0; font-weight: 650; }
.review-source > p { max-height: 72px; overflow-y: auto; padding: 11px 13px; background: var(--field); border: 1px solid var(--line); border-radius: 6px; font-size: 13px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.review-translation { display: grid; gap: 7px; font-size: 12px; font-weight: 650; margin-top: 17px; }
.review-translation textarea { width: 100%; min-height: 124px; resize: vertical; border: 1px solid #a6bdca; border-radius: 6px; padding: 11px 13px; color: var(--text); background: var(--panel); font-size: 14px; font-weight: 400; line-height: 1.7; }
.review-translation textarea:disabled { background: var(--field); opacity: .8; }
.review-editor-meta { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 5px 10px; margin-top: 5px; font-size: 11px; color: var(--muted); }
.review-validation, .review-editor-meta .invalid { color: var(--error); font-size: 12px; line-height: 1.6; }
.review-validation { margin-top: 5px; }
.review-draft-state { padding: 10px 12px; margin-top: 13px; background: #edf7f0; border-left: 3px solid var(--mint); font-size: 12px; line-height: 1.65; }
.review-draft-state.required { background: #fff4f1; border-color: var(--error); }
.review-draft-state strong { display: block; margin-bottom: 2px; }
.review-draft-state p + p { margin-top: 4px; }
.review-editor-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; position: sticky; bottom: 0; padding: 14px 0 8px; background: var(--panel); }
.review-confirm-help { color: var(--muted); font-size: 11px; }
.review-resolved { display: flex; align-items: center; gap: 7px; margin-top: 15px; color: var(--mint); font-size: 12px; }
.review-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; text-align: center; color: var(--muted); }
.review-empty > svg { color: var(--mint); }
.review-empty h3 { font-size: 17px; color: var(--text); }
.review-empty p { max-width: 58ch; font-size: 12px; line-height: 1.7; }
.review-footer { display: flex; align-items: center; justify-content: space-between; gap: 15px; border-top: 1px solid var(--line); padding: 13px 24px; background: #f8fafc; }
.review-footer-copy { display: grid; align-content: center; min-width: 0; height: 42px; overflow-y: auto; scrollbar-width: thin; overflow-wrap: anywhere; }
.review-footer-copy:has(p[role=alert]) { align-content: start; }
.review-footer p { font-size: 11px; color: var(--muted); line-height: 1.6; }
.review-footer .review-feedback { display: flex; align-items: center; gap: 5px; color: var(--accent); }
.review-footer p.review-validation { color: var(--error); }
.review-footer-actions { display: flex; align-items: center; flex: none; gap: 8px; }
@media (max-width: 1050px) {
  .review-backdrop { padding: 12px; }
  .translation-review { height: calc(100dvh - 24px); }
  .review-heading { padding: 15px 17px 12px; }
  .review-controls { padding: 0 17px 12px; }
  .review-body { grid-template-columns: minmax(240px, 36%) minmax(0, 1fr); }
  .review-detail { padding: 16px; }
  .review-footer { align-items: flex-start; padding: 11px 17px; }
  .review-footer-actions { flex-wrap: wrap; justify-content: flex-end; }
}
</style>
