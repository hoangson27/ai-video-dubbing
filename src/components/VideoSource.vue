<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import type { OperationFeedback } from '../loading'
import { timestamp } from '../workflow'
import type { Metadata } from '../workflow'

const props = defineProps<{
  filename: string
  metadata: Metadata | null
  videoUrl: string
  videoError: boolean
  usingProxy: boolean
  busy: boolean
  probing: boolean
  compact?: boolean
  operation?: OperationFeedback | null
  mediaLoading?: boolean
  seekRequest?: { time: number; nonce: number } | null
}>()
const emit = defineEmits<{ pick: []; failed: []; proxy: []; rememberPosition: [url: string, time: number] }>()

const video = ref<HTMLVideoElement | null>(null)
const pendingSeek = ref<number | null>(null)
const seekNotice = ref('')
const buffering = ref(!!props.videoUrl && !props.videoError)
const pending = (action: string) => props.busy && props.operation?.action === action
const importing = computed(() => pending('inspect-video'))
const preparing = computed(() => props.probing || props.mediaLoading || importing.value || pending('prepare-proxy'))
const loading = computed(() => !!preparing.value || (!!props.videoUrl && !props.videoError && buffering.value))
const loadingLabel = computed(() => {
  if (importing.value) return props.operation?.label || 'Đang chuẩn bị video…'
  if (pending('prepare-proxy')) return 'Đang tạo bản xem trước…'
  return props.probing ? 'Đang đọc thông tin video…' : 'Đang tải video…'
})
const importElapsed = ref(0)
watch(importing, (active, _previous, onCleanup) => {
  importElapsed.value = 0
  if (!active) return
  const started = Date.now()
  const timer = window.setInterval(() => {
    importElapsed.value = Math.floor((Date.now() - started) / 1000)
  }, 1000)
  onCleanup(() => window.clearInterval(timer))
}, { immediate: true })
function videoReady() { buffering.value = false; applyPendingSeek() }
function videoFailed() { buffering.value = false; emit('failed') }
onMounted(applyPendingSeek)
onBeforeUnmount(() => {
  const player = video.value
  if (pendingSeek.value === null && !seekNotice.value && player && !props.videoError && player.readyState >= 1 && Number.isFinite(player.currentTime)) {
    emit('rememberPosition', props.videoUrl, player.currentTime)
  }
})
watch(() => props.videoUrl, (url) => { buffering.value = !!url && !props.videoError }, { flush: 'sync' })
watch(() => props.videoError, (failed) => { if (failed) buffering.value = false }, { flush: 'sync' })

function applyPendingSeek() {
  const target = pendingSeek.value
  if (target === null) return
  if (props.usingProxy && target >= 90) {
    seekNotice.value = 'Bản xem trước chỉ có 90 giây đầu. Đoạn đã chọn nằm ngoài bản xem trước này.'
    pendingSeek.value = null
    return
  }
  const player = video.value
  if (!player || player.readyState < 1 || !Number.isFinite(player.duration) || player.duration <= 0) return
  pendingSeek.value = null
  if (target > player.duration) {
    seekNotice.value = 'Mốc đã chọn nằm ngoài thời lượng video đang xem.'
    return
  }
  try {
    player.currentTime = target
    seekNotice.value = ''
  } catch {
    seekNotice.value = 'Chưa thể chuyển đến mốc đã chọn. Bấm lại mốc thời gian để thử lại.'
  }
}

watch(() => props.filename, () => { pendingSeek.value = null; seekNotice.value = '' }, { flush: 'sync' })
watch(() => props.seekRequest, (request) => {
  pendingSeek.value = null
  seekNotice.value = ''
  if (!request) return
  if (!Number.isFinite(request.time) || request.time < 0) {
    seekNotice.value = 'Mốc thời gian đã chọn không hợp lệ.'
    return
  }
  pendingSeek.value = request.time
  applyPendingSeek()
}, { immediate: true, flush: 'post' })
watch([() => props.videoUrl, () => props.usingProxy], async () => {
  await nextTick()
  applyPendingSeek()
}, { flush: 'post' })

function size(bytes: number) {
  return new Intl.NumberFormat('vi', { maximumFractionDigits: 1 }).format(bytes / 1024 ** 2) + ' MB'
}
</script>

