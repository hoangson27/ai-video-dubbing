<script setup lang="ts">
import { computed, ref } from 'vue'
import StudioIcon from './StudioIcon.vue'
import LoadingSpinner from './LoadingSpinner.vue'
import type { OperationFeedback } from '../loading'
import { dependencySummary } from '../workflow'
import type { CheckReport, DependencyInstallation, Device } from '../workflow'

const props = defineProps<{
  report: CheckReport | null
  busy: boolean
  checking: boolean
  installation: DependencyInstallation
  whisperModel: string
  ollamaModel: string
  asrDevice?: Device
  operation?: OperationFeedback | null
}>()
defineEmits<{ check: []; install: []; cancel: []; settings: []; home: [] }>()

const summary = computed(() => dependencySummary(props.report?.checks || []))
const installing = computed(() => props.installation.status === 'running')
const optionalMissing = computed(() => props.report?.checks.some((item) => item.id === 'voice_gender' && item.status !== 'installed'))
const gpuRuntimeMissing = computed(() => props.asrDevice !== 'cpu'
  && (props.report?.hardware.cuda_devices || 0) > 0
  && props.report?.checks.some((item) => item.id === 'whisper_gpu_runtime' && item.status !== 'installed'))
const logElement = ref<HTMLElement | null>(null)
const copyStatus = ref('')
const copying = ref(false)

async function copySetupLog() {
  const contents = [props.installation.logPath, ...props.installation.logs].filter(Boolean).join('\n')
  if (!contents) return
  if (copying.value) return
  copying.value = true
  try {
    if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable')
    await navigator.clipboard.writeText(contents)
    copyStatus.value = 'Đã sao chép nhật ký.'
  } catch {
    const selection = window.getSelection()
    if (selection && logElement.value) {
      const range = document.createRange()
      range.selectNodeContents(logElement.value)
      selection.removeAllRanges()
      selection.addRange(range)
      try {
        if (document.execCommand('copy')) {
          copyStatus.value = 'Đã sao chép nhật ký.'
          return
        }
      } catch { /* Keep the selected log visible for manual copying. */ }
    }
    copyStatus.value = 'Hãy chọn nội dung nhật ký bên dưới và nhấn Ctrl+C để sao chép.'
  } finally { copying.value = false }
}

const statuses = {
  installed: 'Đã cài',
  missing: 'Còn thiếu',
  incompatible: 'Không tương thích',
  unchecked: 'Chưa kiểm tra',
}
</script>

