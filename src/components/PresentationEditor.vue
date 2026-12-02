<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import { presentationValidation, subtitleFonts } from '../presentation'
import type { AlignmentPreview, Presentation } from '../presentation'
import type { OperationFeedback } from '../loading'

const props = defineProps<{
  busy: boolean; dirty: boolean; previewBlock: string; duration: number
  beforePreviewBlock?: string; warningStart?: number
  media: { url: string; alignment?: AlignmentPreview } | null; rendering?: boolean; cancelling: boolean
  mediaStale?: boolean
  compact?: boolean
  projectId?: string
  operation?: OperationFeedback | null
}>()
const saving = computed(() => props.operation?.action === 'save-presentation' && props.operation.target === props.projectId)
const renderingBefore = computed(() => !!props.rendering && props.operation?.action === 'preview-before-alignment')
const renderingCurrent = computed(() => !!props.rendering && !renderingBefore.value)
const hasComparison = computed(() => props.beforePreviewBlock !== undefined)
const playingLabel = computed(() => props.media?.alignment === 'before' ? 'Bản trước điều chỉnh' : 'Bản sau điều chỉnh')
const previewPlayer = ref<HTMLVideoElement | null>(null)
watch(() => props.rendering, (rendering) => { if (rendering) previewPlayer.value?.pause() })
const value = defineModel<Presentation>({ required: true })
const start = defineModel<number>('start', { required: true })
const validation = computed(() => presentationValidation(value.value))
const volumes = [
  { id: 'original', key: 'original_volume', label: 'Âm thanh gốc' },
  { id: 'dubbed', key: 'dubbed_volume', label: 'Giọng lồng tiếng' },
] as const
defineEmits<{ save: []; preview: [alignment?: AlignmentPreview]; cancel: []; mediaError: [] }>()
</script>

<template>
  <section class="panel presentation-panel" :class="{ 'presentation-compact': compact }" aria-labelledby="presentation-heading">
    <div class="panel-title presentation-heading">
      <div><h2 id="presentation-heading"><StudioIcon name="volume" /> Âm lượng và phụ đề</h2><p class="micro">Lưu riêng cho dự án. Xem thử cả hình và âm thanh trước khi xuất.</p></div>
      <span class="chip" :class="dirty ? 'warn' : 'good'">{{ dirty ? 'Chưa lưu' : 'Đã lưu' }}</span>
    </div>
    <div class="preview-controls">
      <label>Bắt đầu xem thử (giây)
        <input v-model.number="start" type="number" min="0" :max="Math.max(0, duration - 0.001)" step="0.1" :disabled="busy" />
      </label>
      <button v-if="warningStart !== undefined" class="text-button" type="button" :disabled="busy" @click="start = warningStart">Đến cảnh báo đầu tiên</button>
      <div class="preview-buttons">
        <button v-if="hasComparison" class="btn" type="button" :aria-busy="renderingBefore" :disabled="busy || !!beforePreviewBlock || !!validation" @click="$emit('preview', 'before')">
          <LoadingSpinner v-if="renderingBefore" :size="17" />{{ renderingBefore ? 'Đang tạo bản xem thử…' : 'Xem trước điều chỉnh' }}
        </button>
        <button class="btn" type="button" data-action="preview" :aria-busy="renderingCurrent" :disabled="busy || !!previewBlock || !!validation" @click="$emit('preview')">
          <LoadingSpinner v-if="renderingCurrent" :size="17" /><StudioIcon v-else-if="!hasComparison" name="play" :size="17" /> {{ renderingCurrent ? 'Đang tạo bản xem thử…' : hasComparison ? 'Xem sau điều chỉnh' : 'Xem thử 10 giây' }}
        </button>
      </div>
      <button v-if="rendering" class="btn danger" type="button" :disabled="cancelling" :aria-busy="cancelling" @click="$emit('cancel')"><LoadingSpinner v-if="cancelling" :size="15" />{{ cancelling ? 'Đang hủy…' : 'Hủy xem thử' }}</button>
      <p v-if="beforePreviewBlock || previewBlock" class="micro">{{ beforePreviewBlock || previewBlock }}</p>
      <div v-if="media" class="presentation-preview">
        <p class="micro" :class="{ 'warn-text': mediaStale }" role="status">{{ mediaStale ? 'Bản xem thử cũ · Bấm xem thử để cập nhật.' : hasComparison ? playingLabel : 'Bản xem thử' }}</p>
        <video ref="previewPlayer" :key="media.url" class="result-video" :src="media.url" controls :aria-label="hasComparison ? playingLabel : 'Xem thử âm lượng và phụ đề'" @error="$emit('mediaError')" />
      </div>
    </div>
    <fieldset :disabled="busy" class="form-grid presentation-fields">
      <div class="volume-fields">
        <div v-for="volume in volumes" :key="volume.id" class="form-grid">
          <label :for="volume.id + '-range'">{{ volume.label }}</label>
          <div class="volume-row">
            <input :id="volume.id + '-range'" v-model.number="value.audio[volume.key]" type="range" min="0" max="100" step="1" :aria-label="volume.label" />
            <input :id="volume.id + '-number'" v-model.number="value.audio[volume.key]" type="number" min="0" max="100" step="1" :aria-label="volume.label + ' (%)'" /><span>%</span>
          </div>
        </div>
      </div>
      <label class="checkbox-field"><input v-model="value.subtitles.enabled" type="checkbox" /><span>Hiển thị phụ đề tiếng Việt trong video xuất</span></label>
      <details class="subtitle-style" :open="!compact"><summary>Kiểu chữ và vị trí phụ đề</summary><div class="subtitle-fields">
        <label>Kiểu chữ<select v-model="value.subtitles.font_family"><option v-for="font in subtitleFonts" :key="font" :value="font">{{ font }}</option></select></label>
        <label>Cỡ chữ<input v-model.number="value.subtitles.font_size" type="number" min="12" max="120" step="1" /></label>
        <label>Màu chữ<input v-model="value.subtitles.color" type="color" /></label>
        <label>Màu viền<input v-model="value.subtitles.outline_color" type="color" /></label>
        <label>Độ dày viền<input v-model.number="value.subtitles.outline" type="number" min="0" max="8" step="0.5" /></label>
        <label>Bóng chữ<input v-model.number="value.subtitles.shadow" type="number" min="0" max="8" step="0.5" /></label>
        <label>Vị trí<select v-model="value.subtitles.position"><option value="bottom">Dưới</option><option value="middle">Giữa</option><option value="top">Trên</option></select></label>
        <label>Lề trên / dưới<input v-model.number="value.subtitles.margin_v" type="number" min="0" max="300" step="1" /></label>
      </div>
      <div class="panel-actions"><label class="checkbox-field"><input v-model="value.subtitles.bold" type="checkbox" /><span>In đậm</span></label><label class="checkbox-field"><input v-model="value.subtitles.italic" type="checkbox" /><span>In nghiêng</span></label></div>
      <p class="micro">Cỡ chữ và lề theo khung 1920 × 1080, tự co giãn theo kích thước video.</p>
      </details>
    </fieldset>
    <p v-if="validation" class="micro warn-text" role="alert">{{ validation }}</p>
    <div class="presentation-actions">
      <button class="btn primary" type="button" data-action="save" :aria-busy="saving" :disabled="busy || !dirty || !!validation" @click="$emit('save')"><LoadingSpinner v-if="saving" :size="17" /><StudioIcon v-else name="check" :size="17" /> {{ saving ? operation?.label : 'Lưu âm lượng và phụ đề' }}</button>
    </div>
  </section>
