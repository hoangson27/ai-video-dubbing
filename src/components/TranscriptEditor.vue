<script setup lang="ts">
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import ProcessingTime from './ProcessingTime.vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { hasConfirmedManualTake, hasDraftChange, segmentReviewWarnings, sourceDraftChanged, sourceEditBlock, speechQualityReceipt, speechReviewState, textQualitySummary, timestamp } from '../workflow'
import type { Job, Segment, SourceDraft, VoiceGenderOverride } from '../workflow'
import type { OperationFeedback } from '../loading'

const props = defineProps<{
  job: Job | null
  busy: boolean
  ready: boolean
  exportReady?: boolean
  dirty: boolean
  textOptionsDirty?: boolean
  audio: { id: string; url: string } | null
  pausing: boolean
  processing?: boolean
  activeStage?: string
  progressId?: string
  synchronizedFollow?: boolean
  view?: 'source' | 'translation' | 'voice'
  selectedId?: string
  embedded?: boolean
  reviewDetails?: boolean
  operation?: OperationFeedback | null
  previewLoadingId?: string
}>()

const pending = (action: string, target = props.job?.id) => props.operation?.action === action && props.operation.target === target
const loadingEmpty = computed(() => !!props.processing || ['open-project', 'open-existing-project', 'inspect-video', 'import-transcribe'].includes(props.operation?.action ?? ''))

