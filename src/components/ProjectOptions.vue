<script setup lang="ts">
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import type { CheckReport, Metadata, Options, Settings } from '../workflow'
import type { OperationFeedback } from '../loading'
const props = defineProps<{ busy: boolean; ready: boolean; report: CheckReport | null; metadata: Metadata | null; voiceUrl: string; activity: string | null; operation?: OperationFeedback | null }>()
const previewing = (voice?: string) => props.operation?.action === 'preview-voice' && props.operation.target === voice
const options = defineModel<Options>({ required: true })
const projectSettings = defineModel<Settings>('projectSettings', { required: true })
const deviceFields = [
  { key: 'asr_device', label: 'Nhận dạng' }, { key: 'translation_device', label: 'Dịch thoại' }, { key: 'tts_device', label: 'Tạo giọng' },
] as const
const languages = [
  ['auto', 'Tự động nhận diện'], ['zh', 'Tiếng Trung'], ['en', 'Tiếng Anh'], ['ja', 'Tiếng Nhật'], ['ko', 'Tiếng Hàn'],
  ['vi', 'Tiếng Việt'], ['fr', 'Tiếng Pháp'], ['de', 'Tiếng Đức'], ['es', 'Tiếng Tây Ban Nha'],
] as const
defineEmits<{ clearVoice: []; previewVoice: [voice: string | undefined]; voiceMode: [mode: 'single' | 'gender']; system: []; audioError: [] }>()
</script>
<template>
            <fieldset class="form-grid" :disabled="busy">
              <label v-if="metadata?.audio_tracks.length">Âm thanh cần nhận dạng
                <select v-model.number="options.audio_track"><option :value="undefined">Track âm thanh đầu tiên</option><option v-for="(track, index) in metadata.audio_tracks" :key="track.index" :value="track.index">Track {{ index + 1 }} · {{ track.codec || 'Âm thanh' }}{{ track.language && track.language !== 'und' ? ' · ' + track.language : '' }}</option></select>
              </label>
              <div class="grid grid-cols-2 gap-3 language-fields">
                <label>Ngôn ngữ nguồn
                  <select v-model="options.source_language">
                    <option v-for="[value, label] in languages" :key="value" :value="value">{{ label }}</option>
                  </select>
                </label>
                <div class="language-target"><span>Dịch sang</span><strong>Tiếng Việt</strong></div>
              </div>
              <label>Chế độ giọng đọc
                <select :value="options.voice_mode || 'single'" @change="$emit('voiceMode', ($event.target as HTMLSelectElement).value as 'single' | 'gender')"><option value="single">Một giọng cho toàn bộ video</option><option value="gender">Hai giọng theo nam/nữ trong video</option></select>
              </label>
              <div v-if="options.voice_mode === 'gender'" class="form-grid">
                <div v-for="choice in [{ key: 'male_voice' as const, gender: 'male', label: 'Giọng nam' }, { key: 'female_voice' as const, gender: 'female', label: 'Giọng nữ' }]" :key="choice.key">
                  <label :for="choice.key">{{ choice.label }}</label>
                  <div class="input-row"><select :id="choice.key" v-model="options[choice.key]" @change="$emit('clearVoice')"><option value="" disabled>Chọn giọng</option><option v-for="voice in report?.voices.filter((voice) => !voice.gender || voice.gender === 'unknown' || voice.gender === choice.gender)" :key="voice.id" :value="voice.id">{{ voice.label }}</option></select><button class="btn" type="button" :aria-busy="previewing(options[choice.key])" :disabled="!ready || !options[choice.key]" @click="$emit('previewVoice', options[choice.key])"><LoadingSpinner v-if="previewing(options[choice.key])" :size="17" /><StudioIcon v-else name="volume" :size="17" /> {{ previewing(options[choice.key]) ? operation?.label : 'Nghe thử' }}</button></div>
                </div>
                <p class="micro">Tự ước lượng giọng nguồn theo từng đoạn. Đoạn không rõ dùng giọng dự phòng; có thể sửa nhãn trong Lời thoại.</p>
                <button v-if="!report?.checks.some((item) => item.id === 'voice_gender' && item.status === 'installed')" class="btn small" type="button" @click="$emit('system')">Thiết lập mô hình nam/nữ</button>
              </div>
              <div>
                <label for="voice">{{ options.voice_mode === 'gender' ? 'Giọng dự phòng khi không xác định được' : 'Giọng đọc' }}</label>
                <div class="input-row">
                  <select id="voice" v-model="options.voice" :disabled="!report?.voices.length" @change="$emit('clearVoice')">
                    <option value="" disabled>{{ report?.voices.length ? 'Chọn giọng' : 'Chưa có giọng khả dụng' }}</option>
                    <option v-for="voice in report?.voices" :key="voice.id" :value="voice.id">{{ voice.label }}</option>
                  </select>
                  <button class="btn" type="button" :aria-busy="previewing(options.voice)" :disabled="!ready || !options.voice" @click="$emit('previewVoice', options.voice)">
                    <LoadingSpinner v-if="previewing(options.voice)" :size="17" /><StudioIcon v-else name="volume" :size="17" /> {{ previewing(options.voice) ? operation?.label : 'Nghe thử' }}
                  </button>
                </div>
              </div>
              <audio v-if="voiceUrl" :key="voiceUrl" :src="voiceUrl" controls autoplay aria-label="Mẫu giọng đọc"
                @error="$emit('audioError')" />
              <label class="range-label">
                <span>Tốc độ đọc <output>{{ options.speed.toFixed(2) }}×</output></span>
                <input v-model.number="options.speed" type="range" min="0.85" max="1.20" step="0.05" @input="$emit('clearVoice')" />
              </label>
              <details class="advanced">
                <summary>Văn phong, tên và cách đọc</summary>
                <div class="form-grid mt-3">
                  <label>Văn phong <input v-model.trim="options.style" placeholder="Ví dụ: tự nhiên, ngắn gọn" maxlength="500" /></label>
                  <label>Thuật ngữ
                    <textarea v-model.trim="options.glossary" rows="3" placeholder="Mỗi dòng một thuật ngữ, ví dụ: rendering = kết xuất" maxlength="2500" />
                  </label>
                  <label>Tên nhân vật (tùy chọn)
                    <textarea v-model.trim="options.character_names" rows="3" placeholder="Ví dụ: John giữ nguyên tên; Anna gọi là An Na" maxlength="4000" />
                  </label>
                  <label>Cách xưng hô (tùy chọn)
                    <textarea v-model.trim="options.addressing" rows="2" placeholder="Ví dụ: hai nhân vật chính xưng anh – em" maxlength="1000" />
                  </label>
                  <p class="micro">Áp dụng khi dịch mới. Thay đổi tên hoặc xưng hô sẽ đánh dấu bản dịch tự động cần cập nhật; giữ các đoạn bạn đã sửa tay.</p>
                  <label>Cách đọc tên và từ riêng (tùy chọn)
                    <textarea v-model.trim="options.pronunciations" rows="3" placeholder="Mỗi dòng: John = Giôn" maxlength="4000" />
                  </label>
                  <p class="micro">Chỉ đổi lời đưa vào tạo giọng, giữ nguyên bản dịch và phụ đề. Đổi cách đọc chỉ cần cập nhật giọng đọc; giữ các tệp WAV đã nhập.</p>
                </div>
              </details>
              <details class="advanced">
                <summary>Mô hình và thiết bị của dự án</summary>
                <div class="form-grid mt-3">
                  <label>Mô hình nhận dạng
                    <select v-model="projectSettings.whisper_model"><option value="large-v3-turbo">Whisper Large v3 Turbo (mặc định)</option><option value="small">Whisper Small</option><option value="medium">Whisper Medium</option><option value="large-v3">Whisper Large v3</option><option v-if="!['large-v3-turbo', 'small', 'medium', 'large-v3'].includes(projectSettings.whisper_model)" :value="projectSettings.whisper_model">{{ projectSettings.whisper_model }}</option></select>
                    <span class="micro">Đổi model sẽ đánh dấu bước nhận dạng và các bước sau cần cập nhật.</span>
                  </label>
                  <label>Mô hình dịch
                    <select v-model="projectSettings.ollama_model"><option value="qwen2.5:3b">Qwen 2.5 · 3B (mặc định)</option><option value="qwen2.5:7b">Qwen 2.5 · 7B</option><option v-if="!['qwen2.5:3b', 'qwen2.5:7b'].includes(projectSettings.ollama_model)" :value="projectSettings.ollama_model">{{ projectSettings.ollama_model }}</option></select>
                  </label>
                  <div class="device-fields"><label v-for="field in deviceFields" :key="field.key">{{ field.label }}<select v-model="projectSettings[field.key]"><option value="auto">Tự động</option><option value="cpu">CPU</option><option value="gpu">GPU</option></select></label></div>
                </div>
              </details>
            </fieldset>
</template>
