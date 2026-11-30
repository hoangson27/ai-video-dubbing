<script setup lang="ts">
import { useTemplateRef } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import ModelSelect from './ModelSelect.vue'
import type { OperationFeedback } from '../loading'
import { defaultSettings } from '../workflow'
import type { ModelChoices, Settings } from '../workflow'

const settings = defineModel<Settings>({ required: true })
defineProps<{ busy: boolean; dirty: boolean; devPathsLocked?: boolean; modelChoices?: ModelChoices; operation?: OperationFeedback | null }>()
defineEmits<{ save: []; chooseDirectory: [target: 'projects_dir']; refreshModels: [] }>()
const advanced = useTemplateRef<HTMLDetailsElement>('advanced')

const translationPresets = [
  { model: defaultSettings.ollama_model, label: 'Cân bằng', description: 'Mô hình nhẹ hơn, phù hợp với hầu hết video.' },
  { model: 'qwen2.5:7b', label: 'Ưu tiên ngữ cảnh', description: 'Dành cho hội thoại phức tạp. Có thể dịch lâu hơn.' },
] as const

function showTranslationModels() {
  if (!advanced.value) return
  advanced.value.open = true
  const select = advanced.value.querySelector<HTMLSelectElement>('#settings-ollama-model')
  if (select && !select.disabled) select.focus()
  else advanced.value.scrollIntoView({ block: 'nearest' })
}

const devices = [
  { key: 'asr_device', label: 'Nhận lời thoại' },
  { key: 'translation_device', label: 'Dịch lời thoại' },
  { key: 'tts_device', label: 'Tạo giọng đọc' },
] as const
</script>