<template>
  <section class="panel source-panel" :class="{ compact }" aria-labelledby="source-heading">
    <div class="panel-title flex items-center justify-between gap-3">
      <h2 id="source-heading"><StudioIcon name="film" /> Video nguồn</h2>
      <button v-if="filename" type="button" class="btn small" :disabled="busy" :aria-busy="pending('choose-video')" @click="$emit('pick')">
        <LoadingSpinner v-if="pending('choose-video')" /><StudioIcon v-else name="folder" :size="16" /> {{ pending('choose-video') ? 'Đang chọn video…' : 'Đổi video' }}
      </button>
    </div>
    <div v-if="filename" class="source-file">
      <StudioIcon name="file" :size="17" /> <strong :title="filename">{{ filename }}</strong>
      <span v-if="metadata">{{ size(metadata.size) }}</span>
    </div>
    <div class="viewport" :aria-busy="loading">
      <video v-if="videoUrl && !videoError" :key="videoUrl" ref="video" :src="videoUrl" controls preload="metadata"
        aria-label="Xem trước video nguồn" @loadstart="buffering = true" @waiting="buffering = true" @loadedmetadata="videoReady" @loadeddata="videoReady" @canplay="videoReady" @playing="buffering = false" @error="videoFailed" />
      <div v-else class="viewport-empty">
        <div v-if="!preparing" class="film-mark"><StudioIcon name="film" :size="32" /></div>
        <template v-if="!preparing && filename && videoError">
          <h3>Không phát được video trực tiếp</h3>
          <p v-if="usingProxy">Windows không phát được bản xem trước của tệp này.</p>
          <p v-else>Codec hoặc định dạng này cần bản xem trước tương thích.</p>
          <button v-if="!usingProxy" type="button" class="btn" :disabled="busy" :aria-busy="pending('prepare-proxy')" @click="$emit('proxy')">
            <LoadingSpinner v-if="pending('prepare-proxy')" /><StudioIcon v-else name="play" :size="16" /> {{ pending('prepare-proxy') ? 'Đang tạo bản xem trước…' : 'Tạo bản xem trước 90 giây đầu' }}
          </button>
        </template>
        <template v-else-if="!preparing && !filename">
          <h3>Kéo video vào cửa sổ này</h3>
          <p>MP4, MKV hoặc MOV</p>
          <button type="button" class="btn" :disabled="busy" :aria-busy="pending('choose-video')" @click="$emit('pick')">
            <LoadingSpinner v-if="pending('choose-video')" /><StudioIcon v-else name="folder" :size="17" /> {{ pending('choose-video') ? 'Đang chọn video…' : 'Chọn video' }}
          </button>
        </template>
      </div>
      <div v-if="loading" class="source-loading" role="status">
        <LoadingSpinner :size="22" />
        <div class="source-loading-copy">
          <strong>{{ loadingLabel }}</strong>
          <span v-if="importing" aria-hidden="true">Thời gian chờ {{ timestamp(importElapsed, false) }}</span>
        </div>
      </div>
    </div>
    <p v-if="seekNotice" class="micro source-seek-notice mt-2" role="status">{{ seekNotice }}</p>
    <p v-else-if="usingProxy && !videoError" class="micro mt-2">Bản xem trước tương thích hiển thị tối đa 90 giây đầu.</p>
    <dl v-if="metadata" class="metadata">
      <div><dt>Độ phân giải</dt><dd>{{ metadata.width }} × {{ metadata.height }}</dd></div>
      <div v-if="!compact"><dt>Tốc độ khung hình</dt><dd>{{ metadata.fps ? metadata.fps.toFixed(2) + ' fps' : 'Chưa rõ' }}</dd></div>
      <div><dt>Thời lượng</dt><dd>{{ timestamp(metadata.duration, false) }}</dd></div>
      <div v-if="!compact"><dt>Codec video</dt><dd>{{ metadata.codec }}</dd></div>
    </dl>
    <component :is="compact ? 'details' : 'div'" v-if="metadata" class="source-technical">
      <summary v-if="compact">Thông tin video và âm thanh</summary>
      <dl v-if="compact" class="metadata">
        <div><dt>Tốc độ khung hình</dt><dd>{{ metadata.fps ? metadata.fps.toFixed(2) + ' fps' : 'Chưa rõ' }}</dd></div>
        <div><dt>Codec video</dt><dd>{{ metadata.codec }}</dd></div>
      </dl>
      <div v-if="metadata.audio_tracks.length" class="tracks">
        <span class="micro">Track âm thanh</span>
        <span v-for="(track, i) in metadata.audio_tracks" :key="track.index" class="track-tag">
          {{ i + 1 }}. {{ track.codec || 'Chưa rõ codec' }}<template v-if="track.channels"> · {{ track.channels }} kênh</template>
          <template v-if="track.language && track.language !== 'und'"> · {{ track.language }}</template>
        </span>
      </div>
    </component>
    <p v-if="metadata && !metadata.audio_tracks.length" class="notice warn mt-3"><StudioIcon name="alert" :size="18" /> Video này không có track âm thanh.</p>
  </section>
</template>

<style scoped>
.viewport { position: relative; }
.source-loading { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 9px; padding: 16px 16px 52px; color: #fff; background: #172b3a66; font-size: 12px; pointer-events: none; text-align: center; }
.source-loading-copy { display: grid; gap: 3px; text-align: left; }
.source-loading-copy span { color: #c8dce9; font-variant-numeric: tabular-nums; }
</style>