<template>
  <div class="setup-page">
    <header class="setup-page-heading"><div><h1>Thiết lập</h1><p>Chuẩn bị một lần để nhận dạng, dịch và tạo giọng ngay trên máy.</p></div><button class="btn" :disabled="busy" :aria-busy="checking" @click="$emit('check')"><LoadingSpinner v-if="checking" /><StudioIcon v-else name="refresh" :size="16" /> {{ checking ? 'Đang kiểm tra…' : 'Kiểm tra lại' }}</button></header>
      <section class="panel dependency-setup" aria-labelledby="setup-heading" :aria-busy="checking || installing">
        <div class="panel-title"><h2 id="setup-heading"><LoadingSpinner v-if="installing" :size="20" /><StudioIcon v-else :name="report?.ready ? 'check' : 'folder'" /> {{ installing ? 'Đang chuẩn bị máy' : report?.ready ? 'Sẵn sàng lồng tiếng' : 'Chuẩn bị môi trường' }}</h2></div>
        <template v-if="report?.ready && !installing">
          <p class="setup-ready"><StudioIcon name="check" :size="19" /> Các thành phần bắt buộc đã sẵn sàng.</p>
          <p>Bạn có thể tạo dự án mới hoặc tiếp tục video đã lưu.</p>
          <div class="panel-actions">
            <button class="btn primary" :disabled="busy" @click="$emit('home')">Về bàn làm việc <StudioIcon name="arrow" :size="17" /></button>
          </div>
          <details v-if="gpuRuntimeMissing || optionalMissing" class="optional-setup">
            <summary>Tính năng bổ sung</summary>
            <p class="micro">Chuẩn bị thêm khi bạn muốn dùng GPU cho nhận dạng hoặc tự chọn giọng nam/nữ.</p>
            <div class="panel-actions">
              <button v-if="gpuRuntimeMissing" class="btn" :disabled="busy" @click="$emit('install')">Chuẩn bị GPU cho Whisper</button>
              <button v-if="optionalMissing" class="btn" :disabled="busy" @click="$emit('install')">Cài mô hình giọng nam/nữ</button>
            </div>
            <p v-if="gpuRuntimeMissing" class="micro">Thiết lập tải khoảng 1,56 GB runtime GPU vào thư mục dữ liệu của ứng dụng. Không đổi driver hay PATH hệ thống.</p>
          </details>
        </template>
        <template v-else>
          <p>{{ !report ? 'Kiểm tra máy để biết những thành phần cần chuẩn bị.' : 'Bấm Thiết lập tự động để chuẩn bị các phần mềm và mô hình cần thiết cho máy này.' }}</p>
          <p class="setup-models">Nhận dạng: <strong>{{ whisperModel }}</strong> · Dịch: <strong>{{ ollamaModel }}</strong> · Giọng đọc: <strong>VieNeu-TTS</strong></p>
          <p id="install-disclosure" class="micro">Cài cho tài khoản hiện tại, không cần quyền quản trị. Cần Internet và vài GB dung lượng trống. Bấm nút bên dưới để tải và cài đặt theo cấu hình hiện tại.</p>
          <div class="panel-actions">
            <button v-if="!report && !installing" class="btn primary" :disabled="busy" :aria-busy="checking" @click="$emit('check')"><LoadingSpinner v-if="checking" /><StudioIcon v-else name="pulse" :size="17" /> {{ checking ? 'Đang kiểm tra máy…' : 'Kiểm tra máy' }}</button>
            <button v-else-if="!installing" class="btn primary install-button" :disabled="busy" aria-describedby="install-disclosure" @click="$emit('install')">
              <StudioIcon name="play" :size="17" /> {{ installation.status === 'failed' || installation.status === 'cancelled' ? 'Tiếp tục thiết lập' : 'Thiết lập tự động' }}
            </button>
            <button v-else class="btn danger" :disabled="installation.cancelling || !installation.canCancel" :aria-busy="installation.cancelling" @click="$emit('cancel')">
              <LoadingSpinner v-if="installation.cancelling" /><StudioIcon v-else name="stop" :size="17" /> {{ installation.cancelling ? 'Đang dừng cài đặt…' : 'Dừng cài đặt' }}
            </button>
          </div>
        </template>
        <div v-if="installation.status !== 'idle' || installation.logs.length" class="installation-progress">
          <div class="progress-label">
            <p role="status">{{ installation.message }}</p>
            <strong>{{ Math.round(installation.progress) }}%</strong>
          </div>
          <progress :value="installation.progress" max="100" aria-label="Tiến độ cài đặt môi trường" />
          <p v-if="installation.error" class="notice error setup-error">{{ installation.error }}</p>
          <p v-if="installation.logPath" class="micro setup-log-path">Nhật ký được lưu tại: <code>{{ installation.logPath }}</code></p>
          <details class="installation-logs" :open="installation.status === 'failed' || installation.status === 'cancelled'">
            <summary>Chi tiết thiết lập</summary>
            <pre ref="logElement" class="job-log" tabindex="0">{{ installation.logs.length ? installation.logs.join('\n') : 'Đang chờ thông tin từ trình cài đặt…' }}</pre>
            <button class="btn small" type="button" :disabled="copying || !installation.logs.length" :aria-busy="copying" @click="copySetupLog"><LoadingSpinner v-if="copying" />{{ copying ? 'Đang sao chép…' : 'Sao chép nhật ký' }}</button>
            <p v-if="copyStatus" class="micro" role="status">{{ copyStatus }}</p>
          </details>
        </div>
      </section>
      <details class="panel setup-details" :open="!!report && !report.ready && !installing">
        <summary><StudioIcon name="pulse" :size="18" /> Phần mềm và mô hình <span class="details-hint">{{ report ? `${summary.installed} / ${report.checks.length} đã cài` : 'Chưa kiểm tra' }}</span></summary>
        <div class="details-content">
        <p v-if="report" class="dependency-summary" aria-live="polite">
          <span>{{ summary.installed }} đã cài</span>
          <span>{{ summary.missing }} còn thiếu</span>
          <span v-if="summary.incompatible">{{ summary.incompatible }} không tương thích</span>
          <span v-if="summary.unchecked">{{ summary.unchecked }} chưa kiểm tra</span>
        </p>
        <div v-if="report" class="check-rows" :aria-busy="checking">
          <div v-for="(item, index) in report.checks" :key="item.id || item.name + index" class="check-row">
            <div>
              <h3>{{ item.name }} <small v-if="item.required === false">Tùy chọn</small></h3>
              <p>{{ item.detail }}</p>
            </div>
            <span class="chip" :class="item.status === 'installed' ? 'good' : item.status === 'unchecked' ? 'neutral' : 'warn'">{{ statuses[item.status] }}</span>
          </div>
        </div>
        <p v-else class="empty-copy">{{ checking ? 'Đang kiểm tra các thành phần trên máy này…' : 'Chạy kiểm tra để xem máy đã có gì và còn thiếu gì.' }}</p>
        <div class="panel-actions">
          <button class="btn" :disabled="busy" @click="$emit('settings')"><StudioIcon name="gear" :size="17" /> Đường dẫn và mô hình</button>
        </div>
        <div class="setup-guide">
          <p><strong>Đã cài:</strong> ứng dụng tìm thấy và kiểm tra được thành phần cần dùng.</p>
          <p><strong>Chưa kiểm tra:</strong> cần chuẩn bị thành phần phía trước, chẳng hạn Python hoặc môi trường riêng, để kiểm tra tiếp.</p>
          <p>Đã cài công cụ ở vị trí riêng? Chọn <strong>Đường dẫn và mô hình</strong>, rồi kiểm tra lại.</p>
        </div>
        </div>
      </details>
      <details class="panel setup-details">
        <summary><StudioIcon name="cpu" :size="18" /> Phần cứng <span class="details-hint">CPU, bộ nhớ và GPU</span></summary>
        <div class="details-content">
        <dl class="hardware">
          <div><dt>CPU</dt><dd>{{ report?.hardware.cpu || 'Chưa xác định' }}</dd></div>
          <div><dt>RAM</dt><dd>{{ report?.hardware.ram_gb != null ? report.hardware.ram_gb + ' GB' : 'Chưa xác định' }}</dd></div>
          <div><dt>GPU</dt><dd>
            <template v-if="report?.hardware.gpus.length">
              <p v-for="(gpu, index) in report.hardware.gpus" :key="index">{{ gpu.name }}<span v-if="gpu.vram_mb"> ({{ gpu.vram_mb }} MB)</span></p>
            </template>
            <template v-else>Chưa có thông tin GPU</template>
          </dd></div>
          <div><dt>Thiết bị CUDA</dt><dd>{{ report?.hardware.cuda_devices ?? 'Chưa xác định' }}</dd></div>
        </dl>
        </div>
      </details>
  </div>