const drafts = defineModel<Record<string, string>>('drafts', { required: true })
const sourceDrafts = defineModel<Record<string, SourceDraft>>('sourceDrafts', { required: true })
const followEnabled = defineModel<boolean>('followEnabled', { default: true })
const page = ref(1)
const pageSize = 30
const showOnlyErrors = ref(false)
const search = ref('')
const selectedCueId = ref(props.selectedId || props.job?.segments[0]?.id)
const cueList = ref<HTMLOListElement | null>(null)
const cueViewport = ref<HTMLElement | null>(null)
const cueInspector = ref<HTMLElement | null>(null)
const followControls = ref<HTMLElement | null>(null)
const followedCueId = ref<string>()
const followStageActive = computed(() => !!props.processing && (
  props.synchronizedFollow
    ? ['source', 'translation', 'voice'].includes(props.view ?? '') && ['translate', 'synthesize'].includes(props.activeStage ?? '')
    : (props.view === 'translation' && props.activeStage === 'translate') || (props.view === 'voice' && props.activeStage === 'synthesize')
))
const following = computed(() => followStageActive.value && followEnabled.value)
let changingFollowFilters = false
let followRequest = 0
const showSource = computed(() => !props.view || props.view === 'source')
const showTranslation = computed(() => !props.view || props.view === 'translation')
const showVoice = computed(() => !props.view || props.view === 'voice')
const segmentNumbers = computed(() => new Map(props.job?.segments.map((segment, index) => [segment.id, index + 1]) ?? []))
const needsReview = (segment: Segment) => segmentReviewWarnings(segment, props.job?.options).length > 0
const errorSegments = computed(() => props.job?.segments.filter(needsReview) ?? [])
function openReview() {
  if (props.reviewDetails) emit('review')
  else showOnlyErrors.value = !showOnlyErrors.value
}
const filteredSegments = computed(() => {
  const segments = showOnlyErrors.value ? errorSegments.value : props.job?.segments ?? []
  const query = search.value.trim().toLocaleLowerCase('vi')
  return query ? segments.filter((segment) => [segmentNumbers.value.get(segment.id), segment.text, drafts.value[segment.id] ?? segment.translation].join(' ').toLocaleLowerCase('vi').includes(query)) : segments
})
const pageCount = computed(() => Math.max(1, Math.ceil(filteredSegments.value.length / pageSize)))
const visibleSegments = computed(() => filteredSegments.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const inspectedSegment = computed(() => {
  const id = following.value && followedCueId.value ? followedCueId.value : selectedCueId.value
  return visibleSegments.value.find((segment) => segment.id === id)
})
const qualityCounts = computed(() => textQualitySummary(props.job))
const inspectedDraft = computed(() => inspectedSegment.value ? drafts.value[inspectedSegment.value.id] : undefined)
const inspectedDirty = computed(() => !!props.textOptionsDirty || !!(inspectedSegment.value && sourceChanged(inspectedSegment.value)))
const inspectedSpeech = computed(() => inspectedSegment.value
  ? speechReviewState(inspectedSegment.value, props.job?.options, inspectedDraft.value, inspectedDirty.value) : null)
const inspectedReasons = computed(() => inspectedSegment.value && speechQualityReceipt(inspectedSegment.value, props.job?.options)
  && !inspectedDirty.value && !hasDraftChange(inspectedDraft.value, inspectedSegment.value.translation)
  ? segmentReviewWarnings(inspectedSegment.value, props.job?.options) : [])
const blockedSpeech = computed(() => !!inspectedSegment.value?.speech_quality && inspectedSpeech.value?.needsFix)
const manualPath = ref('')
watch(() => inspectedSegment.value?.id, () => { manualPath.value = '' })
const manualChoices = computed(() => {
  const segment = inspectedSegment.value
  if (!segment) return []
  const choices = [...(segment.manual_takes ?? [])].reverse().map((take) => ({ path: take.audio_path, text: take.spoken_text || take.translation, current: false }))
  if (!segment.audio_manual || !segment.audio_path) return choices
  const current = choices.find((take) => take.path === segment.audio_path)
  return [{ path: segment.audio_path, text: current?.text, current: true }, ...choices.filter((take) => take.path !== segment.audio_path)]
})
const selectedManualTake = computed(() => manualChoices.value.find((take) => take.path === manualPath.value) ?? manualChoices.value[0])
const confirmedManualTake = computed(() => !!inspectedSegment.value && selectedManualTake.value?.current && hasConfirmedManualTake(inspectedSegment.value))
const invalidManualTake = computed(() => !!selectedManualTake.value?.current && inspectedSegment.value?.manual_take_status === 'invalid')
const manualConfirmationBlocked = computed(() => !!inspectedSegment.value && (inspectedDirty.value || hasDraftChange(inspectedDraft.value, inspectedSegment.value.translation)))
function revealSelection(id?: string) {
  if (!id || !props.job?.segments.some((segment) => segment.id === id)) return
  selectedCueId.value = id
  if (!filteredSegments.value.some((segment) => segment.id === id)) {
    search.value = ''
    showOnlyErrors.value = false
  }
  page.value = Math.floor(filteredSegments.value.findIndex((segment) => segment.id === id) / pageSize) + 1
}
function pauseFollow() {
  if (followStageActive.value) followEnabled.value = false
}
function clearFollowFilters() {
  changingFollowFilters = true
  search.value = ''
  showOnlyErrors.value = false
  changingFollowFilters = false
}
function toggleFollow() {
  if (followEnabled.value) pauseFollow()
  else {
    clearFollowFilters()
    followEnabled.value = true
  }
}
function changePage(delta: number) {
  pauseFollow()
  page.value += delta
}
function pauseOnWheel(event: WheelEvent) {
  if (event.deltaY) pauseFollow()
}
watch([search, showOnlyErrors], () => {
  if (!changingFollowFilters) pauseFollow()
  page.value = 1
  if (cueViewport.value) cueViewport.value.scrollTop = 0
}, { flush: 'sync' })
watch(page, () => { if (cueViewport.value) cueViewport.value.scrollTop = 0 }, { flush: 'sync' })
watch([() => inspectedSegment.value?.id, () => props.view], () => {
  if (cueInspector.value) cueInspector.value.scrollTop = 0
})
watch(() => props.job?.id, () => {
  clearFollowFilters()
  page.value = 1
  if (cueViewport.value) cueViewport.value.scrollTop = 0
  selectedCueId.value = props.job?.segments[0]?.id
  followedCueId.value = undefined
  followEnabled.value = true
}, { flush: 'sync' })
revealSelection(props.selectedId)
watch([() => props.job?.id, () => props.selectedId], async ([jobId, id], [previousJobId, previousId]) => {
  if (id === previousId || id === selectedCueId.value) return
  const initialSelection = !previousId && id === props.job?.segments[0]?.id
  if (jobId === previousJobId && !initialSelection) pauseFollow()
  revealSelection(id)
  if (initialSelection || !id || selectedCueId.value !== id) return
  await nextTick()
  if (props.job?.id === jobId && props.selectedId === id && selectedCueId.value === id) {
    cueList.value?.querySelector?.('[data-selected="true"]')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }
})
watch(() => props.job?.segments[0]?.id, (id) => { if (!selectedCueId.value) selectedCueId.value = id })
watch(pageCount, (count) => { if (page.value > count) page.value = count })
watch([following, () => props.progressId, () => props.job?.id, () => props.activeStage, () => props.view], async ([active, id, jobId]) => {
  const request = ++followRequest
  if (!active || !id) return
  const index = props.job?.segments.findIndex((segment) => segment.id === id) ?? -1
  followedCueId.value = index < 0 ? undefined : id
  if (index < 0) return
  const stage = props.activeStage
  const view = props.view
  clearFollowFilters()
  page.value = Math.floor(index / pageSize) + 1
  await nextTick()
  if (request !== followRequest || !following.value || props.job?.id !== jobId || props.progressId !== id || props.activeStage !== stage || props.view !== view) return
  const viewport = props.embedded ? cueViewport.value : null
  const body = viewport ?? (cueList.value?.closest?.('.column-body') as HTMLElement | null)
  const row = cueList.value?.querySelector?.('[data-followed="true"]') as HTMLElement | null
  if (!body || !row) return
  const bodyBounds = body.getBoundingClientRect()
  const rowBounds = row.getBoundingClientRect()
  const bodyTop = bodyBounds.top + body.clientTop
  const visibleBottom = bodyTop + body.clientHeight
  const visibleTop = viewport ? bodyTop
    : Math.max(bodyTop, Math.min(visibleBottom, followControls.value?.getBoundingClientRect().bottom ?? bodyTop))
  const offset = rowBounds.top < visibleTop ? rowBounds.top - visibleTop : Math.max(0, rowBounds.bottom - visibleBottom)
  const top = Math.max(0, Math.min(body.scrollHeight - body.clientHeight, body.scrollTop + offset))
  if (top === body.scrollTop) return
  if (body.scrollTo) body.scrollTo({ top, behavior: 'auto' })
  else body.scrollTop = top
}, { immediate: true, flush: 'post' })
onBeforeUnmount(() => { followRequest++ })
const sourceChanged = (segment: Segment) => sourceDraftChanged(sourceDrafts.value[segment.id], segment)
const emit = defineEmits<{
  save: [segment: Segment]
  translate: [segment: Segment]
  regenerate: [segment: Segment]
  preview: [segment: Segment]
  export: []
  home: []
  history: []
  audioError: []
  saveSource: [segment: Segment]
  importAudio: [segment: Segment]
  confirmManualTake: [segment: Segment, audioPath: string]
  pause: []
  voiceGender: [segment: Segment, gender: VoiceGenderOverride]
  select: [segment: Segment]
  seek: [segment: Segment]
  review: []
  compare: [segment: Segment]
  openSource: [segment: Segment]
}>()

function selectSegment(segment: Segment) {
  pauseFollow()
  selectedCueId.value = segment.id
  emit('select', segment)
  emit('seek', segment)
}
</script>

<template>
  <div class="cue-editor" :class="{ embedded }">
  <div v-if="!job?.segments.length" class="cue-empty" :aria-busy="loadingEmpty">
    <template v-if="loadingEmpty"><LoadingSpinner :size="28" /><h2 role="status">{{ operation?.label || 'Đang chuẩn bị lời thoại…' }}</h2><p>Kết quả sẽ hiện ở đây khi có dữ liệu.</p></template>
    <template v-else><StudioIcon name="lines" :size="34" /><h2>Chưa có đoạn thoại để chỉnh sửa</h2><p>Mở dự án đã nhận dạng lời thoại hoặc xử lý video mới.</p></template>
    <div v-if="!embedded" class="cue-actions">
      <button class="btn" @click="$emit('history')"><StudioIcon name="clock" :size="16" /> Xem công việc</button>
      <button class="btn primary" @click="$emit('home')">Về bàn dựng <StudioIcon name="arrow" :size="17" /></button>
    </div>
    <slot name="extras" />
  </div>
  <template v-else>
    <ProcessingTime v-if="!embedded" :timing="job.timing" :active="!!processing" />
    <div class="cue-workspace">
    <div class="cue-browser">
      <div v-if="followStageActive" ref="followControls" class="cue-actions cue-follow-controls">
        <button class="btn small" :class="{ primary: followEnabled }" :aria-pressed="followEnabled" aria-label="Theo dõi mới nhất" @click="toggleFollow"><StudioIcon name="activity" :size="15" /> Theo dõi mới nhất</button>
      </div>
      <section class="cue-summary">
        <div>
          <p v-if="!embedded" class="cue-count">{{ job.segments.length }} đoạn thoại</p>
          <p v-if="dirty && !embedded" class="micro warn-text">Lưu các đoạn và tùy chọn đã sửa trước khi xuất lại.</p>
          <p v-else-if="!embedded" class="micro">Sửa lời gốc, mốc thời gian và bản dịch trước khi tạo giọng.</p>
          <label class="cue-search"><input v-model="search" type="search" aria-label="Tìm đoạn thoại" placeholder="Tìm lời gốc, bản dịch hoặc số đoạn" /></label>
          <div class="cue-actions">
            <button class="btn small" :class="{ primary: showOnlyErrors }" :aria-pressed="reviewDetails ? undefined : showOnlyErrors" :aria-haspopup="reviewDetails ? 'dialog' : undefined" @click="openReview"><StudioIcon name="alert" :size="16" /> Cần kiểm tra ({{ errorSegments.length }})</button>
            <button v-if="showOnlyErrors" class="btn small" @click="showOnlyErrors = false">Xem tất cả</button>
          </div>
          <p v-if="showTranslation && job.text_quality_summary" class="micro">Kết quả đã lưu · {{ qualityCounts.ready }} đủ điều kiện tạo giọng · {{ qualityCounts.blocked }} cần sửa · {{ qualityCounts.review }} cần rà soát</p>
          <p v-else-if="errorSegments.length" class="micro cue-review-hint">{{ qualityCounts.blocked ? 'Một số đoạn cần sửa trước khi tạo giọng.' : 'Cảnh báo không chặn xử lý.' }} Chọn đoạn để xem và chỉnh sửa.</p>
        </div>
        <button v-if="!embedded" class="btn primary" :aria-busy="pending('export')" :disabled="busy || !(exportReady ?? ready) || dirty" @click="$emit('export')">
          <LoadingSpinner v-if="pending('export')" :size="18" /><StudioIcon v-else name="download" :size="18" /> {{ pending('export') ? operation?.label : job.output ? 'Xuất lại video' : 'Xuất video' }}
        </button>
        <p v-if="job.output && !embedded" class="output-path"><StudioIcon name="check" :size="17" /> <span>{{ job.output }}</span></p>
      </section>
      <div v-if="!embedded && busy && job.status === 'running'" class="notice warn cue-live"><StudioIcon name="activity" :size="18" /><span>Kết quả đang được lưu theo nhóm. Tạm dừng để chỉnh sửa.</span><button class="btn small" :disabled="pausing" :aria-busy="pausing" @click="$emit('pause')"><template v-if="pausing"><LoadingSpinner :size="15" />Chờ lưu và tạm dừng</template><template v-else>Tạm dừng an toàn</template></button></div>
      <details v-if="job.warnings.length && !embedded" class="cue-warnings">
        <summary><StudioIcon name="alert" :size="18" /> {{ job.warnings.length }} cảnh báo đồng bộ</summary>
        <ul><li v-for="(warning, index) in job.warnings" :key="index">{{ warning }}</li></ul>
      </details>
      <nav class="cue-pagination" aria-label="Phân trang lời thoại">
        <span class="micro">Đoạn {{ filteredSegments.length ? (page - 1) * pageSize + 1 : 0 }}–{{ Math.min(page * pageSize, filteredSegments.length) }} / {{ filteredSegments.length }}</span>
        <div><button class="btn small" :disabled="page <= 1" @click="changePage(-1)">Trước</button><span>{{ page }} / {{ pageCount }}</span><button class="btn small" :disabled="page >= pageCount" @click="changePage(1)">Sau</button></div>
      </nav>
      <div ref="cueViewport" class="cue-list-viewport" @wheel.passive="pauseOnWheel" @pointerdown="pauseFollow" @keydown="pauseFollow">
      <p v-if="showOnlyErrors && !filteredSegments.length" class="notice">Không có đoạn dịch cần kiểm tra. Chọn Xem tất cả để tiếp tục chỉnh sửa.</p>
      <p v-if="search && !filteredSegments.length" class="notice">Không tìm thấy đoạn phù hợp. Thử lời gốc, bản dịch hoặc số đoạn.</p>
      <ol ref="cueList" class="cue-list" aria-label="Danh sách đoạn thoại">
        <li v-for="segment in visibleSegments" :key="segment.id" class="cue-row" :data-selected="selectedCueId === segment.id" :data-followed="following && followedCueId === segment.id" :value="segmentNumbers.get(segment.id)">
          <button class="cue-select" :data-cue-id="segment.id" :aria-pressed="selectedCueId === segment.id" :aria-label="'Chọn đoạn ' + segmentNumbers.get(segment.id)" @click="selectSegment(segment)">
            <span class="cue-row-heading"><span class="cue">{{ String(segmentNumbers.get(segment.id)).padStart(2, '0') }}</span><time>{{ timestamp(segment.start) }}–{{ timestamp(segment.end) }}</time><span v-if="following && followedCueId === segment.id" class="cue-following">Đang theo dõi</span><span v-if="sourceChanged(segment) || hasDraftChange(drafts[segment.id], segment.translation)" class="cue-draft">Chưa lưu</span></span>
            <span v-if="embedded || view !== 'voice'" class="cue-original">{{ segment.text || 'Chưa có lời gốc' }}</span>
            <span v-if="embedded || view !== 'source'" class="cue-preview">{{ drafts[segment.id] || segment.translation || 'Chưa có bản dịch' }}</span>
            <span v-if="!embedded && view === 'voice'" class="cue-audio-state">{{ segment.audio_path ? 'Đã có giọng đọc' : 'Chưa tạo giọng' }}</span>
          </button>
          <p v-if="needsReview(segment)" class="cue-review-badge"><StudioIcon name="alert" :size="12" /> Cần xem lại</p>
        </li>
      </ol>
      </div>
      <nav v-if="pageCount > 1 && !embedded" class="cue-pagination" aria-label="Trang tiếp theo của lời thoại">
        <span class="micro">Trang {{ page }} / {{ pageCount }}</span><div><button class="btn small" :disabled="page <= 1" @click="changePage(-1)">Trang trước</button><button class="btn small" :disabled="page >= pageCount" @click="changePage(1)">Trang sau</button></div>
      </nav>
    </div>
    <section ref="cueInspector" class="cue-inspector" aria-label="Chi tiết đoạn thoại" @wheel.passive="pauseOnWheel">
      <template v-if="inspectedSegment">
        <header class="cue-inspector-header">
          <div>
            <h3>Đoạn {{ segmentNumbers.get(inspectedSegment.id) }}</h3>
            <p class="micro">{{ timestamp(inspectedSegment.start) }}–{{ timestamp(inspectedSegment.end) }}</p>
          </div>
          <div v-if="embedded" class="cue-actions">
            <button type="button" class="btn small" aria-haspopup="dialog" @click="$emit('compare', inspectedSegment)"><StudioIcon name="activity" :size="15" /> So sánh đoạn</button>
            <button type="button" class="btn small" @click="$emit('openSource', inspectedSegment)"><StudioIcon name="film" :size="15" /> Xem video tại đoạn này</button>
          </div>
        </header>
        <div v-if="showTranslation && !showSource" class="cue-context"><strong>Lời gốc</strong><p>{{ inspectedSegment.text || 'Chưa có lời gốc' }}</p></div>
        <div v-if="showVoice && !showTranslation" class="cue-context"><strong>Bản dịch</strong><p>{{ drafts[inspectedSegment.id] || inspectedSegment.translation || 'Chưa có bản dịch' }}</p></div>
        <p v-if="showVoice && embedded" class="micro cue-audio-state">{{ inspectedSegment.audio_path ? 'Đã có giọng đọc' : 'Chưa tạo giọng' }}</p>
        <div class="cue-form">
          <label v-if="showVoice && job.options.voice_mode === 'gender'">Giọng nguồn của đoạn
            <select :value="inspectedSegment.voice_gender_override || 'auto'" :aria-busy="pending('set-segment-voice', inspectedSegment.id)" :disabled="busy || job.legacy || sourceChanged(inspectedSegment)" @change="$emit('voiceGender', inspectedSegment, ($event.target as HTMLSelectElement).value as VoiceGenderOverride)"><option value="auto">Tự động</option><option value="male">Giọng nam</option><option value="female">Giọng nữ</option><option value="unknown">Dùng giọng dự phòng</option></select>
            <span v-if="pending('set-segment-voice', inspectedSegment.id)" class="micro cue-command-status" role="status"><LoadingSpinner :size="13" />{{ operation?.label }}</span>
            <span class="micro">Ước lượng: {{ inspectedSegment.voice_gender === 'male' ? 'giọng nam' : inspectedSegment.voice_gender === 'female' ? 'giọng nữ' : 'chưa xác định' }}<template v-if="inspectedSegment.voice_gender_confidence !== undefined"> · {{ Math.round(inspectedSegment.voice_gender_confidence * 100) }}%</template><template v-if="inspectedSegment.voice_used"> · Giọng đã tạo: {{ inspectedSegment.voice_used }}</template></span>
          </label>
          <div v-if="showSource && sourceDrafts[inspectedSegment.id]" class="cue-source-fields">
            <label>Lời gốc<textarea v-model="sourceDrafts[inspectedSegment.id]!.text" :disabled="busy" maxlength="10000" rows="3" /></label>
            <div class="cue-timing"><label>Bắt đầu (giây)<input v-model.number="sourceDrafts[inspectedSegment.id]!.start" :disabled="busy" type="number" min="0" step="0.001" /></label><label>Kết thúc (giây)<input v-model.number="sourceDrafts[inspectedSegment.id]!.end" :disabled="busy" type="number" min="0" step="0.001" /></label></div>
            <p v-if="sourceChanged(inspectedSegment) && sourceEditBlock(sourceDrafts[inspectedSegment.id]!, job.metadata?.duration)" class="micro warn-text">{{ sourceEditBlock(sourceDrafts[inspectedSegment.id]!, job.metadata?.duration) }}</p>
            <button class="btn small" :aria-busy="pending('save-source', inspectedSegment.id)" :disabled="busy || !sourceChanged(inspectedSegment) || !!sourceEditBlock(sourceDrafts[inspectedSegment.id]!, job.metadata?.duration)" @click="$emit('saveSource', inspectedSegment)"><LoadingSpinner v-if="pending('save-source', inspectedSegment.id)" :size="15" /><StudioIcon v-else name="check" :size="15" /> {{ pending('save-source', inspectedSegment.id) ? operation?.label : 'Lưu lời gốc và thời gian' }}</button>
          </div>
          <section v-if="showSource && inspectedSegment.asr_metadata?.boundary_alternatives?.length" class="cue-context" aria-label="Đối chiếu ranh giới nhận dạng">
            <h4>Đối chiếu ranh giới nhận dạng</h4>
            <p class="micro">Lời gốc đã lưu · {{ timestamp(inspectedSegment.start) }}–{{ timestamp(inspectedSegment.end) }}</p>
            <p>{{ inspectedSegment.text }}</p>
            <div v-for="(alternative, index) in inspectedSegment.asr_metadata.boundary_alternatives" :key="index">
              <p class="micro">Khối {{ alternative.chunk + 1 }} · {{ timestamp(alternative.start) }}–{{ timestamp(alternative.end) }}</p>
              <p>{{ alternative.text }}</p>
              <button v-if="embedded" class="text-button" type="button" @click="$emit('openSource', { ...inspectedSegment, ...alternative })">Nghe lại tại mốc này</button>
            </div>
          </section>
          <label v-if="showTranslation">Bản dịch tiếng Việt
            <textarea v-model="drafts[inspectedSegment.id]" :disabled="busy" maxlength="2000" rows="3" />
          </label>
          <p v-if="showVoice && inspectedSegment.audio_path && typeof inspectedSegment.spoken_text === 'string'" class="micro cue-spoken"><strong>Nội dung đã tạo giọng:</strong> {{ inspectedSegment.spoken_text }}</p>
          <section v-if="showVoice && selectedManualTake" class="cue-context" aria-label="Bản thu thủ công">
            <strong>{{ confirmedManualTake ? (manualConfirmationBlocked ? 'Bản thu xác nhận cho nội dung đã lưu' : 'Bản thu đã xác nhận') : invalidManualTake ? 'Bản thu cần kiểm tra' : 'Bản thu cần xác nhận lại' }}</strong>
            <label v-if="manualChoices.length > 1">Bản thu đã nhập
              <select :value="selectedManualTake.path" :disabled="busy || previewLoadingId === inspectedSegment.id" @change="manualPath = ($event.target as HTMLSelectElement).value">
                <option v-for="(take, index) in manualChoices" :key="take.path" :value="take.path">{{ take.current ? 'Bản đang dùng' : `Bản lưu ${index + 1}` }}</option>
              </select>
            </label>
            <p v-if="selectedManualTake.text"><strong>Nội dung đối chiếu</strong> · {{ selectedManualTake.text }}</p>
            <p v-if="manualConfirmationBlocked" class="micro">Lưu các thay đổi của đoạn và tùy chọn văn bản trước khi xác nhận bản thu.</p>
            <p v-else-if="invalidManualTake" class="micro">Chọn một bản lưu khác hoặc nhập WAV mới nếu bản hiện tại không phát được.</p>
            <p v-else-if="!confirmedManualTake" class="micro">Nghe và đối chiếu bản thu với bản dịch đã lưu.</p>
            <div class="cue-actions">
              <button class="btn small" type="button" :aria-busy="previewLoadingId === inspectedSegment.id" :disabled="previewLoadingId === inspectedSegment.id" @click="$emit('preview', { ...inspectedSegment, audio_path: selectedManualTake.path })"><LoadingSpinner v-if="previewLoadingId === inspectedSegment.id" :size="15" />{{ previewLoadingId === inspectedSegment.id ? 'Đang mở bản thu…' : 'Nghe bản thu' }}</button>
              <button v-if="!confirmedManualTake && !job.legacy" class="btn small" type="button" :aria-busy="pending('confirm-manual-take', inspectedSegment.id)" :disabled="busy || manualConfirmationBlocked" @click="$emit('confirmManualTake', inspectedSegment, selectedManualTake.path)"><LoadingSpinner v-if="pending('confirm-manual-take', inspectedSegment.id)" :size="15" />{{ pending('confirm-manual-take', inspectedSegment.id) ? operation?.label : 'Xác nhận lại bản thu' }}</button>
            </div>
          </section>
          <template v-if="(showTranslation || showVoice) && (inspectedSegment.speech_quality || textOptionsDirty)">
            <p class="micro" :class="{ 'warn-text': inspectedSpeech?.needsFix }" :title="inspectedSpeech?.detail">{{ inspectedSpeech?.label }}</p>
            <div v-if="inspectedSpeech?.spokenText !== undefined" class="cue-context"><strong>Lời đọc dự kiến</strong><p>{{ inspectedSpeech.spokenText || 'Không có lời đọc' }}</p></div>
          </template>
        <div class="cue-actions">
          <button v-if="showTranslation" class="btn small" :aria-busy="pending('save-translation', inspectedSegment.id)" :disabled="busy || !hasDraftChange(drafts[inspectedSegment.id], inspectedSegment.translation) || !drafts[inspectedSegment.id]?.trim()" @click="$emit('save', inspectedSegment)">
            <LoadingSpinner v-if="pending('save-translation', inspectedSegment.id)" :size="15" /><StudioIcon v-else name="check" :size="15" /> {{ pending('save-translation', inspectedSegment.id) ? operation?.label : 'Lưu đoạn' }}
          </button>
          <button v-if="showTranslation" class="btn small" :aria-busy="pending('translate-segment', inspectedSegment.id)" :disabled="busy || !ready || sourceChanged(inspectedSegment) || hasDraftChange(drafts[inspectedSegment.id], inspectedSegment.translation)" @click="$emit('translate', inspectedSegment)">
            <LoadingSpinner v-if="pending('translate-segment', inspectedSegment.id)" :size="15" /><StudioIcon v-else name="refresh" :size="15" /> {{ pending('translate-segment', inspectedSegment.id) ? operation?.label : 'Dịch lại' }}
          </button>
          <button v-if="showVoice" class="btn small" :aria-busy="pending('regenerate-segment', inspectedSegment.id)" :disabled="busy || !ready || inspectedDirty || blockedSpeech || !drafts[inspectedSegment.id]?.trim()" @click="$emit('regenerate', inspectedSegment)">
            <LoadingSpinner v-if="pending('regenerate-segment', inspectedSegment.id)" :size="16" /><StudioIcon v-else name="wave" :size="16" /> {{ pending('regenerate-segment', inspectedSegment.id) ? operation?.label : hasDraftChange(drafts[inspectedSegment.id], inspectedSegment.translation) ? 'Lưu và tạo giọng' : 'Tạo lại giọng' }}
          </button>
          <button v-if="showVoice && inspectedSegment.audio_path && !inspectedSegment.audio_manual" class="btn small" :aria-busy="previewLoadingId === inspectedSegment.id" :disabled="hasDraftChange(drafts[inspectedSegment.id], inspectedSegment.translation) || previewLoadingId === inspectedSegment.id" @click="$emit('preview', inspectedSegment)">
            <LoadingSpinner v-if="previewLoadingId === inspectedSegment.id" :size="16" /><StudioIcon v-else name="volume" :size="16" /> {{ previewLoadingId === inspectedSegment.id ? 'Đang mở âm thanh…' : 'Nghe đoạn' }}
          </button>
          <button v-if="showVoice" class="btn small" :aria-busy="pending('import-synthesize', inspectedSegment.id)" :disabled="busy || sourceChanged(inspectedSegment) || hasDraftChange(drafts[inspectedSegment.id], inspectedSegment.translation) || !inspectedSegment.translation?.trim() || job.legacy" @click="$emit('importAudio', inspectedSegment)"><LoadingSpinner v-if="pending('import-synthesize', inspectedSegment.id)" :size="16" /><StudioIcon v-else name="folder" :size="16" /> {{ pending('import-synthesize', inspectedSegment.id) ? operation?.label : 'Nhập WAV cho đoạn' }}</button>
        </div>
        <audio v-if="showVoice && audio?.id === inspectedSegment.id" :key="audio.url" :src="audio.url" controls autoplay
          :aria-label="'Âm thanh đoạn ' + segmentNumbers.get(inspectedSegment.id)" @error="$emit('audioError')" />
        </div>
          <template v-if="inspectedSegment.speech_quality">
            <p v-for="reason in inspectedReasons" :key="reason.code + reason.impact + reason.detail" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ reason.detail }}</p>
          </template>
          <template v-else>
            <p v-if="inspectedSegment.asr_warning" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ inspectedSegment.asr_warning }}</p>
            <p v-if="inspectedSegment.duration_warning" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ inspectedSegment.duration_warning }}</p>
            <p v-if="inspectedSegment.warning" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ inspectedSegment.warning }}</p>
            <p v-if="inspectedSegment.translation_error" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ inspectedSegment.translation_error }}</p>
            <p v-if="typeof inspectedSegment.translation === 'string' && (inspectedSegment.translation_stale || (inspectedSegment.translation_needs_review && !inspectedSegment.translation_error))" class="notice warn cue-advisory"><StudioIcon name="alert" :size="17" /> {{ inspectedSegment.translation_stale ? 'Lời gốc đã thay đổi. Cập nhật bản dịch đoạn này trước khi tạo giọng.' : 'Lời gốc hoặc ngữ cảnh đã thay đổi. Rà soát bản dịch đoạn này.' }}</p>
          </template>
      </template>
      <p v-else class="micro">Chọn một đoạn trong danh sách để xem hoặc chỉnh sửa.</p>
      <slot name="extras" />
    </section>
    </div>
  </template>
  </div>