</template>

<style scoped>
.presentation-panel { margin-bottom: 22px; }
.presentation-heading { display: flex; justify-content: space-between; align-items: start; gap: 16px; }
.presentation-heading h2 { display: flex; align-items: center; gap: 8px; }
.volume-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 26px; }
.volume-row { display: flex; align-items: center; gap: 10px; }
.volume-row input[type=range] { flex: 1; min-width: 0; }
.volume-row input[type=number] { flex: 0 0 80px; max-width: 80px; margin-top: 0; }
.subtitle-fields { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.subtitle-fields input[type=color] { width: 100%; height: 42px; padding: 4px; }
.presentation-actions { margin-top: 14px; }
.preview-controls { display: grid; gap: 8px; padding: 0 0 14px; margin-bottom: 14px; border-bottom: 1px solid var(--line); }
.preview-controls > .text-button { justify-self: start; }
.preview-buttons { display: flex; flex-wrap: wrap; gap: 8px; }
.subtitle-style summary { color: var(--muted); font-size: 12px; font-weight: 600; }
.subtitle-style .subtitle-fields { margin-top: 12px; }
.presentation-compact { padding: 0; border: 0; border-radius: 0; margin: 0 0 16px; background: transparent; }
.presentation-compact .presentation-heading { gap: 8px; align-items: center; }
.presentation-compact .presentation-heading h2 { font-size: 13px; }
.presentation-compact .presentation-heading p { display: none; }
.presentation-compact .volume-fields { grid-template-columns: minmax(0, 1fr); gap: 12px; }
.presentation-compact .volume-row input[type=number] { flex-basis: 56px; max-width: 56px; padding: 5px 7px; }
.presentation-compact .subtitle-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.presentation-compact .presentation-actions { display: grid; }
.presentation-compact .preview-buttons .btn { flex: 1 1 125px; }
.presentation-compact .micro { font-size: 11px; }
@media (max-width: 850px) { .subtitle-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 550px) { .volume-fields, .subtitle-fields { grid-template-columns: minmax(0, 1fr); } .presentation-heading { flex-wrap: wrap; } }
</style>