</template>

<style scoped>
.setup-page { display: grid; gap: 16px; max-width: 1040px; margin: 0 auto; padding: 28px; color: var(--text, #172B3A); }
.setup-page-heading { display: flex; justify-content: space-between; align-items: center; gap: 20px; margin-bottom: 8px; }.setup-page-heading h1 { margin: 0 0 8px; font-size: 27px; letter-spacing: -.025em; }.setup-page-heading p:last-child { color: var(--muted, #526579); margin: 0; }
.dependency-setup { padding: 28px; }.dependency-setup > p { max-width: 760px; line-height: 1.6; color: var(--muted, #526579); }.setup-ready { color: #25724C !important; display: flex; align-items: center; gap: 8px; font-weight: 600; }
.setup-details { padding: 0; }.setup-details > summary { padding: 20px 24px; font-size: 15px; font-weight: 650; cursor: pointer; }.setup-details > summary > svg { vertical-align: middle; margin-right: 8px; }.details-hint { margin-left: 10px; font-size: 12px; font-weight: 400; color: var(--muted, #526579); }.details-content { padding: 0 24px 24px; }
.optional-setup { margin-top: 24px; border-top: 1px solid #D9E2E9; padding-top: 18px; }.optional-setup > summary, .installation-logs > summary { cursor: pointer; font-weight: 600; color: var(--accent, #176B87); }.optional-setup .panel-actions { margin-top: 12px; }
.installation-progress { margin-top: 24px; }.setup-log-path { overflow-wrap: anywhere; }.installation-logs { margin-top: 16px; }.job-log { max-height: 320px; overflow: auto; white-space: pre-wrap; user-select: text; }.setup-guide { margin-top: 20px; padding-top: 15px; border-top: 1px solid #D9E2E9; color: var(--muted, #526579); font-size: 12px; line-height: 1.6; }.setup-guide p { margin: 8px 0; }.hardware { margin-bottom: 0; }
.setup-details > summary:focus-visible, .optional-setup > summary:focus-visible, .installation-logs > summary:focus-visible { outline: 3px solid #8AC5D7; outline-offset: 3px; }
@media (max-width: 650px) { .setup-page { padding: 20px; }.setup-page-heading { flex-wrap: wrap; }.dependency-setup { padding: 20px; }.details-hint { display: block; margin: 8px 0 0 22px; } }
</style>