<template>
  <form class="settings-form" @submit.prevent="$emit('save')">
    <header class="settings-heading">
      <h1>Cài đặt</h1>
      <p>Chọn nơi lưu và cách dịch cho video mới.</p>
    </header>

    <fieldset :disabled="busy" class="settings-fields">
      <section class="panel settings-section" aria-labelledby="storage-heading">
        <div class="section-heading">
          <span class="section-icon"><StudioIcon name="folder" /></span>
          <div>
            <h2 id="storage-heading">Nơi lưu video và dự án</h2>
            <p>Mỗi video có một thư mục riêng chứa lời thoại, giọng đọc và các bản đã xuất.</p>
          </div>
        </div>
        <div class="storage-row">
          <div class="storage-location">
            <span>{{ devPathsLocked ? 'Thư mục của bản thử nghiệm' : settings.projects_dir ? 'Thư mục đã chọn' : 'Thư mục mặc định' }}</span>
            <strong>{{ devPathsLocked ? '.dev\\projects' : settings.projects_dir || 'Videos\\AI Video Dubbing' }}</strong>
          </div>
          <button v-if="!devPathsLocked" class="btn" type="button"
            :aria-busy="busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir'"
            @click="$emit('chooseDirectory', 'projects_dir')">
            <LoadingSpinner v-if="busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir'" />
            <StudioIcon v-else name="folder" :size="16" />
            {{ busy && operation?.action === 'choose-directory' && operation.target === 'projects_dir' ? 'Đang chọn…' : 'Đổi thư mục' }}
          </button>
        </div>
        <div v-if="!devPathsLocked" class="storage-note">
          <p>Dùng cho video thêm sau khi lưu. Bạn vẫn mở được các bản xuất cũ từ thư mục của dự án đó.</p>
          <button v-if="settings.projects_dir" class="text-button" type="button" @click="settings.projects_dir = ''">Dùng thư mục mặc định</button>
        </div>
      </section>

      <section class="panel settings-section" aria-labelledby="translation-heading">
        <div class="translation-heading-row">
          <div class="section-heading">
            <span class="section-icon"><StudioIcon name="lines" /></span>
            <div>
              <h2 id="translation-heading">Cách dịch lời thoại</h2>
              <p>Video mới được dịch sang tiếng Việt.</p>
            </div>
          </div>
          <button class="btn" type="button" @click="showTranslationModels">Chọn mô hình dịch</button>
        </div>
        <div class="translation-choices" role="radiogroup" aria-labelledby="translation-heading">
          <label v-for="preset in translationPresets" :key="preset.model" class="translation-choice">
            <input v-model="settings.ollama_model" type="radio" name="translation-preset" :value="preset.model" />
            <span><strong>{{ preset.label }}</strong><small>{{ preset.description }}</small></span>
          </label>
        </div>
        <p v-if="!translationPresets.some((preset) => preset.model === settings.ollama_model)" class="settings-note">Đang dùng mô hình tùy chỉnh.</p>
        <p v-else-if="!modelChoices?.ollama?.includes(settings.ollama_model)" class="settings-note">
          Nếu máy thiếu mô hình đã chọn, bạn có thể tải bằng Thiết lập tự động sau khi lưu.
        </p>
      </section>

      <details ref="advanced" class="panel settings-advanced">
        <summary><StudioIcon name="gear" :size="17" /> Tùy chọn nâng cao</summary>
        <div class="advanced-content">
          <section class="form-grid" aria-labelledby="models-heading">
            <div class="models-heading">
              <h2 id="models-heading">Mô hình</h2>
              <button class="text-button" type="button" @click="$emit('refreshModels')">Cập nhật danh sách</button>
            </div>
            <label>Mô hình nhận dạng (faster-whisper)
              <ModelSelect v-model="settings.whisper_model" :names="modelChoices?.whisper" whisper />
              <span class="settings-note">{{ modelChoices?.whisper?.length ? 'Thiết lập tự động sẽ tải mô hình đã chọn nếu cần.' : 'Chuẩn bị công cụ nhận dạng trong tab Thiết lập để xem danh sách.' }}</span>
            </label>
            <label>Mô hình dịch thoại (Ollama)
              <ModelSelect id="settings-ollama-model" v-model="settings.ollama_model" :names="modelChoices?.ollama" />
              <span class="settings-note">{{ modelChoices?.ollama?.length ? 'Danh sách lấy từ các mô hình sinh văn bản có trên máy.' : modelChoices?.ollama ? 'Chưa tìm thấy mô hình sinh văn bản có thể dùng trong Ollama.' : 'Mở Ollama rồi cập nhật danh sách.' }}</span>
            </label>
            <button v-if="settings.ollama_model !== defaultSettings.ollama_model && !modelChoices?.ollama?.includes(settings.ollama_model)"
              class="text-button reset-model" type="button" @click="settings.ollama_model = defaultSettings.ollama_model">Dùng mô hình dịch mặc định</button>
          </section>
          <section class="form-grid" aria-labelledby="device-heading">
            <h2 id="device-heading">Thiết bị xử lý</h2>
            <label v-for="device in devices" :key="device.key">{{ device.label }}
              <select v-model="settings[device.key]">
                <option value="auto">Tự động</option>
                <option value="cpu">Chỉ dùng CPU</option>
                <option value="gpu">Yêu cầu GPU tương thích</option>
              </select>
            </label>
          </section>
          <section v-if="!devPathsLocked" class="form-grid tool-paths" aria-labelledby="tool-paths-heading">
            <div class="tool-paths-heading">
              <h2 id="tool-paths-heading">Đường dẫn công cụ</h2>
              <p class="settings-note">Để trống để ứng dụng tự tìm công cụ.</p>
            </div>
            <label>Python 3.11 trong môi trường ảo
              <input v-model.trim="settings.python_path" autocomplete="off" spellcheck="false" />
            </label>
            <label>FFmpeg
              <input v-model.trim="settings.ffmpeg_path" autocomplete="off" spellcheck="false" />
            </label>
            <label>FFprobe
              <input v-model.trim="settings.ffprobe_path" autocomplete="off" spellcheck="false" />
            </label>
            <label>Thư mục mô hình VieNeu-TTS
              <input v-model.trim="settings.tts_model_path" autocomplete="off" spellcheck="false" />
            </label>
          </section>
          <section class="export-settings" aria-labelledby="export-heading">
            <h2 id="export-heading">Khi xuất video</h2>
            <label class="checkbox-field">
              <input v-model="settings.verify_packets" type="checkbox" />
              <span>Kiểm tra hình ảnh sau khi xuất
                <span class="settings-note">So sánh dữ liệu hình giữa video gốc và bản xuất khi không ghi phụ đề lên hình. Có thể làm bước xuất lâu hơn.</span>
              </span>
            </label>
          </section>
        </div>
      </details>
    </fieldset>

    <footer class="settings-actions">
      <p role="status">{{ dirty ? 'Có thay đổi chưa lưu.' : 'Cài đặt đã lưu trên máy này.' }}</p>
      <button class="btn primary" type="submit" :disabled="busy || !dirty">
        <StudioIcon name="check" :size="17" /> Lưu thay đổi
      </button>
    </footer>
  </form>
