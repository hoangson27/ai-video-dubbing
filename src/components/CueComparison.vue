<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import LoadingSpinner from './LoadingSpinner.vue'
import StudioIcon from './StudioIcon.vue'
import { timestamp } from '../workflow'
import type { Segment } from '../workflow'

defineProps<{ segment: Segment; number: number; audioUrl: string; loading: boolean; error: string }>()
defineEmits<{ close: []; preview: []; openSource: [] }>()

const dialog = ref<HTMLDialogElement | null>(null)
const audioError = ref(false)
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())
</script>

<template>
  <dialog ref="dialog" class="cue-comparison" aria-labelledby="cue-comparison-title" @cancel.prevent="$emit('close')">
    <header>
      <div>
        <h2 id="cue-comparison-title">So sánh đoạn {{ number }}</h2>
        <p class="micro">{{ timestamp(segment.start) }}–{{ timestamp(segment.end) }} · Nội dung đã lưu</p>
      </div>
      <button type="button" class="btn icon-only" aria-label="Đóng so sánh" autofocus @click="$emit('close')"><StudioIcon name="close" :size="17" /></button>
    </header>
    <div class="comparison-text">
      <section><h3>Lời gốc</h3><p>{{ segment.text || 'Chưa có lời gốc.' }}</p></section>
      <section><h3>Bản dịch tiếng Việt</h3><p>{{ segment.translation || 'Chưa có bản dịch.' }}</p></section>
    </div>
    <section class="comparison-voice">
      <h3>Giọng đọc</h3>
      <p v-if="!segment.audio_path" class="micro">Đoạn này chưa có giọng đọc.</p>
      <template v-else>
        <p v-if="segment.spoken_text && segment.spoken_text !== segment.translation" class="micro">Lời đã đọc: {{ segment.spoken_text }}</p>
        <audio v-if="audioUrl && !audioError" :src="audioUrl" controls autoplay aria-label="Giọng lồng tiếng của đoạn" @error="audioError = true" />
        <button v-else type="button" class="btn small" :disabled="loading" :aria-busy="loading" @click="audioError = false; $emit('preview')">
          <LoadingSpinner v-if="loading" :size="15" /><StudioIcon v-else name="volume" :size="15" /> {{ loading ? 'Đang mở âm thanh…' : 'Nghe giọng đọc' }}
        </button>
        <p v-if="audioError || error" class="micro warn-text" role="status">{{ audioError ? 'Không phát được âm thanh của đoạn này.' : error }}</p>
      </template>
    </section>
    <footer><button type="button" class="btn" @click="$emit('openSource')"><StudioIcon name="film" :size="16" /> Xem video gốc tại mốc này</button></footer>
  </dialog>
</template>

<style scoped>
.cue-comparison { width: min(740px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); padding: 22px; margin: auto; overflow: auto; background: var(--panel); color: var(--text); border: 1px solid var(--line); border-radius: 10px; box-shadow: 0 16px 50px #14253436; }
.cue-comparison::backdrop { background: #182a3b80; }
.cue-comparison header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 16px; }
.cue-comparison h2 { margin-bottom: 4px; font-size: 20px; }
.cue-comparison h3 { margin-bottom: 7px; font-size: 13px; font-weight: 650; }
.comparison-text { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.comparison-text section { padding: 12px; background: var(--field); border: 1px solid var(--line); border-radius: 7px; }
.comparison-text p { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; }
.comparison-voice { display: grid; justify-items: start; gap: 6px; margin: 16px 0; }
.comparison-voice audio { width: min(100%, 420px); }
.cue-comparison footer { display: flex; justify-content: flex-end; padding-top: 14px; border-top: 1px solid var(--line); }
@media (max-width: 540px) { .comparison-text { grid-template-columns: 1fr; } }
</style>
