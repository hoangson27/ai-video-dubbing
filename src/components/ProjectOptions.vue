<script setup lang="ts">
import { computed, ref } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import ModelSelect from './ModelSelect.vue'
import { estimateProfileImpact, profileTermKey, sourceDraftChanged, timestamp } from '../workflow'
import type { CheckReport, Metadata, Options, Segment, Settings, SourceDraft, TextProfileProposal, TextProfileTerm } from '../workflow'
import type { OperationFeedback } from '../loading'
const props = defineProps<{
  busy: boolean; ready: boolean; report: CheckReport | null; metadata: Metadata | null; voiceUrl: string; activity: string | null
  operation?: OperationFeedback | null
  projectId?: string; proposal?: TextProfileProposal | null; proposalBlock?: string; profileOpen?: boolean
  segments?: Segment[]; sourceDrafts?: Record<string, SourceDraft>; sourceDirty?: boolean; proposalContextDirty?: boolean
  savedProfile?: Options['text_profile']; requestCount?: number
}>()
const previewing = (voice?: string) => props.operation?.action === 'preview-voice' && props.operation.target === voice
const options = defineModel<Options>({ required: true })
const projectSettings = defineModel<Settings>('projectSettings', { required: true })
const deviceFields = [
  { key: 'asr_device', label: 'Nhận dạng' }, { key: 'translation_device', label: 'Dịch thoại' }, { key: 'tts_device', label: 'Tạo giọng' },
] as const
const commonLanguages = [
  ['auto', 'Tự động nhận diện'], ['zh', 'Tiếng Trung'], ['en', 'Tiếng Anh'], ['ja', 'Tiếng Nhật'], ['ko', 'Tiếng Hàn'],
  ['vi', 'Tiếng Việt'], ['fr', 'Tiếng Pháp'], ['de', 'Tiếng Đức'], ['es', 'Tiếng Tây Ban Nha'],
] as const
// Codes accepted by the bundled faster-whisper tokenizer; keep its `jw` code for Javanese.
const whisperLanguages = 'af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo zh yue'.split(' ')
const languageNames = new Intl.DisplayNames('vi', { type: 'language' })
const languages = [...commonLanguages, ...whisperLanguages.filter((code) => !commonLanguages.some(([value]) => value === code))
  .map((code) => [code, languageNames.of(code === 'jw' ? 'jv' : code) ?? code] as const)
  .sort((left, right) => left[1].localeCompare(right[1], 'vi'))]
