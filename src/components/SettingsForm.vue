<script setup lang="ts">
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import type { OperationFeedback } from '../loading'
import type { Settings } from '../workflow'

const settings = defineModel<Settings>({ required: true })
defineProps<{ busy: boolean; dirty: boolean; operation?: OperationFeedback | null }>()
defineEmits<{ save: []; chooseDirectory: [target: 'projects_dir'] }>()
const devices = [{ key: 'asr_device', label: 'Nhận dạng (Whisper)' }, { key: 'translation_device', label: 'Dịch thoại (Ollama)' }, { key: 'tts_device', label: 'Tạo giọng (TTS)' }] as const
</script>

<template>
  <form class="settings-form" @submit.prevent="$emit('save')">
    <header class="settings-heading"><h1>Cài đặt</h1><p>Chọn nơi lưu và các mặc định cho dự án mới.</p></header>
    <fieldset :disabled="busy" class="settings-fields">
      <section class="panel form-grid settings-basics" aria-labelledby="default-settings-heading">
        <div class="panel-title"><h2 id="default-settings-heading"><StudioIcon name="gear" /> Thiết lập mặc định</h2></div>
        <div>
          <label for="projects-directory">Thư mục gốc chứa dự án video</label>
          <div class="input-row"><input id="projects-directory" v-model.trim="settings.projects_dir" placeholder="Videos / AI Video Dubbing" autocomplete="off" spellcheck="false" /><button class="btn" type="button" :aria-busy="busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir'" @click="$emit('chooseDirectory', 'projects_dir')"><LoadingSpinner v-if="busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir'" /><StudioIcon v-else name="folder" :size="17" /> {{ busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir' ? 'Đang chọn…' : 'Duyệt' }}</button></div>
          <p class="micro">Áp dụng cho dự án mới. Các dự án đã lưu tiếp tục dùng thư mục của chúng.</p>
          <p class="micro">Video xuất được lưu theo phiên bản trong thư mục <code>07-output</code> của từng dự án.</p>
        </div>
        <label>Mô hình dịch thoại · Ollama / Qwen
          <select v-model="settings.ollama_model"><option value="qwen2.5:3b">Qwen 2.5 · 3B (mặc định)</option><option value="qwen2.5:7b">Qwen 2.5 · 7B</option><option v-if="!['qwen2.5:3b', 'qwen2.5:7b'].includes(settings.ollama_model)" :value="settings.ollama_model">{{ settings.ollama_model }}</option></select>
          <span class="micro">Thiết lập tự động tải mô hình đang chọn. So sánh nội dung và tốc độ trên video của bạn.</span>
        </label>
        <label>Mô hình nhận dạng (faster-whisper)
          <input v-model.trim="settings.whisper_model" required placeholder="large-v3-turbo" autocomplete="off" spellcheck="false" />
          <span class="micro">Mặc định large-v3-turbo. Thiết lập tự động tải model đang chọn; có thể chọn small, medium hoặc large-v3.</span>
        </label>
        <p class="settings-default-note"><StudioIcon name="check" :size="17" /> Dự án mới dùng bản dịch tiếng Việt. Mặc định các bước tự chọn thiết bị phù hợp.</p>
      </section>
      <details class="panel settings-advanced">
        <summary><StudioIcon name="cpu" :size="18" /> Cài đặt nâng cao <span>Thiết bị, đường dẫn công cụ và kiểm tra video</span></summary>
        <div class="advanced-content">
        <section class="form-grid" aria-labelledby="device-settings-heading">
          <h2 id="device-settings-heading">Thiết bị xử lý</h2>
        <label v-for="device in devices" :key="device.key">{{ device.label }}
          <select v-model="settings[device.key]"><option value="auto">Tự động</option><option value="cpu">Chỉ CPU</option><option value="gpu">Yêu cầu GPU tương thích</option></select>
          <span v-if="device.key === 'asr_device'" class="micro">Thiết lập tự động chuẩn bị runtime Whisper riêng cho ứng dụng khi chọn Tự động hoặc GPU trên máy NVIDIA tương thích. Chỉ CPU bỏ qua bước này.</span>
        </label>
        </section>
        <section class="form-grid" aria-labelledby="tool-paths-heading">
          <h2 id="tool-paths-heading">Đường dẫn công cụ</h2>
          <p class="micro">Để trống để dùng các thành phần do Thiết lập tự động chuẩn bị.</p>
          <label>Python 3.11 trong môi trường ảo
            <input v-model.trim="settings.python_path" placeholder="Tự tìm môi trường ảo của ứng dụng" autocomplete="off" spellcheck="false" />
          </label>
          <label>FFmpeg
            <input v-model.trim="settings.ffmpeg_path" placeholder="ffmpeg.exe trong PATH" autocomplete="off" spellcheck="false" />
          </label>
          <label>FFprobe
            <input v-model.trim="settings.ffprobe_path" placeholder="ffprobe.exe trong PATH" autocomplete="off" spellcheck="false" />
          </label>
          <label>Đường dẫn mô hình VieNeu-TTS
            <input v-model.trim="settings.tts_model_path" placeholder="Dùng mô hình từ Thiết lập tự động" autocomplete="off" spellcheck="false" />
          </label>
        </section>
        <section class="form-grid settings-verification" aria-labelledby="export-verification-heading">
        <h2 id="export-verification-heading">Kiểm tra khi xuất</h2>
        <label class="checkbox-field">
          <input v-model="settings.verify_packets" type="checkbox" />
          <span>Đối chiếu mã băm gói hình khi xuất
            <span class="micro">Đọc thêm luồng hình để xác minh các gói video được giữ nguyên.</span>
          </span>
        </label>
        </section>
        </div>
      </details>
    </fieldset>
    <div class="panel-actions settings-actions">
      <span class="micro" aria-live="polite">{{ dirty ? 'Có thay đổi chưa lưu.' : 'Thiết lập được lưu trên máy này.' }}</span>
      <button class="btn primary" type="submit" :disabled="busy || !dirty">
        <StudioIcon name="check" :size="17" /> Lưu và kiểm tra lại
      </button>
    </div>
  </form>
</template>

<style scoped>
.settings-form { display: grid; gap: 20px; max-width: 1040px; padding: 28px; margin: 0 auto; color: var(--text, #172B3A); }
.settings-heading h1 { font-size: 27px; letter-spacing: -.025em; margin: 0 0 8px; }.settings-heading p:last-child { margin: 0; color: var(--muted, #526579); }
.settings-fields { display: grid; gap: 16px; border: 0; padding: 0; margin: 0; min-width: 0; }.settings-basics { padding: 26px; gap: 22px; }.settings-basics > label, .settings-basics > div:not(.panel-title) { max-width: 720px; }.settings-form input, .settings-form select { background: var(--field, #F5F7FA); }
.settings-default-note { display: flex; align-items: center; gap: 8px; margin: 0; color: var(--muted, #526579); font-size: 12px; }
.settings-advanced { padding: 0; }.settings-advanced > summary { cursor: pointer; padding: 20px 26px; font-weight: 650; font-size: 15px; }.settings-advanced > summary > svg { vertical-align: middle; margin-right: 8px; }.settings-advanced > summary > span { color: var(--muted, #526579); margin-left: 10px; font-size: 12px; font-weight: 400; }.settings-advanced > summary:focus-visible { outline: 3px solid #8AC5D7; outline-offset: 3px; }
.advanced-content { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 28px; padding: 4px 26px 26px; }.advanced-content > section { align-content: start; gap: 18px; min-width: 0; }.advanced-content h2 { font-size: 14px; margin: 0; }.advanced-content .micro { margin-top: 0; }.settings-verification { grid-column: 1 / -1; padding-top: 20px; border-top: 1px solid #D9E2E9; }
.settings-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin: 0; padding: 4px 0; }.settings-form .input-row { display: flex; gap: 8px; }.settings-form .input-row input { min-width: 0; flex: 1; }
@media (max-width: 700px) { .settings-form { padding: 20px; }.settings-basics { padding: 20px; }.advanced-content { grid-template-columns: minmax(0, 1fr); padding: 0 20px 20px; }.settings-advanced > summary { padding: 20px; }.settings-advanced > summary > span { display: block; margin: 8px 0 0 22px; } }
</style>