</template>

<style scoped>
.cue-editor { min-width: 0; color: var(--text); }
.cue-workspace { display: grid; grid-template-columns: minmax(205px, min(34%, 360px)) minmax(0, 1fr); gap: 18px; align-items: start; }
.cue-browser { min-width: 0; }
.cue-inspector { position: sticky; top: 0; min-width: 0; max-height: 100cqh; overflow: auto; scrollbar-width: thin; display: grid; gap: 12px; padding: 16px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); }
.cue-editor.embedded, .embedded .cue-workspace { height: 100%; min-height: 0; }
.embedded .cue-workspace { align-items: stretch; }
.embedded :is(.cue-browser, .cue-inspector) { min-height: 0; }
.embedded .cue-browser { display: flex; flex-direction: column; }
.embedded .cue-browser > :not(.cue-list-viewport) { flex: none; }
.embedded .cue-list-viewport { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-gutter: stable; padding: 2px; }
.embedded .cue-inspector { position: static; align-content: start; scrollbar-gutter: stable; overscroll-behavior: contain; }
.embedded .cue-follow-controls { position: static; padding: 0 0 8px; }
.embedded .cue-empty { max-height: 100%; overflow: auto; }
.cue-inspector-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.cue-inspector-header h3 { margin: 0; font-size: 17px; font-weight: 650; }
.cue-inspector-header .micro { margin: 2px 0 0; }
.cue-context { display: grid; gap: 5px; color: var(--muted); padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--field); }
.cue-context p { color: var(--text); white-space: pre-wrap; overflow-wrap: anywhere; }
.cue-summary { display: grid; gap: 12px; padding-bottom: 4px; }
.cue-summary > div { min-width: 0; }
.cue-count { margin: 0 0 6px; font-weight: 650; }
.cue-editor .micro { color: var(--muted); font-size: 12px; line-height: 1.5; margin: 6px 0; }
.cue-editor .warn-text { color: var(--amber); }
.cue-search { display: block; margin: 0 0 8px; }
.cue-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.cue-follow-controls { position: sticky; top: -14px; z-index: 2; padding: 14px 0 8px; background: var(--panel); }
.cue-editor .btn { justify-content: center; }
.cue-editor .btn.small { min-height: 30px; font-size: 12px; padding: 5px 8px; }
.cue-pagination { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; padding: 10px 0; font-size: 11px; color: var(--muted); }
.cue-pagination > div { display: flex; align-items: center; gap: 7px; }
.cue-list { list-style: none; padding: 0; margin: 0; display: grid; gap: 7px; }
.cue-row { border: 1px solid var(--line); border-radius: 8px; background: var(--panel); overflow: hidden; min-width: 0; }
.cue-row[data-selected="true"] { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
.cue-row[data-followed="true"] { border-color: var(--accent); }
.cue-select { display: grid; gap: 3px; width: 100%; padding: 8px 10px; border: 0; border-radius: 0; background: transparent; color: var(--text); text-align: left; cursor: pointer; font: inherit; }
.cue-select:hover { background: var(--field); }
.cue-select:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; }
.cue-row-heading { display: flex; align-items: center; gap: 7px; color: var(--muted); font-size: 10px; }
.cue { color: var(--accent); font-weight: 700; font-size: 11px; min-width: 20px; }
.cue-draft { margin-left: auto; color: var(--amber); font-size: 10px; }
.cue-following { color: var(--accent); font-size: 10px; }
.cue-original, .cue-preview { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; font-size: 12px; line-height: 1.55; }
.cue-original { color: var(--muted); }
.cue-preview { color: var(--text); }
.cue-audio-state { font-size: 11px; color: var(--muted); }
.cue-review-badge { display: inline-flex; align-items: center; gap: 4px; margin: 0 10px 9px; padding: 2px 6px; border-radius: 4px; background: var(--field); color: var(--amber); font-size: 10px; line-height: 1.5; }
.cue-form { display: grid; gap: 12px; }
.cue-form label { display: grid; gap: 6px; margin: 0; color: var(--text); font-size: 13px; }
.cue-form textarea, .cue-form input, .cue-form select { min-width: 0; width: 100%; border: 1px solid var(--line); border-radius: 6px; padding: 9px; background: var(--panel); color: var(--text); font: inherit; line-height: 1.5; box-sizing: border-box; }
.cue-form textarea { resize: vertical; min-height: 102px; }
.cue-form :is(textarea, input, select):disabled { opacity: .65; cursor: not-allowed; }
.cue-source-fields { display: grid; gap: 9px; }
.cue-command-status { display: inline-flex; align-items: center; gap: 5px; }
.cue-timing { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.cue-form audio { width: 100%; height: 34px; }
.cue-editor .notice { display: flex; gap: 6px; align-items: flex-start; font-size: 11px; line-height: 1.5; padding: 9px; margin: 0 0 8px; border-radius: 6px; }
.cue-editor .notice > svg { flex-shrink: 0; }
.cue-editor .cue-advisory { margin: 0; }
.cue-live { flex-wrap: wrap; }
.cue-warnings { margin: 10px 0; font-size: 12px; color: var(--muted); }
.cue-warnings summary { cursor: pointer; }
.cue-empty { display: grid; justify-items: center; gap: 12px; padding: 24px 10px; text-align: center; color: var(--muted); }
.cue-empty h2 { margin: 0; color: var(--text); font-size: 15px; }
.cue-empty p { margin: 0; font-size: 12px; line-height: 1.6; }
@media (max-height: 700px) {
  .cue-inspector { gap: 8px; padding: 12px; }
  .cue-form { gap: 8px; }
  .cue-form textarea { min-height: 72px; }
  .cue-review-hint { display: none; }
}
@media (max-width: 700px) {
  .cue-workspace { grid-template-columns: minmax(150px, 38%) minmax(0, 1fr); gap: 10px; }
  .cue-inspector { padding: 12px; }
}
@media (max-width: 470px) {
  .cue-workspace { grid-template-columns: minmax(0, 1fr); }
  .cue-inspector { grid-row: 1; position: static; }
}
</style>