const profile = computed(() => options.value.text_profile ?? { version: 1 as const, topic: '', terms: [] })
const cueNumbers = computed(() => new Map(props.segments?.map((segment, index) => [segment.id, index + 1])))
const evidence = (term: TextProfileTerm) => term.source_ids.map((id) => cueNumbers.value.get(id) ?? id).join(', ')
const dirtyEvidence = (term: TextProfileTerm) => !term.source_ids.length || term.source_ids.some((id) => {
  const number = cueNumbers.value.get(id)
  const segment = number === undefined ? undefined : props.segments?.[number - 1]
  return !segment || sourceDraftChanged(props.sourceDrafts?.[id], segment)
})
const proposing = computed(() => !!props.projectId && props.operation?.action === 'propose-text-profile' && props.operation.target === props.projectId)
const requestNote = computed(() => {
  if (props.proposal && !props.proposalContextDirty && !props.sourceDirty) {
    const remaining = Math.max(0, props.proposal.total - props.proposal.completed)
    return remaining ? `${remaining} yêu cầu còn lại để phân tích lời gốc.` : 'Đã phân tích hết các nhóm lời gốc đã chọn · 0 yêu cầu mới.'
  }
  return props.requestCount === undefined ? 'Phân tích lời gốc bằng tối đa 8 yêu cầu model.' : `Phân tích lời gốc bằng ${props.requestCount} yêu cầu model.`
})
const profileImpact = computed(() => estimateProfileImpact(props.segments ?? [], props.savedProfile, options.value.text_profile))
const impactLimit = ref(12)
const openedTerm = ref('')
const blockedEvidence = (term: TextProfileTerm) => props.proposalContextDirty || dirtyEvidence(term)
const profileTermByKey = computed(() => new Map(profile.value.terms.map((term) => [profileTermKey(term.source), term])))
function termSelected(term: TextProfileTerm) {
  return profileTermByKey.value.get(profileTermKey(term.source))?.status === 'confirmed'
}
function useTerms(selected: TextProfileTerm[]) {
  if (props.busy || selected.some(blockedEvidence)) return
  const keys = new Set(selected.map((term) => profileTermKey(term.source)))
  const terms = profile.value.terms.filter((item) => !keys.has(profileTermKey(item.source)))
  if (terms.length + selected.length > 128) return
  options.value.text_profile = { ...profile.value, terms: [...selected.map((term) => ({ ...term, status: 'confirmed' as const })), ...terms] }
  openedTerm.value = selected.length === 1 ? selected[0]!.source : ''
}
const bulkTerms = computed(() => {
  if (!props.proposal || props.proposal.completed !== props.proposal.total) return []
  const conflicting = new Set(props.proposal.profile.conflicts?.map((item) => profileTermKey(item.source)))
  return props.proposal.profile.terms.filter((term) => !conflicting.has(profileTermKey(term.source)) && !termSelected(term) && !blockedEvidence(term))
})
function changeTerm(index: number, field: 'translation' | 'spoken', value: string) {
  options.value.text_profile = { ...profile.value, terms: profile.value.terms.map((item, i) => i === index ? { ...item, [field]: value } : item) }
}
function removeTerm(index: number) {
  options.value.text_profile = { ...profile.value, terms: profile.value.terms.filter((_, i) => i !== index) }
}
function changeTopic(topic: string) {
  options.value.text_profile = { ...profile.value, topic }
}
defineEmits<{ clearVoice: []; previewVoice: [voice: string | undefined]; voiceMode: [mode: 'single' | 'gender']; system: []; audioError: []; proposeProfile: [] }>()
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
              <details v-if="projectId" class="advanced" :open="profileOpen || undefined">
                <summary>Hồ sơ thuật ngữ và cách đọc</summary>
                <div class="form-grid mt-3">
                  <label>Chủ đề <input :value="profile.topic" maxlength="1000" @input="changeTopic(($event.target as HTMLInputElement).value)" /></label>
                  <details v-for="(term, index) in profile.terms" :key="term.source" class="advanced" :open="openedTerm === term.source || undefined">
                    <summary>{{ term.source }}{{ term.status === 'confirmed' ? ' · Đã chọn' : ' · Đề xuất' }}</summary>
                    <div class="form-grid mt-3">
                      <label>Bản dịch <input :aria-label="'Bản dịch của ' + term.source" :value="term.translation" maxlength="240" @input="changeTerm(index, 'translation', ($event.target as HTMLInputElement).value)" /></label>
                      <label>Cách đọc <input :aria-label="'Cách đọc của ' + term.source" :value="term.spoken" maxlength="240" @input="changeTerm(index, 'spoken', ($event.target as HTMLInputElement).value)" /></label>
                      <button v-if="term.status === 'proposed'" class="btn small" type="button" :disabled="blockedEvidence(term)" @click="useTerms([term])">Xác nhận thuật ngữ</button>
                      <button class="text-button" type="button" @click="removeTerm(index)">Bỏ khỏi hồ sơ</button>
                    </div>
                  </details>
                  <button class="btn small" type="button" :aria-busy="proposing" :disabled="busy || !!proposalBlock" :title="proposalBlock" @click="$emit('proposeProfile')"><LoadingSpinner v-if="proposing" />{{ proposing ? operation?.label : 'Gợi ý hồ sơ từ lời gốc' }}</button>
                  <p v-if="proposalBlock && !busy" class="micro">{{ proposalBlock }}</p>
                  <p v-else-if="!proposing" class="micro">{{ requestNote }}</p>
                  <template v-if="proposal">
                    <p class="micro">Đã phân tích {{ proposal.completed }}/{{ proposal.total }} nhóm lời gốc.</p>
                    <div v-if="proposal.profile.topic" class="input-row"><p>{{ proposal.profile.topic }}</p><button class="text-button" type="button" :disabled="sourceDirty || proposalContextDirty || profile.topic === proposal.profile.topic" @click="changeTopic(proposal.profile.topic)">Dùng chủ đề này</button></div>
                    <details v-if="proposal.profile.terms.length" class="advanced" open>
                      <summary>Thuật ngữ được gợi ý ({{ proposal.profile.terms.length }})</summary>
                      <button v-if="bulkTerms.length" class="btn small" type="button" :disabled="profile.terms.length + bulkTerms.length > 128" @click="useTerms(bulkTerms)">Dùng các thuật ngữ không xung đột ({{ bulkTerms.length }})</button>
                      <ul class="form-grid mt-3"><li v-for="term in proposal.profile.terms" :key="term.source">
                        <strong>{{ term.source }}</strong><p>{{ term.translation }}<span v-if="term.spoken"> · {{ term.spoken }}</span></p>
                        <p v-if="term.source_ids.length" class="micro">Đoạn nguồn {{ evidence(term) }}</p>
                        <p v-if="dirtyEvidence(term)" class="micro warn-text">Đoạn nguồn cần được lưu và phân tích lại trước khi chọn gợi ý.</p>
                        <button class="btn small" type="button" :disabled="blockedEvidence(term) || termSelected(term) || profile.terms.length >= 128" @click="useTerms([term])">{{ termSelected(term) ? 'Đã chọn thuật ngữ' : 'Dùng thuật ngữ này' }}</button>
                      </li></ul>
                    </details>
                    <details v-if="proposal.profile.conflicts?.length" class="advanced">
                      <summary>Thuật ngữ có nhiều cách dịch ({{ proposal.profile.conflicts.length }})</summary>
                      <div v-for="conflict in proposal.profile.conflicts" :key="conflict.source" class="form-grid mt-3">
                        <strong>{{ conflict.source }}</strong>
                        <div v-for="(term, index) in conflict.alternatives" :key="index">
                          <p>{{ term.translation }}<span v-if="term.spoken"> · {{ term.spoken }}</span></p>
                          <p v-if="term.source_ids.length" class="micro">Đoạn nguồn {{ evidence(term) }}</p>
                          <p v-if="dirtyEvidence(term)" class="micro warn-text">Đoạn nguồn cần được lưu và phân tích lại trước khi chọn gợi ý.</p>
                          <button class="btn small" type="button" :disabled="blockedEvidence(term) || (profile.terms.length >= 128 && !termSelected(term))" @click="useTerms([term])">Dùng cách này cho {{ conflict.source }}</button>
                        </div>
                      </div>
                    </details>
                  </template>
                  <details v-if="profileImpact.length" class="advanced" aria-label="Xem trước các đoạn bị ảnh hưởng">
                    <summary>{{ profileImpact.length }} đoạn có thể cần cập nhật</summary>
                    <ul class="form-grid mt-3">
                      <li v-for="entry in profileImpact.slice(0, impactLimit)" :key="entry.id" :title="entry.id">Đoạn {{ entry.number }} · {{ timestamp(entry.start) }} · {{ entry.translation ? (entry.spoken ? 'Bản dịch và lời đọc' : 'Bản dịch') : 'Lời đọc' }}</li>
                    </ul>
                    <button v-if="profileImpact.length > impactLimit" class="btn small" type="button" @click="impactLimit += 12">Xem thêm đoạn</button>
                  </details>
                </div>
              </details>
              <details class="advanced">
                <summary>Mô hình và thiết bị của dự án</summary>
                <div class="form-grid mt-3">
                  <label>Mô hình nhận dạng
                    <ModelSelect v-model="projectSettings.whisper_model" :names="report?.model_choices?.whisper" whisper />
                    <span class="micro">Đổi model sẽ đánh dấu bước nhận dạng và các bước sau cần cập nhật.</span>
                  </label>
                  <label>Mô hình dịch
                    <ModelSelect v-model="projectSettings.ollama_model" :names="report?.model_choices?.ollama" />
                  </label>
                  <div class="device-fields"><label v-for="field in deviceFields" :key="field.key">{{ field.label }}<select v-model="projectSettings[field.key]"><option value="auto">Tự động</option><option value="cpu">CPU</option><option value="gpu">GPU</option></select></label></div>
                </div>
              </details>
            </fieldset>
</template>