</template>

<style scoped>
.settings-form { display: grid; grid-template-rows: auto minmax(0, auto) auto; gap: 18px; width: 100%; min-height: 0; max-width: 960px; margin: 0 auto; }
.settings-heading { padding: 1px 0 2px; }
.settings-heading h1 { font-size: 29px; line-height: 1.25; letter-spacing: -.6px; }
.settings-heading p { margin-top: 6px; color: var(--muted); }
.settings-fields { display: grid; align-content: start; gap: 14px; min-height: 0; overflow-y: auto; }
.settings-section { display: grid; gap: 16px; padding: 20px 22px; }
.section-heading { display: flex; align-items: flex-start; gap: 12px; }
.section-icon { display: grid; flex: none; width: 34px; height: 34px; place-items: center; border-radius: 7px; color: var(--accent); background: #e8f1f5; }
.section-heading h2 { font-size: 17px; line-height: 1.4; font-weight: 650; }
.section-heading p { margin-top: 2px; color: var(--muted); font-size: 13px; }
.storage-row { display: flex; align-items: center; justify-content: space-between; gap: 12px 18px; padding: 11px 13px; border: 1px solid var(--line); border-radius: 7px; background: var(--field); }
.storage-row .btn { flex: none; }
.storage-location { display: grid; gap: 1px; min-width: 0; }
.storage-location span, .settings-note, .storage-note { color: var(--muted); font-size: 12px; }
.storage-location strong { overflow-wrap: anywhere; font-weight: 600; }
.storage-note { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; margin-top: -7px; }
.translation-heading-row { display: flex; align-items: center; justify-content: space-between; gap: 10px 18px; flex-wrap: wrap; }
.translation-choices { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.translation-choice { display: flex; align-items: flex-start; gap: 10px; min-width: 0; padding: 12px; border: 1px solid var(--line); border-radius: 7px; background: var(--panel); cursor: pointer; }
.translation-choice:has(input:checked) { border-color: var(--accent); background: #eef6f8; }
.translation-choice:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
.translation-choice input[type=radio] { width: 16px; height: 16px; flex: none; margin: 3px 0 0; padding: 0; accent-color: var(--accent); }
.translation-choice strong { font-weight: 650; }
.translation-choice small { display: block; margin-top: 2px; color: var(--muted); font-size: 13px; }
.models-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.reset-model { justify-self: start; }
.settings-advanced { padding: 0; }
.settings-advanced > summary { padding: 14px 18px; font-weight: 650; }
.settings-advanced > summary:focus-visible { outline-offset: -3px; }
.settings-advanced > summary > svg { color: var(--muted); }
.advanced-content { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 22px; padding: 3px 22px 22px; }
.advanced-content h2 { font-size: 14px; }
.advanced-content > section { align-content: start; gap: 12px; min-width: 0; }
.tool-paths, .export-settings { grid-column: 1 / -1; border-top: 1px solid var(--line); padding-top: 16px; }
.tool-paths { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.tool-paths-heading { grid-column: 1 / -1; }
.export-settings .checkbox-field { margin-top: 8px; }
.export-settings .settings-note { display: block; font-weight: 400; }
.settings-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 9px 14px; border: 1px solid var(--line); border-radius: 9px; background: var(--panel); color: var(--muted); font-size: 13px; }
.settings-actions .btn { min-width: 138px; }
@media (max-width: 640px) {
  .storage-row { flex-wrap: wrap; }
  .translation-choices, .advanced-content, .tool-paths { grid-template-columns: minmax(0, 1fr); }
}
</style>
