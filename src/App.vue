<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { isTauri } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import type { UnlistenFn } from '@tauri-apps/api/event'
import StudioIcon from './components/StudioIcon.vue'
import LoadingSpinner from './components/LoadingSpinner.vue'
import type { OperationFeedback } from './loading'
import VideoSource from './components/VideoSource.vue'
import ProcessMonitor from './components/ProcessMonitor.vue'
import SettingsForm from './components/SettingsForm.vue'
import SystemCheck from './components/SystemCheck.vue'
import TranscriptEditor from './components/TranscriptEditor.vue'
import CueComparison from './components/CueComparison.vue'
import TranslationReview from './components/TranslationReview.vue'
import PresentationEditor from './components/PresentationEditor.vue'
import ProjectOptions from './components/ProjectOptions.vue'
import ProjectLibrary from './components/ProjectLibrary.vue'
import WorkflowColumn from './components/WorkflowColumn.vue'
import ProcessingTime from './components/ProcessingTime.vue'
import { columnForStage, columnStatus, stageActionBlock, studioColumns } from './studio'
import type { StudioColumnId } from './studio'
import { jobStatusLabels, segmentReviewWarnings, stages, timestamp } from './workflow'
import { presentationChanged, presentationDefaults, presentationPreviewBlock, presentationValidation } from './presentation'
import type { AlignmentPreview, Presentation } from './presentation'
import { cancelEngine, engine, mediaUrl, pauseEngine, pickArtifact, pickDirectory, pickVideo } from './native'
import { applyDependencySettings, defaultSettings, hasDraftChange, mergeProjectUpdate, mergeSetupLog, migrateSettings, processingBlock, projectOptionsChanged, reconcileDrafts, recordSetupError, sourceEditBlock, stageBlock, voiceModeBlock } from './workflow'
import type { CheckReport, DependencyInstallation, EngineEvent, Job, Metadata, Options, ProjectMode, Segment, Settings, SourceDraft, StageId, VoiceGenderOverride } from './workflow'

const emit = defineEmits<{ startupStatus: [status: 'checking' | 'complete'] }>()
defineProps<{ devPathsLocked?: boolean }>()

const pages = [
  { id: 'home', label: 'Bàn làm việc', icon: 'film', title: 'Bàn làm việc', description: 'Theo dõi video từ lời gốc đến bản lồng tiếng hoàn chỉnh.' },
  { id: 'projects', label: 'Video của tôi', icon: 'folder', title: 'Video của tôi', description: 'Mở lại dự án, tiếp tục xử lý và xem các bản xuất.' },
  { id: 'system', label: 'Thiết lập', icon: 'pulse', title: 'Chuẩn bị để sử dụng', description: 'Ứng dụng tự kiểm tra và chuẩn bị những thành phần cần thiết.' },
  { id: 'settings', label: 'Cài đặt', icon: 'gear', title: 'Cài đặt', description: 'Tùy chọn mặc định và nơi lưu dự án.' },
] as const
type Page = (typeof pages)[number]['id'] | 'processing' | 'editor'
type Activity = 'check' | 'install' | 'select' | 'probe' | 'proxy' | 'voice' | 'run' | 'jobs' | 'edit' | 'export' | 'directory' | 'audio' | 'project' | 'presentation'

const storageKey = 'dubbing.settings.v1'
function loadSettings(): Settings {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || '{}') as Partial<Settings>
    const migrated = migrateSettings(saved, Number(localStorage.getItem('dubbing.settings.version') || 1))
    localStorage.setItem(storageKey, JSON.stringify(migrated))
    localStorage.setItem('dubbing.settings.version', '3')
    return migrated
  } catch {
    return { ...defaultSettings }
  }
}

const settings = ref(loadSettings())
const settingsDraft = ref({ ...settings.value })
const settingsDirty = computed(() => JSON.stringify(settings.value) !== JSON.stringify(settingsDraft.value))
const options = ref<Options>({ source_language: 'auto', target_language: 'vi', voice: '', voice_mode: 'single', speed: 1, style: '', glossary: '' })
const copySource = ref(false)
const mode = ref<ProjectMode>('auto')
const stopAfter = ref<StageId | ''>('')
const selectedStage = ref<StageId>('probe')
const projectSettings = ref<Settings>({ ...settings.value })
const pausing = ref(false)
const resultMedia = ref<{ path: string; url: string; video: boolean } | null>(null)
const deleteConfirm = ref<Job | null>(null)
const report = ref<CheckReport | null>(null)
const tab = ref<Page>('home')
const detailsOpen = ref(false)
const reviewOpen = ref(false)
const reviewError = ref('')
const reviewNotice = ref('')
const activeColumn = ref<StudioColumnId>('video')
const comparisonId = ref('')
const comparisonError = ref('')
const selectedCueId = ref('')
const seekRequest = ref<{ time: number; nonce: number } | null>(null)
const activity = ref<Activity | null>(null)
const operation = ref<OperationFeedback | null>(null)
const busy = computed(() => activity.value !== null)
const ready = computed(() => report.value?.ready ?? false)
const source = ref('')
const metadata = ref<Metadata | null>(null)
const sourceUrl = ref('')
const sourceMediaLoading = ref(false)
const segmentLoadingId = ref('')
const artifactLoadingPath = ref('')
const usingProxy = ref(false)
const videoError = ref(false)
const voiceUrl = ref('')
const segmentAudio = ref<{ id: string; url: string } | null>(null)
const currentJob = ref<Job | null>(null)
let displayedJobId = ''
const jobs = ref<Job[]>([])
const drafts = ref<Record<string, string>>({})
const pendingByJob = new Map<string, Record<string, string>>()
const sourceDrafts = ref<Record<string, SourceDraft>>({})
const pendingSourceByJob = new Map<string, Record<string, SourceDraft>>()
const pendingProjectByJob = new Map<string, { options: Options; settings: Settings }>()
const presentationDraft = ref<Presentation>(presentationDefaults())
const pendingPresentationByJob = new Map<string, Presentation>()
const presentationStart = ref(0)
const presentationMedia = ref<{ url: string; alignment: AlignmentPreview; presentation: Presentation; start: number; audioPath?: string } | null>(null)
const presentationMediaStale = computed(() => {
  const media = presentationMedia.value
  if (!media) return false
  const artifacts = currentJob.value?.artifacts
  const audioPath = media.alignment === 'before' ? artifacts?.alignment_before : artifacts?.dubbed
  return media.start !== presentationStart.value || audioPath !== media.audioPath
    || (media.alignment !== 'before' && currentJob.value?.stages?.align?.status !== 'ready')
    || presentationChanged(presentationDraft.value, media.presentation)
})
const presentationDirty = computed(() => !!currentJob.value && presentationChanged(presentationDraft.value, currentJob.value.presentation))
const previewPresentationBlock = computed(() => presentationPreviewBlock(currentJob.value, presentationStart.value))
const beforeAlignmentPreviewBlock = computed(() => currentJob.value?.artifacts?.alignment_before
  ? presentationPreviewBlock(currentJob.value, presentationStart.value, 'before') : undefined)
const alignmentWarningStart = computed(() => {
  const cue = currentJob.value?.segments.find((item) => item.warning)
  return cue ? Math.max(0, Math.floor((cue.start - 1) * 10) / 10) : undefined
})
const exportReady = computed(() => ready.value || !!(currentJob.value?.artifacts?.dubbed && currentJob.value.stages?.align?.status === 'ready' && currentJob.value.stages?.probe?.status === 'ready'))
const editorDirty = computed(() => currentJob.value?.segments.some((segment) => hasDraftChange(drafts.value[segment.id], segment.translation)) ?? false)
const sourceDirty = computed(() => currentJob.value?.segments.some((segment) => {
  const draft = sourceDrafts.value[segment.id]
  return draft && (draft.text !== segment.text || draft.start !== segment.start || draft.end !== segment.end)
}) ?? false)
const projectDirty = computed(() => !!currentJob.value && (
  projectOptionsChanged(options.value, currentJob.value.options)
  || ['ollama_model', 'whisper_model', 'asr_device', 'translation_device', 'tts_device'].some((key) => projectSettings.value[key as keyof Settings] !== (currentJob.value?.settings?.[key as keyof Settings] ?? settings.value[key as keyof Settings]))
))
const progress = ref(0)
const stage = ref('')
const progressCue = ref<{ stage: string; id: string } | null>(null)
const followColumns = ref(true)
const activeStep = computed(() => studioColumns.find(({ id }) => id === activeColumn.value)!)
const cueStep = computed(() => activeColumn.value === 'source' || activeColumn.value === 'translation' || activeColumn.value === 'voice')
const runningColumn = computed(() => stage.value ? columnForStage(stage.value) : activeColumn.value)
const processMessage = ref('')
const processingSource = ref('')
const logs = ref<string[]>([])
const cancelling = ref(false)
const canCancel = ref(false)
const installation = ref<DependencyInstallation>({
  status: 'idle', progress: 0, message: '', logs: [], error: '', cancelling: false, canCancel: false, logPath: '',
})
const error = ref('')
const hint = ref('')
const unlisten: UnlistenFn[] = []
let disposed = false
let artifactPreviewRequest = 0
let segmentPreviewRequest = 0
let sourceMediaRequest = 0

const activityLabels: Record<Activity, string> = {
  check: 'Đang kiểm tra hệ thống…', install: 'Đang thiết lập…', select: 'Đang chọn video…',
  probe: 'Đang đọc thông tin video…', proxy: 'Đang chuẩn bị bản xem trước…', voice: 'Đang tạo mẫu giọng…',
  run: 'Đang xử lý video…', jobs: 'Đang tải danh sách dự án…', edit: 'Đang lưu thay đổi…',
  export: 'Đang xuất video…', directory: 'Đang chọn thư mục…', audio: 'Đang chuẩn bị âm thanh…',
  project: 'Đang cập nhật dự án…', presentation: 'Đang tạo bản xem thử…',
}
const loadingMessage = computed(() => operation.value?.label || (activity.value ? activityLabels[activity.value] : ''))
function isLoading(action: string, target?: string) {
  return busy.value && operation.value?.action === action && (target === undefined || operation.value.target === target)
}
function isStageLoading(id: StageId) {
  return processing.value && ((operation.value?.action === 'run-stage' || operation.value?.action === 'rerun-stage')
    ? operation.value.target === id : stage.value === id)
}

const basename = (path: string) => path.split(/[\\/]/).at(-1) || path
const filename = computed(() => basename(source.value))
const startBlock = computed(() => processingBlock(report.value, metadata.value, options.value.voice, options.value))

function navigate(page: Page) {
  if (page === 'processing' || page === 'editor') {
    tab.value = 'home'
    if (page === 'editor') focusColumn('translation')
  } else tab.value = page
}

function focusColumn(id: StudioColumnId) {
  activeColumn.value = id
  tab.value = 'home'
}

function chooseWorkspaceStep(id: StudioColumnId) {
  if (processing.value && id !== activeColumn.value) followColumns.value = false
  focusColumn(id)
  const steps = activeStep.value.stages
  if (!processing.value) {
    selectedStage.value = steps.find((step) => currentJob.value?.stages?.[step]?.status !== 'ready') ?? steps[steps.length - 1]!
  }
}

function followWorkspaceStep() {
  followColumns.value = true
  focusColumn(runningColumn.value)
}

function selectCue(segment: Segment) { selectedCueId.value = segment.id }
function seekCue(segment: Segment) {
  selectedCueId.value = segment.id
  seekRequest.value = { time: segment.start, nonce: (seekRequest.value?.nonce ?? 0) + 1 }
}
function rememberSourcePosition(url: string, time: number) {
  if (url === sourceUrl.value) seekRequest.value = { time, nonce: (seekRequest.value?.nonce ?? 0) + 1 }
}
const processing = computed(() => activity.value === 'run' || activity.value === 'export')
const allDirty = computed(() => editorDirty.value || sourceDirty.value || projectDirty.value || presentationDirty.value)
const runDisabledReason = computed(() => {
  if (!currentJob.value) return 'Chọn video để bắt đầu.'
  if (busy.value) return 'Chờ tác vụ hiện tại hoàn tất.'
  if (allDirty.value) return 'Lưu các thay đổi trước khi xử lý.'
  if (currentJob.value.legacy) return 'Chuyển dữ liệu cũ thành dự án trong Chi tiết xử lý.'
  return startBlock.value
})
const activeStageLabel = computed(() => stages.find((item) => item.id === stage.value)?.label || 'Đang xử lý')
const selectedCue = computed(() => currentJob.value?.segments.find((item) => item.id === selectedCueId.value) ?? currentJob.value?.segments[0])
const comparisonCue = computed(() => comparisonId.value
  ? currentJob.value?.segments.find((item) => item.id === comparisonId.value) : undefined)
const comparisonNumber = computed(() => (currentJob.value?.segments.findIndex((item) => item.id === comparisonId.value) ?? -1) + 1)
const translatedCount = computed(() => currentJob.value?.segments.filter((item) => typeof item.translation === 'string').length ?? 0)
const speechCount = computed(() => currentJob.value?.segments.filter((item) => !!item.audio_path).length ?? 0)
const reviewCount = computed(() => currentJob.value?.segments.filter((segment) => segmentReviewWarnings(segment, currentJob.value?.options).length > 0).length ?? 0)
function rerun(id: StageId) { return currentJob.value?.stages?.[id]?.status === 'ready' }
function runBlock(id: StageId) { return stageActionBlock(currentJob.value, id, ready.value, exportReady.value, busy.value, allDirty.value, rerun(id)) }
function openDetails(id?: StageId) { if (id) selectStage(id); reviewOpen.value = false; detailsOpen.value = true }
function closeDetails() { detailsOpen.value = false }
function openReview() {
  if (!currentJob.value) return
  reviewError.value = ''
  reviewNotice.value = ''
  detailsOpen.value = false
  followColumns.value = false
  reviewOpen.value = true
}
function closeReview() { reviewOpen.value = false }
function reviewSource(segment: Segment) { selectCue(segment); closeReview(); chooseWorkspaceStep('source') }
function showEditor() { closeDetails(); chooseWorkspaceStep('translation') }
function openBoard() { closeDetails(); chooseWorkspaceStep('video') }
function openComparison(segment: Segment) {
  if (processing.value) followColumns.value = false
  comparisonError.value = ''
  comparisonId.value = segment.id
}
function closeComparison() {
  comparisonId.value = ''
  segmentPreviewRequest++
  segmentLoadingId.value = ''
  segmentAudio.value = null
}
function openCueInVideo(segment: Segment) {
  closeComparison()
  seekCue(segment)
  chooseWorkspaceStep('video')
}
watch(() => currentJob.value?.id, () => { selectedCueId.value = currentJob.value?.segments[0]?.id || ''; seekRequest.value = null; progressCue.value = null; followColumns.value = true; comparisonId.value = ''; reviewOpen.value = false; reviewError.value = ''; reviewNotice.value = '' })
watch(() => currentJob.value?.id, () => {
  artifactPreviewRequest++; segmentPreviewRequest++; sourceMediaRequest++
  sourceMediaLoading.value = false; segmentLoadingId.value = ''; artifactLoadingPath.value = ''
}, { flush: 'sync' })
watch(() => currentJob.value?.segments, (segments) => {
  if (!segments?.some((item) => item.id === selectedCueId.value)) selectedCueId.value = segments?.[0]?.id || ''
})

function errorMessage(cause: unknown) {
  return typeof cause === 'string' ? cause : cause instanceof Error ? cause.message : 'Đã xảy ra lỗi khi chạy tác vụ.'
}

async function perform(kind: Activity, task: () => Promise<void>, feedback?: OperationFeedback) {
  if (busy.value) return
  activity.value = kind
  operation.value = feedback ?? { action: kind, label: activityLabels[kind] }
  error.value = ''
  hint.value = ''
  try {
    await task()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    activity.value = null
    operation.value = null
  }
}

async function loadHistory() {
  jobs.value = await engine(settings.value, 'list_jobs', {})
}

async function checkSystem(openHomeWhenReady = false) {
  await perform('check', async () => {
    if (report.value) report.value = { ...report.value, ready: false, model_choices: undefined }
    if (!isTauri()) {
      hint.value = 'Mở ứng dụng bằng Tauri để kiểm tra máy và xử lý video.'
      return
    }
    report.value = await engine(settings.value, 'check', {})
    installation.value = mergeSetupLog(installation.value, report.value.setup_log, report.value.ready)
    const voices = report.value.voices
    if (!voices.some((voice) => voice.id === options.value.voice)) options.value.voice = voices[0]?.id ?? ''
    voiceUrl.value = ''
    try {
      await loadHistory()
    } catch (cause) {
      if (ready.value) error.value = errorMessage(cause)
    }
    if (ready.value) {
      localStorage.setItem('dubbing.seenSystemCheck', 'yes')
      if (openHomeWhenReady && tab.value === 'system') navigate('home')
    }
  })
}

function installDependencies() {
  if (!isTauri() || !report.value) return
  void perform('install', async () => {
    installation.value = {
      status: 'running', progress: 0, message: 'Đang chuẩn bị cài đặt', logs: [], error: '', cancelling: false, canCancel: false,
      logPath: report.value?.setup_log?.path || installation.value.logPath,
    }
    navigate('system')
    try {
      const installed = await engine(settings.value, 'install_dependencies', {})
      installation.value.canCancel = false
      settings.value = applyDependencySettings(settings.value, installed.settings_patch)
      settingsDraft.value = applyDependencySettings(settingsDraft.value, installed.settings_patch)
      localStorage.setItem(storageKey, JSON.stringify(settings.value))
      report.value = installed
      const voices = installed.voices
      if (!voices.some((voice) => voice.id === options.value.voice)) options.value.voice = voices[0]?.id ?? ''
      voiceUrl.value = ''
      if (installed.ready) installation.value.progress = 100
      installation.value.status = installed.ready ? 'completed' : 'failed'
      installation.value.message = installed.ready
        ? 'Cài đặt hoàn tất. Hệ thống sẵn sàng lồng tiếng.'
        : 'Đã cài đặt. Một số thành phần cần được kiểm tra lại.'
      installation.value = mergeSetupLog(installation.value, installed.setup_log, installed.ready)
      if (installed.ready) localStorage.setItem('dubbing.seenSystemCheck', 'yes')
    } catch (cause) {
      installation.value = recordSetupError(installation.value, errorMessage(cause), installation.value.cancelling)
      try {
        installation.value = mergeSetupLog(installation.value, await engine(settings.value, 'get_setup_log', {}), false)
      } catch { /* Keep the live log if reading its persisted copy fails. */ }
      try {
        report.value = await engine(settings.value, 'check', {})
        installation.value = mergeSetupLog(installation.value, report.value.setup_log, report.value.ready)
      } catch {
        if (report.value) report.value = { ...report.value, ready: false }
      }
      if (installation.value.status !== 'cancelled' && !report.value?.ready) throw cause
    } finally {
      installation.value.cancelling = false
      installation.value.canCancel = false
    }
  })
}

async function cancelInstallation() {
  if (activity.value !== 'install' || !installation.value.canCancel || installation.value.cancelling) return
  installation.value.cancelling = true
  try {
    await cancelEngine()
  } catch (cause) {
    installation.value.error = errorMessage(cause)
    installation.value.cancelling = false
  }
}

async function inspectSource(path: string) {
  navigate('home')
  if (currentJob.value) rememberDrafts(currentJob.value)
  currentJob.value = null
  drafts.value = {}
  sourceDrafts.value = {}
  source.value = path
  metadata.value = null
  sourceUrl.value = ''
  usingProxy.value = false
  videoError.value = false
  activity.value = 'probe'
  operation.value = { action: 'inspect-video', label: activityLabels.probe }
  const job = await engine(settings.value, 'create_project', { source: path, options: { ...options.value, fit_speech_to_cues: false }, copy_source: copySource.value, prepare_subtitles: true })
  showJob(job)
  focusColumn('video')
  await loadSourceMedia(job)
  source.value = job.source
  metadata.value = job.metadata ?? await engine(settings.value, 'probe', { source: path })
  selectedStage.value = 'probe'
}

function chooseVideo() {
  void perform('select', async () => {
    const path = await pickVideo()
    if (path) await inspectSource(path)
  }, { action: 'choose-video', label: 'Đang chọn video…' })
}

function preparePreview() {
  void perform('proxy', async () => {
    const job = currentJob.value
    const { path } = await engine(settings.value, 'prepare_preview', { source: source.value, job_id: job?.artifacts?.subtitle_clean_source ? job.id : undefined })
    sourceUrl.value = await mediaUrl(path)
    usingProxy.value = true
    videoError.value = false
  }, { action: 'prepare-proxy', label: 'Đang chuẩn bị bản xem trước…' })
}

function setVoiceMode(mode: 'single' | 'gender') {
  options.value.voice_mode = mode
  voiceUrl.value = ''
  if (mode === 'gender') {
    const voices = report.value?.voices || []
    if (!voices.some((voice) => voice.id === options.value.male_voice)) options.value.male_voice = voices.find((voice) => voice.gender === 'male')?.id || ''
    if (!voices.some((voice) => voice.id === options.value.female_voice)) options.value.female_voice = voices.find((voice) => voice.gender === 'female')?.id || ''
  }
}

function previewVoice(voice = options.value.voice) {
  if (!ready.value || !voice) return
  void perform('voice', async () => {
    voiceUrl.value = ''
    const { speed } = options.value
    const { path } = await engine(settings.value, 'preview_voice', { voice, speed })
    voiceUrl.value = await mediaUrl(path)
  }, { action: 'preview-voice', target: voice, label: 'Đang tạo mẫu giọng…' })
}

function rememberDrafts(job: Job) {
  if (projectDirty.value) pendingProjectByJob.set(job.id, { options: { ...options.value }, settings: { ...projectSettings.value } })
  else pendingProjectByJob.delete(job.id)
  if (presentationChanged(presentationDraft.value, job.presentation)) pendingPresentationByJob.set(job.id, presentationDefaults(presentationDraft.value))
  else pendingPresentationByJob.delete(job.id)
  const changed = job.segments.filter((segment) => hasDraftChange(drafts.value[segment.id], segment.translation))
  if (changed.length) {
    pendingByJob.set(job.id, Object.fromEntries(changed.map((segment) => [segment.id, drafts.value[segment.id]!])))
  } else {
    pendingByJob.delete(job.id)
  }
  pendingSourceByJob.set(job.id, Object.fromEntries(job.segments.flatMap((segment) => {
    const draft = sourceDrafts.value[segment.id]
    return draft && (draft.text !== segment.text || draft.start !== segment.start || draft.end !== segment.end) ? [[segment.id, draft]] : []
  })))
}

function storeJob(job: Job) {
  const old = currentJob.value
  const keepPresentation = old?.id === job.id && presentationChanged(presentationDraft.value, old.presentation)
  if (old && old.id !== job.id) rememberDrafts(old)
  if (old?.id === job.id) job = mergeProjectUpdate(old, job)
  if (old?.id !== job.id) {
    presentationDraft.value = presentationDefaults(pendingPresentationByJob.get(job.id) ?? job.presentation)
    presentationStart.value = 0
    presentationMedia.value = null
  } else if (!keepPresentation) presentationDraft.value = presentationDefaults(job.presentation)
  const existing = old?.id === job.id ? drafts.value : pendingByJob.get(job.id)
  drafts.value = reconcileDrafts(old?.id === job.id ? old.segments : [], job.segments, existing ?? {})
  const savedSource = old?.id === job.id ? sourceDrafts.value : pendingSourceByJob.get(job.id)
  const previousSource = new Map(old?.id === job.id ? old.segments.map((segment) => [segment.id, segment]) : [])
  sourceDrafts.value = Object.fromEntries(job.segments.map((segment) => {
    const previous = previousSource.get(segment.id)
    const draft = savedSource?.[segment.id]
    const dirty = draft && (!previous || draft.text !== previous.text || draft.start !== previous.start || draft.end !== previous.end)
    return [segment.id, dirty ? draft : { text: segment.text, start: segment.start, end: segment.end }]
  }))
  currentJob.value = job
  const index = jobs.value.findIndex((item) => item.id === job.id)
  if (index < 0) jobs.value.unshift(job)
  else jobs.value[index] = job
}

function showJob(job: Job) {
  const changedProject = currentJob.value?.id !== job.id
  if (!changedProject && currentJob.value && displayedJobId === job.id) rememberDrafts(currentJob.value)
  storeJob(job)
  if (changedProject) {
    activeColumn.value = job.status === 'completed' ? 'result' : columnForStage(job.stage)
    usingProxy.value = false
    videoError.value = false
    sourceUrl.value = ''
    selectedCueId.value = job.segments[0]?.id || ''
    seekRequest.value = null
  }
  segmentAudio.value = null
  stage.value = job.stage
  progress.value = job.status === 'completed' ? 100 : 0
  processMessage.value = ''
  logs.value = job.logs ? [...job.logs] : []
  processingSource.value = job.source
  source.value = job.source
  metadata.value = job.metadata ?? null
  const projectDraft = pendingProjectByJob.get(job.id)
  const savedOptions = projectDraft?.options ?? job.options
  options.value = { ...savedOptions, target_language: savedOptions.target_language ?? 'vi' }
  mode.value = job.mode ?? 'auto'
  projectSettings.value = projectDraft?.settings ? { ...projectDraft.settings } : { ...settings.value, ...job.settings }
  displayedJobId = job.id
  resultMedia.value = null
  selectedStage.value = (['probe', 'extract', 'transcribe', 'translate', 'synthesize', 'align', 'mux'].includes(job.stage) ? job.stage : 'probe') as StageId
}

async function loadSourceMedia(job: Job) {
  const request = ++sourceMediaRequest
  sourceMediaLoading.value = true
  usingProxy.value = false
  sourceUrl.value = ''
  videoError.value = false
  try {
    const url = await mediaUrl(job.artifacts?.subtitle_clean_source ?? job.source)
    if (request === sourceMediaRequest && currentJob.value?.id === job.id && currentJob.value.source === job.source) sourceUrl.value = url
  } catch {
    if (request === sourceMediaRequest && currentJob.value?.id === job.id) videoError.value = true
  } finally {
    if (request === sourceMediaRequest && currentJob.value?.id === job.id) sourceMediaLoading.value = false
  }
}

function openJob(job: Job) {
  void perform('jobs', async () => {
    showJob(await engine(settings.value, 'get_job', { job_id: job.id }))
    navigate('processing')
    if (currentJob.value) await loadSourceMedia(currentJob.value)
  }, { action: 'open-project', target: job.id, label: 'Đang mở dự án…' })
}

function refreshHistory() {
  void perform('jobs', loadHistory, { action: 'refresh-projects', label: 'Đang tải danh sách dự án…' })
}

function freezePreviousTiming(job: Job) {
  if (job.timing?.status === 'running') storeJob({ ...job, timing: { ...job.timing, active_since: null } })
}

function processVideo(_retry = false) {
  const saved = currentJob.value
  if (!ready.value || !saved || editorDirty.value || sourceDirty.value || projectDirty.value || presentationDirty.value) return
  const voiceBlock = saved.stages?.synthesize?.status === 'ready' ? '' : voiceModeBlock(report.value, saved.options)
  if (voiceBlock) { hint.value = voiceBlock; return }
  if (mode.value === 'manual') { navigate('processing'); runStage(selectedStage.value); return }
  void perform('run', async () => {
    followColumns.value = true
    freezePreviousTiming(saved)
    segmentAudio.value = null
    processingSource.value = saved?.source || source.value
    progress.value = 0
    stage.value = ''
    progressCue.value = null
    processMessage.value = 'Đang khởi động engine'
    logs.value = []
    cancelling.value = false
    canCancel.value = false
    pausing.value = false
    navigate('processing')
    try {
      const verify_packets = settings.value.verify_packets
      const job = await engine(settings.value, 'run', { job_id: saved.id, verify_packets, mode: mode.value, ...(stopAfter.value ? { stop_after: stopAfter.value } : {}) })
      canCancel.value = false
      showJob(job)
      if (job.status === 'completed' && followColumns.value) activeColumn.value = 'result'
    } catch (cause) {
      canCancel.value = false
      processMessage.value = cancelling.value ? 'Đã gửi yêu cầu hủy xử lý.' : 'Tác vụ đã dừng.'
      try {
        await loadHistory()
        const resumed = jobs.value.find((item) => item.id === saved.id)
        if (resumed) showJob(await engine(settings.value, 'get_job', { job_id: resumed.id }))
      } catch {
        // Keep the engine failure even if the checkpoint cannot be reopened.
      }
      if (currentJob.value?.status !== 'cancelled') throw cause
      hint.value = 'Đã hủy xử lý. Có thể mở lại công việc để tiếp tục.'
    } finally {
      cancelling.value = false
      pausing.value = false
    }
  })
}

async function cancel() {
  if (!canCancel.value || cancelling.value || (activity.value !== 'run' && activity.value !== 'export' && activity.value !== 'presentation')) return
  cancelling.value = true
  try {
    await cancelEngine()
  } catch (cause) {
    error.value = errorMessage(cause)
    cancelling.value = false
  }
}

async function pause() {
  if (pausing.value || cancelling.value || (activity.value !== 'run' && activity.value !== 'export')) return
  pausing.value = true
  try {
    await pauseEngine()
    hint.value = 'Đang chờ nhóm hoặc đoạn hiện tại hoàn tất và lưu trước khi tạm dừng.'
  } catch (cause) {
    error.value = errorMessage(cause)
    pausing.value = false
  }
}

function runStage(id: StageId, force = false) {
  const job = currentJob.value
  if (!job || !(id === 'mux' ? exportReady.value : ready.value) || editorDirty.value || sourceDirty.value || projectDirty.value || presentationDirty.value) return
  const voiceBlock = id === 'synthesize' ? voiceModeBlock(report.value, job.options) : ''
  if (voiceBlock) { hint.value = voiceBlock; return }
  const blocked = stageBlock(job, id, force)
  if (blocked) { hint.value = blocked; return }
  void perform('run', async () => {
    freezePreviousTiming(job)
    selectedStage.value = id
    stage.value = id
    progressCue.value = null
    progress.value = 0
    logs.value = []
    processMessage.value = 'Đang chuẩn bị chạy bước đã chọn'
    canCancel.value = true
    cancelling.value = false
    pausing.value = false
    resultMedia.value = null
    navigate('processing')
    try {
      const updated = await engine(settings.value, 'run_stage', { job_id: job.id, stage: id, force, verify_packets: settings.value.verify_packets })
      storeJob(updated)
      processMessage.value = updated.status === 'paused' ? 'Đã lưu và tạm dừng.' : 'Đã lưu kết quả bước này.'
    } catch (cause) {
      try { storeJob(await engine(settings.value, 'get_job', { job_id: job.id })) } catch { /* Preserve the original stage error. */ }
      if (currentJob.value?.status !== 'cancelled') throw cause
    } finally {
      canCancel.value = false
      cancelling.value = false
      pausing.value = false
    }
  }, { action: force ? 'rerun-stage' : 'run-stage', target: id, label: `Đang ${stages.find((item) => item.id === id)?.label.toLocaleLowerCase('vi') || 'xử lý bước'}…` })
}

function updateProject(nextMode?: ProjectMode) {
  const job = currentJob.value
  if (!job) return
  void perform('project', async () => {
    const patch = nextMode ? { mode: nextMode } : {
      options: { ...options.value },
      settings: {
        ollama_model: projectSettings.value.ollama_model,
        whisper_model: projectSettings.value.whisper_model,
        asr_device: projectSettings.value.asr_device,
        translation_device: projectSettings.value.translation_device,
        tts_device: projectSettings.value.tts_device,
      },
    }
    const updated = await engine(settings.value, 'update_project', { job_id: job.id, ...patch })
    storeJob(updated)
    if (nextMode) mode.value = nextMode
    else {
      pendingProjectByJob.delete(job.id)
      options.value = { ...updated.options }
      projectSettings.value = { ...settings.value, ...updated.settings }
      hint.value = 'Đã lưu tùy chọn. Các bước bị ảnh hưởng được đánh dấu cần cập nhật.'
    }
  }, { action: nextMode ? 'save-mode' : 'save-options', target: job.id, label: nextMode ? 'Đang đổi chế độ…' : 'Đang lưu tùy chọn…' })
}

function saveAlignmentPreference(event: Event) {
  const input = event.target as HTMLInputElement
  const enabled = input.checked
  const job = currentJob.value
  input.checked = job?.options.fit_speech_to_cues === true
  if (!job || job.legacy || enabled === input.checked) return
  return perform('project', async () => {
    const updated = await engine(settings.value, 'update_project', {
      job_id: job.id, options: { fit_speech_to_cues: enabled },
    })
    storeJob(updated)
    options.value.fit_speech_to_cues = updated.options.fit_speech_to_cues ?? false
    if (updated.stages?.align?.status === 'stale') {
      resultMedia.value = null
      hint.value = 'Đã lưu. Đồng bộ lại trong cột Kết quả để xem bản sau điều chỉnh.'
    }
  }, { action: 'save-alignment', target: job.id, label: 'Đang lưu tùy chọn đồng bộ…' })
}

function savePresentation() {
  const job = currentJob.value
  if (!job || !presentationDirty.value) return
  const blocked = presentationValidation(presentationDraft.value)
  if (blocked) { error.value = blocked; return }
  const presentation = presentationDefaults(presentationDraft.value)
  void perform('project', async () => {
    const updated = await engine(settings.value, 'update_project', { job_id: job.id, presentation })
    storeJob(updated)
    presentationDraft.value = presentationDefaults(updated.presentation)
    pendingPresentationByJob.delete(job.id)
    hint.value = 'Đã lưu âm lượng và phụ đề của dự án.'
  }, { action: 'save-presentation', target: job.id, label: 'Đang lưu âm lượng và phụ đề…' })
}

function previewPresentation(alignment: AlignmentPreview = 'current') {
  const job = currentJob.value
  if (!job) return
  const blocked = presentationValidation(presentationDraft.value) || presentationPreviewBlock(job, presentationStart.value, alignment)
  if (blocked) { hint.value = blocked; return }
  const presentation = presentationDefaults(presentationDraft.value)
  const start = presentationStart.value
  void perform('presentation', async () => {
    canCancel.value = true
    cancelling.value = false
    try {
      const updated = await engine(settings.value, 'preview_presentation', {
        job_id: job.id, presentation, start, duration: 10, ...(alignment === 'before' ? { alignment } : {}),
      })
      storeJob(updated)
      const path = updated.artifacts?.presentation_preview
      if (!path) throw new Error('Chưa tạo được bản xem thử. Hãy thử lại.')
      const audioPath = alignment === 'before' ? updated.artifacts?.alignment_before : updated.artifacts?.dubbed
      presentationMedia.value = { url: await mediaUrl(path), alignment, presentation, start, audioPath }
    } finally {
      canCancel.value = false
      cancelling.value = false
    }
  }, { action: alignment === 'before' ? 'preview-before-alignment' : 'preview-presentation', target: job.id, label: 'Đang tạo bản xem thử…' })
}

function editSource(segment: Segment) {
  const job = currentJob.value
  const draft = sourceDrafts.value[segment.id]
  if (!job || !draft) return
  const blocked = sourceEditBlock(draft, job.metadata?.duration)
  if (blocked) { error.value = blocked; return }
  void perform('edit', async () => {
    const updated = await engine(settings.value, 'edit_source_segment', { job_id: job.id, segment_id: segment.id, ...draft, text: draft.text.trim() })
    storeJob(updated)
    const saved = updated.segments.find((item) => item.id === segment.id)
    if (saved) sourceDrafts.value[segment.id] = { text: saved.text, start: saved.start, end: saved.end }
    segmentAudio.value = null
  }, { action: 'save-source', target: segment.id, label: 'Đang lưu lời gốc và thời gian…' })
}

function importArtifact(id: 'extract' | 'transcribe' | 'translate' | 'synthesize', segmentId?: string) {
  const job = currentJob.value
  if (!job || editorDirty.value || sourceDirty.value) return
  void perform('project', async () => {
    const kind = id === 'extract' || id === 'synthesize' ? 'audio' : id === 'transcribe' ? 'transcript' : 'translation'
    const path = await pickArtifact(kind)
    if (!path) return
    storeJob(await engine(settings.value, 'import_artifact', { job_id: job.id, stage: id, path, ...(segmentId ? { segment_id: segmentId } : {}) }))
    resultMedia.value = null
    segmentAudio.value = null
    hint.value = 'Đã nhập và kiểm tra tệp. Xem kết quả trước khi chạy bước tiếp theo.'
  }, { action: `import-${id}`, target: segmentId || id, label: 'Đang chọn và nhập tệp…' })
}

function selectStage(id: StageId) {
  selectedStage.value = id
  resultMedia.value = null
}

async function previewArtifact(path: string) {
  if (artifactLoadingPath.value === path) return
  const jobId = currentJob.value?.id
  const request = ++artifactPreviewRequest
  artifactLoadingPath.value = path
  try {
    const url = await mediaUrl(path)
    if (currentJob.value?.id === jobId && request === artifactPreviewRequest) resultMedia.value = { path, url, video: /\.(mp4|mkv|mov|webm)$/i.test(path) }
  } catch (cause) { if (currentJob.value?.id === jobId && request === artifactPreviewRequest) error.value = errorMessage(cause) }
  finally { if (currentJob.value?.id === jobId && request === artifactPreviewRequest) artifactLoadingPath.value = '' }
}

type ProjectAction = 'open_project_folder' | 'open_project_output' | 'forget_project' | 'delete_project' | 'clean_project'
function manageProject(action: ProjectAction, confirmed = false, target: Job | null = currentJob.value) {
  if (busy.value) return
  const job = action === 'delete_project' && confirmed ? deleteConfirm.value : target
  if (!job) return
  if (action === 'delete_project' && !confirmed) { deleteConfirm.value = job; return }
  deleteConfirm.value = null
  void perform('project', async () => {
    await engine(settings.value, action, { job_id: job.id })
    if (action === 'forget_project' || action === 'delete_project') {
      jobs.value = jobs.value.filter((item) => item.id !== job.id)
      if (action === 'delete_project') {
        pendingByJob.delete(job.id)
        pendingSourceByJob.delete(job.id)
        pendingProjectByJob.delete(job.id)
        pendingPresentationByJob.delete(job.id)
      } else if (currentJob.value?.id === job.id) rememberDrafts(job)
      if (currentJob.value?.id === job.id) {
        currentJob.value = null
        source.value = ''
        processingSource.value = ''
        metadata.value = null
        sourceUrl.value = ''
        resultMedia.value = null
        segmentAudio.value = null
        voiceUrl.value = ''
        drafts.value = {}
        sourceDrafts.value = {}
        presentationDraft.value = presentationDefaults()
        presentationMedia.value = null
      }
      hint.value = action === 'delete_project' ? `Đã đưa “${job.title || basename(job.source)}” vào Thùng rác.` : 'Đã gỡ dự án khỏi danh sách. Thư mục vẫn được giữ.'
    } else if (action === 'clean_project') hint.value = 'Đã dọn tệp tạm của dự án.'
  }, { action, target: job.id, label: action === 'delete_project' ? 'Đang đưa dự án vào Thùng rác…' : action === 'clean_project' ? 'Đang dọn tệp tạm…' : action === 'forget_project' ? 'Đang gỡ dự án khỏi danh sách…' : 'Đang mở thư mục…' })
}

function migrateProject() {
  const job = currentJob.value
  if (!job) return
  void perform('project', async () => {
    showJob(await engine(settings.value, 'migrate_project', { job_id: job.id }))
    hint.value = 'Đã sao chép dữ liệu sang thư mục dự án. Dữ liệu cũ được giữ nguyên.'
  }, { action: 'migrate-project', target: job.id, label: 'Đang chuyển dữ liệu dự án…' })
}

function duplicateProject() {
  const jobId = currentJob.value?.id
  void perform('select', async () => {
    const path = await pickVideo()
    if (!path) return
    showJob(await engine(settings.value, 'create_project', { source: path, options: { ...options.value, fit_speech_to_cues: false }, copy_source: copySource.value, new_project: true, prepare_subtitles: true }))
    if (currentJob.value) await loadSourceMedia(currentJob.value)
    navigate('processing')
  }, { action: 'duplicate-project', target: jobId, label: 'Đang tạo dự án riêng…' })
}

function openProject() {
  void perform('project', async () => {
    const path = await pickDirectory()
    if (!path) return
    showJob(await engine(settings.value, 'open_project', { path }))
    navigate('processing')
    if (currentJob.value) await loadSourceMedia(currentJob.value)
  }, { action: 'open-existing-project', label: 'Đang mở thư mục dự án…' })
}

function relinkSource() {
  const job = currentJob.value
  if (!job) return
  void perform('project', async () => {
    const path = await pickVideo()
    if (!path) return
    showJob(await engine(settings.value, 'relink_source', { job_id: job.id, source: path }))
    if (currentJob.value) await loadSourceMedia(currentJob.value)
    hint.value = 'Đã xác minh và liên kết lại đúng video nguồn.'
  }, { action: 'relink-source', target: job.id, label: 'Đang liên kết video nguồn…' })
}

function setSegmentVoice(segment: Segment, gender: VoiceGenderOverride) {
  const job = currentJob.value
  if (!job || busy.value) return
  void perform('project', async () => {
    const updated = await engine(settings.value, 'update_project', { job_id: job.id, voice_overrides: { [segment.id]: gender } })
    if (segmentAudio.value?.id === segment.id) segmentAudio.value = null
    storeJob(updated)
    hint.value = 'Đã lưu giọng của đoạn. Tạo lại giọng để cập nhật âm thanh.'
  }, { action: 'set-segment-voice', target: segment.id, label: 'Đang lưu giọng của đoạn…' })
}

function editSegment(action: 'save' | 'translate' | 'regenerate', segment: Segment) {
  const job = currentJob.value
  if (!job || (action !== 'save' && !ready.value)) return
  const text = drafts.value[segment.id]?.trim() || ''
  if (action !== 'translate' && !text) return
  const args = { job_id: job.id, segment_id: segment.id }
  void perform('edit', async () => {
    if (segmentAudio.value?.id === segment.id) segmentAudio.value = null
    if (action !== 'translate' && text !== segment.translation) {
      const saved = await engine(settings.value, 'edit_segment', { ...args, text })
      storeJob(saved)
      drafts.value[segment.id] = saved.segments.find((item) => item.id === segment.id)?.translation ?? text
    }
    if (action !== 'save') {
      const updated = action === 'translate'
        ? await engine(settings.value, 'retranslate_segment', args)
        : await engine(settings.value, 'regenerate_segment', args)
      storeJob(updated)
      drafts.value[segment.id] = updated.segments.find((item) => item.id === segment.id)?.translation ?? text
    }
  }, { action: action === 'save' ? 'save-translation' : action === 'translate' ? 'translate-segment' : 'regenerate-segment', target: segment.id,
    label: action === 'save' ? 'Đang lưu bản dịch…' : action === 'translate' ? 'Đang dịch lại đoạn…' : 'Đang tạo lại giọng…' })
}

async function saveReviewSegments(segments: Segment[], all = false) {
  const job = currentJob.value
  if (!job || busy.value) return
  reviewError.value = ''
  reviewNotice.value = ''
  const byId = new Map(job.segments.map((segment) => [segment.id, segment]))
  const identities = [...new Set(segments.map((segment) => segment.id))]
  const edits: { id: string; text: string }[] = []
  for (const id of identities) {
    const row = byId.get(id)
    if (!row) { reviewError.value = 'Đoạn cần lưu không còn trong dự án này.'; return }
    const draft = drafts.value[id] ?? row.translation ?? ''
    const text = draft.trim()
    if (!text || text.length > 2000) {
      reviewError.value = `Đoạn ${id}: bản dịch phải có từ 1 đến 2.000 ký tự. Các bản sửa chưa lưu vẫn được giữ.`
      return
    }
    if (hasDraftChange(draft, row.translation) || row.translation_stale || row.translation_needs_review || row.translation_generation_issue || row.translation_error) edits.push({ id, text })
  }
  if (!edits.length) { reviewNotice.value = 'Không có bản sửa cần lưu.'; return }
  await perform('edit', async () => {
    try {
      const edit = edits[0]!
      const updated = all || edits.length > 1
        ? await engine(settings.value, 'edit_segments', { job_id: job.id, edits })
        : await engine(settings.value, 'edit_segment', { job_id: job.id, segment_id: edit.id, text: edit.text })
      if (currentJob.value?.id === job.id) {
        storeJob(updated)
        if (edits.some((item) => item.id === segmentAudio.value?.id)) segmentAudio.value = null
      } else {
        const index = jobs.value.findIndex((item) => item.id === job.id)
        if (index >= 0) jobs.value[index] = mergeProjectUpdate(jobs.value[index]!, updated)
      }
      reviewNotice.value = `Đã lưu ${edits.length}/${edits.length} đoạn.`
      hint.value = reviewNotice.value
    } catch (cause) {
      reviewError.value = `Chưa xác nhận lưu ${edits.length} đoạn: ${errorMessage(cause)}. Các bản sửa vẫn được giữ để thử lại.`
      throw new Error(reviewError.value)
    }
  }, { action: all ? 'save-translations' : 'save-translation', target: all ? job.id : edits[0]!.id,
    label: all ? `Đang lưu 0/${edits.length} đoạn…` : 'Đang lưu bản dịch…' })
}

async function previewSegment(segment: Segment) {
  const path = segment.audio_path
  if (!path || segmentLoadingId.value === segment.id) return
  const jobId = currentJob.value?.id
  const request = ++segmentPreviewRequest
  comparisonError.value = ''
  segmentLoadingId.value = segment.id
  try {
    segmentAudio.value = null
    const url = await mediaUrl(path)
    if (currentJob.value?.id === jobId && request === segmentPreviewRequest) segmentAudio.value = { id: segment.id, url }
  } catch (cause) {
    if (currentJob.value?.id === jobId && request === segmentPreviewRequest) {
      if (comparisonId.value === segment.id) comparisonError.value = errorMessage(cause)
      else error.value = errorMessage(cause)
    }
  } finally { if (currentJob.value?.id === jobId && request === segmentPreviewRequest) segmentLoadingId.value = '' }
}

function exportJob() {
  const job = currentJob.value
  if (!job || !exportReady.value || editorDirty.value || sourceDirty.value || projectDirty.value || presentationDirty.value) return
  void perform('export', async () => {
    freezePreviousTiming(job)
    progress.value = 0
    stage.value = ''
    progressCue.value = null
    processMessage.value = 'Đang chuẩn bị xuất video'
    processingSource.value = job.source
    logs.value = []
    cancelling.value = false
    canCancel.value = false
    pausing.value = false
    navigate('processing')
    try {
      const updated = await engine(settings.value, 'export', { job_id: job.id, verify_packets: settings.value.verify_packets })
      canCancel.value = false
      showJob(updated)
      if (updated.status === 'completed') focusColumn('result')
    } catch (cause) {
      canCancel.value = false
      try {
        showJob(await engine(settings.value, 'get_job', { job_id: job.id }))
      } catch {
        // Report the export failure even if the checkpoint cannot be reopened.
      }
      throw cause
    } finally {
      cancelling.value = false
      pausing.value = false
    }
  })
}

function chooseDirectory(target: 'output_dir' | 'projects_dir' = 'output_dir') {
  void perform('directory', async () => {
    const path = await pickDirectory()
    if (path) settingsDraft.value[target] = path
  }, { action: 'choose-directory', target, label: 'Đang chọn thư mục…' })
}

function saveSettings() {
  if (busy.value || !settingsDirty.value) return
  const next = { ...settingsDraft.value }
  const environmentChanged = (Object.keys(next) as (keyof Settings)[]).some((key) =>
    key !== 'projects_dir' && key !== 'verify_packets' && next[key] !== settings.value[key],
  )
  localStorage.setItem(storageKey, JSON.stringify(next))
  settings.value = next
  if (environmentChanged) {
    navigate('system')
    void checkSystem()
  }
}

function onEngineEvent(payload: EngineEvent) {
  if (payload.type === 'project') {
    if (!currentJob.value || currentJob.value.id === payload.data.id) storeJob(payload.data)
    else {
      const index = jobs.value.findIndex((item) => item.id === payload.data.id)
      if (index >= 0) jobs.value[index] = mergeProjectUpdate(jobs.value[index]!, payload.data)
      else jobs.value.unshift(payload.data)
    }
    return
  }
  if (activity.value === 'install') {
    if (payload.type === 'progress') {
      installation.value.progress = Math.max(0, Math.min(100, payload.progress))
      installation.value.message = payload.message
      installation.value.canCancel = payload.progress < 100
    }
    installation.value.logs.push(payload.message)
    if (installation.value.logs.length > 500) installation.value.logs.shift()
    return
  }
  if (activity.value !== 'run' && activity.value !== 'export') return
  if (payload.type === 'progress') {
    canCancel.value = payload.progress < 100
    progress.value = Math.max(0, Math.min(100, payload.progress))
    if (stage.value !== payload.stage) progressCue.value = null
    stage.value = payload.stage
    if (operation.value?.action === 'run' && followColumns.value && stages.some((step) => step.id === payload.stage)) {
      activeColumn.value = columnForStage(payload.stage)
    }
    if (['translate', 'synthesize'].includes(payload.stage) && typeof payload.segment_id === 'string'
      && currentJob.value?.segments.some((segment) => segment.id === payload.segment_id)) {
      progressCue.value = { stage: payload.stage, id: payload.segment_id }
    }
    processMessage.value = payload.message
  }
  if (payload.type === 'log' || payload.type === 'progress') {
    logs.value.push(payload.message)
    if (logs.value.length > 500) logs.value.shift()
  }
}

async function bind<T>(event: string, receive: (payload: T) => void) {
  const stop = await listen<T>(event, ({ payload }) => receive(payload))
  if (disposed) stop()
  else unlisten.push(stop)
}

onMounted(async () => {
  const desktop = isTauri()
  try {
    if (desktop) {
      await Promise.all([
        bind<EngineEvent>('engine-event', onEngineEvent),
        bind<string>('video-dropped', (path) => {
          if (busy.value) hint.value = 'Chờ tác vụ hiện tại hoàn tất trước khi đổi video.'
          else void perform('probe', () => inspectSource(path))
        }),
        bind<string>('video-drop-error', (message) => { error.value = message }),
      ])
    }
    if (disposed) return
    const returning = localStorage.getItem('dubbing.seenSystemCheck') === 'yes'
    if (!returning) tab.value = 'system'
    if (desktop) emit('startupStatus', 'checking')
    await checkSystem(returning)
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    if (!disposed) {
      if (desktop && !ready.value) tab.value = 'system'
      await nextTick()
      if (!disposed) emit('startupStatus', 'complete')
    }
  }
})

onBeforeUnmount(() => {
  disposed = true
  unlisten.forEach((stop) => stop())
})
</script>

<template>
  <div class="studio-app">
    <header class="app-bar">
      <a class="brand" href="#" aria-label="AI Video Dubbing — bàn làm việc" @click.prevent="navigate('home')">
        <span class="brand-mark"><StudioIcon name="wave" :size="23" /></span>
        <strong>AI Video Dubbing</strong>
      </a>
      <nav class="app-navigation" aria-label="Khu vực làm việc">
        <button v-for="page in pages" :key="page.id" type="button" :aria-current="tab === page.id ? 'page' : undefined" @click="navigate(page.id)">
          <StudioIcon :name="page.icon" :size="17" /><span>{{ page.label }}</span>
          <i v-if="page.id === 'home' && processing" class="running-dot" aria-label="Đang xử lý"></i>
        </button>
      </nav>
      <button type="button" class="chip system-chip" :class="{ good: ready, warn: !ready }" :aria-busy="activity === 'check' || activity === 'install'" @click="navigate('system')">
        <LoadingSpinner v-if="activity === 'check' || activity === 'install'" :size="13" /><span v-else class="status-dot" aria-hidden="true"></span>
        {{ activity === 'install' ? 'Đang thiết lập' : ready ? 'Sẵn sàng' : activity === 'check' ? 'Đang kiểm tra' : 'Cần thiết lập' }}
      </button>
    </header>

    <div class="app-feedback">
      <div v-if="error || hint" :role="error ? 'alert' : 'status'" class="notice app-notice" :class="{ error: error, info: !error }">
        <StudioIcon :name="error ? 'alert' : 'check'" :size="18" /><span>{{ error || hint }}</span>
        <button class="plain-icon" type="button" aria-label="Đóng thông báo" @click="error = ''; hint = ''"><StudioIcon name="close" :size="17" /></button>
      </div>
      <div v-if="busy && !processing" class="operation-feedback" role="status" aria-live="polite" aria-atomic="true" :data-operation="operation?.action"><LoadingSpinner /><span>{{ loadingMessage }}</span></div>
    </div>

    <main v-if="tab === 'home'" class="board-workspace">
      <section class="project-toolbar" aria-label="Điều khiển dự án">
        <div class="project-identity">
          <span class="project-eyebrow">{{ currentJob ? 'Dự án đang mở' : 'Lồng tiếng tiếng Việt' }}</span>
          <h1 :title="currentJob?.title || filename">{{ currentJob?.title || filename || 'Bắt đầu với một video' }}</h1>
          <div class="project-state">
            <span v-if="currentJob" class="chip" :class="processing ? 'active' : currentJob.status === 'failed' ? 'error' : currentJob.output ? 'good' : 'neutral'">{{ processing ? 'Đang xử lý' : jobStatusLabels[currentJob.status] }}</span>
            <span v-if="allDirty" class="micro warn-text" :title="runDisabledReason">Có thay đổi chưa lưu</span>
            <span v-else-if="currentJob && !busy && runDisabledReason" class="micro" :title="runDisabledReason">{{ runDisabledReason }}</span>
            <span v-else-if="currentJob" class="micro"><StudioIcon name="check" :size="13" /> Kết quả đã lưu trong dự án</span>
            <span v-else class="micro">Chọn video, chọn giọng và để ứng dụng xử lý.</span>
          </div>
        </div>
        <div class="project-toolbar-actions">
          <button class="btn" type="button" :disabled="busy" :aria-busy="isLoading('choose-video') || isLoading('inspect-video')" @click="chooseVideo"><LoadingSpinner v-if="isLoading('choose-video') || isLoading('inspect-video')" /><StudioIcon v-else name="file" :size="16" /> {{ isLoading('choose-video') || isLoading('inspect-video') ? loadingMessage : 'Thêm video' }}</button>
          <button v-if="currentJob" class="btn" type="button" @click="openDetails()"><StudioIcon name="activity" :size="16" /> Chi tiết xử lý</button>
          <template v-if="processing">
            <button class="btn primary" :disabled="pausing || cancelling" :aria-busy="pausing" @click="pause"><LoadingSpinner v-if="pausing" /><StudioIcon v-else name="stop" :size="16" /> {{ pausing ? 'Đang lưu để tạm dừng…' : 'Tạm dừng để chỉnh sửa' }}</button>
            <button class="btn danger" :disabled="cancelling || !canCancel" :aria-busy="cancelling" @click="cancel"><LoadingSpinner v-if="cancelling" />{{ cancelling ? 'Đang dừng…' : 'Dừng ngay' }}</button>
          </template>
          <button v-else class="btn primary" type="button" :disabled="!!runDisabledReason" :title="runDisabledReason" @click="processVideo()"><StudioIcon name="play" :size="17" /> {{ mode === 'manual' ? 'Chạy bước đã chọn' : currentJob?.status === 'paused' ? 'Tiếp tục tự động' : 'Chạy tự động' }}</button>
        </div>
      </section>

      <div class="board-context">
        <div class="mode-controls">
          <label>Chế độ <select :value="mode" :disabled="busy || !currentJob || currentJob.legacy" :aria-busy="isLoading('save-mode', currentJob?.id)" @change="updateProject(($event.target as HTMLSelectElement).value as ProjectMode)"><option value="auto">Tự động toàn bộ</option><option value="manual">Từng bước</option></select><LoadingSpinner v-if="isLoading('save-mode', currentJob?.id)" :size="13" /></label>
          <label v-if="mode === 'auto'">Dừng sau <select v-model="stopAfter" :disabled="busy"><option value="">Video hoàn chỉnh</option><option v-for="item in stages.slice(0, -1)" :key="item.id" :value="item.id">{{ item.label }}</option></select></label>
          <button v-else class="text-button" type="button" @click="openDetails(selectedStage)">Bước đang chọn: {{ stages.find(item => item.id === selectedStage)?.label }}</button>
        </div>
        <ProcessingTime v-if="currentJob" :timing="currentJob.timing" :active="processing" compact />
      </div>

      <div v-if="currentJob?.source_available === false" class="notice warn board-alert"><StudioIcon name="alert" :size="18" /><span>Không tìm thấy video gốc. Chọn lại video để tiếp tục.</span><button class="btn small" :disabled="busy" :aria-busy="isLoading('relink-source', currentJob.id)" @click="relinkSource"><LoadingSpinner v-if="isLoading('relink-source', currentJob.id)" :size="14" />{{ isLoading('relink-source', currentJob.id) ? 'Đang liên kết video…' : 'Chọn lại video' }}</button></div>
      <div v-if="currentJob?.source_subtitle_warning" class="notice warn board-alert"><StudioIcon name="alert" :size="18" /><span>{{ currentJob.source_subtitle_warning }}</span></div>
      <div v-if="currentJob?.legacy" class="notice warn board-alert"><StudioIcon name="folder" :size="18" /><span>Dự án từ phiên bản cũ cần được chuyển sang thư mục riêng.</span><button class="btn small" :disabled="busy" :aria-busy="isLoading('migrate-project', currentJob.id)" @click="migrateProject"><LoadingSpinner v-if="isLoading('migrate-project', currentJob.id)" :size="14" />{{ isLoading('migrate-project', currentJob.id) ? 'Đang chuyển dữ liệu…' : 'Chuyển thành dự án' }}</button></div>
      <div v-if="currentJob?.error && !processing" class="notice error board-alert"><StudioIcon name="alert" :size="18" /><span>{{ currentJob.error }}</span><button class="btn small" @click="openDetails()">Xem chi tiết</button></div>

      <nav class="column-navigation" aria-label="Chuyển tới công đoạn">
        <button v-for="(column, index) in studioColumns" :key="column.id" type="button" :aria-current="activeColumn === column.id ? 'step' : undefined" @click="chooseWorkspaceStep(column.id)">
          <span class="column-nav-number" aria-hidden="true">{{ index + 1 }}</span><span>{{ column.title }}</span>
          <LoadingSpinner v-if="columnStatus(currentJob, column.id, stage, processing) === 'running'" :size="14" label="Đang xử lý" />
          <span v-else-if="column.id === 'translation' && reviewCount" class="review-badge" :aria-label="reviewCount + ' đoạn cần xem lại'">{{ reviewCount }}</span>
          <span v-else-if="columnStatus(currentJob, column.id, stage, processing) === 'ready'" class="nav-done" aria-label="Đã có kết quả"><StudioIcon name="check" :size="14" /></span>
        </button>
      </nav>
      <section v-if="processing" class="workspace-progress" aria-label="Tiến độ video">
        <div>
          <p><strong>{{ activeStageLabel }}</strong><span>{{ Math.round(progress) }}%</span></p>
          <progress max="100" :value="progress" :aria-label="activeStageLabel" />
          <p v-if="processMessage" class="micro progress-message" :title="processMessage">{{ processMessage }}</p>
        </div>
        <button v-if="!followColumns || activeColumn !== runningColumn" type="button" class="btn small" @click="followWorkspaceStep">Theo dõi bước đang chạy</button>
      </section>

      <div class="workflow-board">
        <WorkflowColumn :key="cueStep ? 'cues' : activeColumn" :class="{ 'column-split': cueStep }" :id="activeColumn" :title="activeStep.title" :description="activeStep.description" :status="columnStatus(currentJob, activeColumn, stage, processing)">
          <template #summary>
            <div v-if="currentJob?.segments.length && (activeColumn === 'source' || activeColumn === 'translation' || activeColumn === 'voice')" class="column-count">
              <strong>{{ activeColumn === 'source' ? currentJob.segments.length : activeColumn === 'translation' ? translatedCount : speechCount }}</strong>
              <span>{{ activeColumn === 'source' ? 'đoạn lời gốc' : '/ ' + currentJob.segments.length + (activeColumn === 'translation' ? ' đoạn đã dịch' : ' đoạn có giọng') }}</span>
            </div>
          </template>
          <template v-if="activeColumn === 'video'">
            <div class="video-workspace" :class="{ 'with-options': currentJob }">
              <VideoSource :operation="operation" :media-loading="sourceMediaLoading" :filename="filename" :metadata="metadata" :video-url="sourceUrl" :video-error="videoError" :using-proxy="usingProxy" :busy="busy" :probing="activity === 'probe'" :seek-request="seekRequest" compact @pick="chooseVideo" @failed="videoError = true" @proxy="preparePreview" @remember-position="rememberSourcePosition" />
              <div class="video-options">
                <div v-if="currentJob">
                  <h3>Tùy chọn lồng tiếng</h3>
                  <ProjectOptions :operation="operation" v-model="options" v-model:project-settings="projectSettings" :busy="busy" :ready="ready" :report="report" :metadata="metadata" :voice-url="voiceUrl" :activity="activity" @clear-voice="voiceUrl = ''" @preview-voice="previewVoice" @voice-mode="setVoiceMode" @system="navigate('system')" @audio-error="error = 'Không phát được mẫu giọng đọc.'" />
                  <button v-if="projectDirty" class="btn primary column-save" :disabled="busy" :aria-busy="isLoading('save-options', currentJob?.id)" @click="updateProject()"><LoadingSpinner v-if="isLoading('save-options', currentJob?.id)" /><StudioIcon v-else name="check" :size="16" /> {{ isLoading('save-options', currentJob?.id) ? 'Đang lưu tùy chọn…' : 'Lưu tùy chọn' }}</button>
                </div>
                <details class="column-details"><summary>Lưu video và thư mục</summary><label class="checkbox-field"><input v-model="copySource" type="checkbox" :disabled="busy" /><span>Sao chép video gốc khi thêm dự án mới<span class="micro">Giữ một bản riêng trong thư mục dự án.</span></span></label><button v-if="currentJob" class="btn small" :disabled="busy" :aria-busy="isLoading('open_project_folder', currentJob.id)" @click="manageProject('open_project_folder')"><LoadingSpinner v-if="isLoading('open_project_folder', currentJob.id)" /><StudioIcon v-else name="folder" :size="15" /> {{ isLoading('open_project_folder', currentJob.id) ? 'Đang mở thư mục…' : 'Mở thư mục dự án' }}</button></details>
                <div v-if="currentJob?.artifacts?.source_audio" class="column-section"><h3>Âm thanh đã tách</h3><button class="btn small" :disabled="artifactLoadingPath === currentJob.artifacts.source_audio" :aria-busy="artifactLoadingPath === currentJob.artifacts.source_audio" @click="previewArtifact(currentJob.artifacts.source_audio)"><LoadingSpinner v-if="artifactLoadingPath === currentJob.artifacts.source_audio" /><StudioIcon v-else name="volume" :size="15" /> {{ artifactLoadingPath === currentJob.artifacts.source_audio ? 'Đang mở âm thanh…' : 'Nghe âm thanh gốc' }}</button><audio v-if="resultMedia && !resultMedia.video && resultMedia.path === currentJob.artifacts.source_audio" :src="resultMedia.url" controls aria-label="Âm thanh gốc đã tách" /></div>
              </div>
            </div>
          </template>

          <template v-else-if="activeColumn === 'source' || activeColumn === 'translation' || activeColumn === 'voice'">
            <TranscriptEditor :operation="operation" :preview-loading-id="segmentLoadingId" v-model:drafts="drafts" v-model:source-drafts="sourceDrafts" v-model:follow-enabled="followColumns" synchronized-follow :view="activeColumn" :selected-id="selectedCueId" :review-details="activeColumn === 'translation'" embedded :job="currentJob" :busy="busy" :ready="ready" :export-ready="exportReady" :dirty="allDirty" :processing="processing" :active-stage="stage" :progress-id="progressCue?.id" :audio="comparisonCue ? null : segmentAudio" :pausing="pausing"
              @select="selectCue" @seek="seekCue" @compare="openComparison" @open-source="openCueInVideo" @save="editSegment('save', $event)" @translate="editSegment('translate', $event)" @regenerate="editSegment('regenerate', $event)" @preview="previewSegment" @export="exportJob" @save-source="editSource" @import-audio="importArtifact('synthesize', $event.id)" @pause="pause" @voice-gender="setSegmentVoice" @review="openReview" @home="focusColumn('video')" @history="navigate('projects')" @audio-error="error = 'Không phát được âm thanh của đoạn này.'">
              <template v-if="activeColumn === 'voice' && currentJob?.artifacts?.dubbed" #extras>
                <div class="column-section"><h3>Giọng đọc đã đồng bộ</h3><button class="btn small" :disabled="artifactLoadingPath === currentJob.artifacts.dubbed" :aria-busy="artifactLoadingPath === currentJob.artifacts.dubbed" @click="previewArtifact(currentJob.artifacts.dubbed)"><LoadingSpinner v-if="artifactLoadingPath === currentJob.artifacts.dubbed" /><StudioIcon v-else name="volume" :size="15" /> {{ artifactLoadingPath === currentJob.artifacts.dubbed ? 'Đang mở âm thanh…' : 'Nghe toàn bộ' }}</button><audio v-if="resultMedia && !resultMedia.video && resultMedia.path === currentJob.artifacts.dubbed" :src="resultMedia.url" controls aria-label="Giọng đọc đã đồng bộ" /></div>
              </template>
            </TranscriptEditor>
          </template>

          <template v-else>
            <div v-if="currentJob" class="result-workspace">
              <div>
                <div v-if="resultMedia?.video || currentJob.output" class="output-preview">
                  <video v-if="resultMedia?.video" :key="resultMedia.url" class="result-video" :src="resultMedia.url" controls aria-label="Video kết quả" @error="error = 'Không phát được video kết quả.'" />
                  <div v-else-if="currentJob.output" class="output-placeholder"><StudioIcon name="check" :size="30" /><h3>Video đã sẵn sàng</h3><button class="btn primary" :disabled="artifactLoadingPath === currentJob.output" :aria-busy="artifactLoadingPath === currentJob.output" @click="previewArtifact(currentJob.output)"><LoadingSpinner v-if="artifactLoadingPath === currentJob.output" /><StudioIcon v-else name="play" :size="16" /> {{ artifactLoadingPath === currentJob.output ? 'Đang mở video…' : 'Xem video đã xuất' }}</button></div>
                </div>
                <PresentationEditor :operation="operation" :project-id="currentJob.id" v-model="presentationDraft" v-model:start="presentationStart" :busy="busy" :dirty="presentationDirty" :preview-block="previewPresentationBlock" :before-preview-block="beforeAlignmentPreviewBlock" :warning-start="alignmentWarningStart" :duration="currentJob.metadata?.duration || 0" :media="presentationMedia" :media-stale="presentationMediaStale" :rendering="activity === 'presentation'" :cancelling="cancelling" compact @save="savePresentation" @preview="previewPresentation" @cancel="cancel" @media-error="error = 'Không phát được bản xem thử.'" />
              </div>
              <div class="result-notes">
                <p v-if="reviewCount" class="notice warn"><StudioIcon name="alert" :size="17" /><span>{{ reviewCount }} đoạn cần xem lại. Cảnh báo không chặn xuất video.</span></p>
                <button v-if="reviewCount" type="button" class="btn small" aria-haspopup="dialog" @click="openReview">Rà soát lời thoại</button>
                <details v-if="currentJob.warnings?.length" class="column-details"><summary>{{ currentJob.warnings.length }} lưu ý đồng bộ</summary><ul class="plain-list"><li v-for="(warning, warningIndex) in currentJob.warnings" :key="warningIndex">{{ warning }}</li></ul></details>
                <details v-if="currentJob.exports?.length" class="column-details"><summary>Các bản đã xuất ({{ currentJob.exports.length }})</summary><ol class="export-history"><li v-for="(item, outputIndex) in [...currentJob.exports].reverse()" :key="item.path"><div><strong>Bản {{ currentJob.exports.length - outputIndex }}</strong><p :title="item.path">{{ basename(item.path) }}</p></div><button class="btn small" :disabled="artifactLoadingPath === item.path" :aria-busy="artifactLoadingPath === item.path" @click="previewArtifact(item.path)"><LoadingSpinner v-if="artifactLoadingPath === item.path" />{{ artifactLoadingPath === item.path ? 'Đang mở…' : 'Xem' }}</button></li></ol></details>
                <button class="btn small" :disabled="busy || !currentJob.output" :aria-busy="isLoading('open_project_output', currentJob.id)" @click="manageProject('open_project_output')"><LoadingSpinner v-if="isLoading('open_project_output', currentJob.id)" /><StudioIcon v-else name="folder" :size="15" /> {{ isLoading('open_project_output', currentJob.id) ? 'Đang mở thư mục…' : 'Mở video trong thư mục' }}</button>
              </div>
            </div>
            <div v-else class="column-empty"><StudioIcon name="download" :size="30" /><h3>Kết quả xuất hiện ở đây</h3><p>Mỗi video có thư mục riêng chứa lời thoại, giọng đọc và các bản xuất.</p></div>
          </template>

          <template #actions>
            <template v-if="activeColumn === 'video' && currentJob">
              <p v-if="runBlock('extract')" class="micro action-reason">{{ runBlock('extract') }}</p><button class="btn primary" :disabled="!!runBlock('extract')" :aria-busy="isStageLoading('extract')" @click="runStage('extract', rerun('extract'))"><LoadingSpinner v-if="isStageLoading('extract')" />{{ isStageLoading('extract') ? 'Đang tách âm thanh…' : rerun('extract') ? 'Tách lại âm thanh' : 'Tách âm thanh' }}</button><button class="text-button" @click="openDetails('probe')">Thông tin video và đầu ra</button>
            </template>
            <template v-else-if="activeColumn === 'source' || activeColumn === 'translation'">
              <p v-if="runBlock(activeColumn === 'source' ? 'transcribe' : 'translate')" class="micro action-reason">{{ runBlock(activeColumn === 'source' ? 'transcribe' : 'translate') }}</p>
              <button class="btn primary" :disabled="!!runBlock(activeColumn === 'source' ? 'transcribe' : 'translate')" :aria-busy="isStageLoading(activeColumn === 'source' ? 'transcribe' : 'translate')" @click="runStage(activeColumn === 'source' ? 'transcribe' : 'translate', rerun(activeColumn === 'source' ? 'transcribe' : 'translate'))"><LoadingSpinner v-if="isStageLoading(activeColumn === 'source' ? 'transcribe' : 'translate')" />{{ isStageLoading(activeColumn === 'source' ? 'transcribe' : 'translate') ? (activeColumn === 'source' ? 'Đang nhận dạng…' : 'Đang dịch…') : activeColumn === 'source' ? (rerun('transcribe') ? 'Nhận dạng lại lời gốc' : 'Nhận dạng lời gốc') : (rerun('translate') ? 'Dịch lại toàn bộ' : 'Dịch sang tiếng Việt') }}</button>
              <button class="text-button" :disabled="busy || allDirty || !currentJob || currentJob.legacy" :aria-busy="isLoading('import-' + (activeColumn === 'source' ? 'transcribe' : 'translate'))" @click="importArtifact(activeColumn === 'source' ? 'transcribe' : 'translate')"><LoadingSpinner v-if="isLoading('import-' + (activeColumn === 'source' ? 'transcribe' : 'translate'))" :size="13" />{{ isLoading('import-' + (activeColumn === 'source' ? 'transcribe' : 'translate')) ? 'Đang nhập tệp…' : 'Nhập ' + (activeColumn === 'source' ? 'lời gốc' : 'bản dịch') + ' từ SRT / JSON' }}</button>
            </template>
            <template v-else-if="activeColumn === 'voice'">
              <p v-if="runBlock('synthesize') && runBlock('align')" class="micro action-reason">{{ runBlock('synthesize') }}</p>
              <button class="btn primary" :disabled="!!runBlock('synthesize')" :aria-busy="isStageLoading('synthesize')" @click="runStage('synthesize', rerun('synthesize'))"><LoadingSpinner v-if="isStageLoading('synthesize')" />{{ isStageLoading('synthesize') ? 'Đang tạo giọng…' : rerun('synthesize') ? 'Tạo lại toàn bộ giọng' : 'Tạo giọng đọc' }}</button>
              <button class="btn" :disabled="!!runBlock('align')" :aria-busy="isStageLoading('align')" :title="runBlock('align')" @click="runStage('align', rerun('align'))"><LoadingSpinner v-if="isStageLoading('align')" />{{ isStageLoading('align') ? 'Đang đồng bộ…' : (rerun('align') || currentJob?.artifacts?.dubbed) ? 'Đồng bộ lại với video' : 'Đồng bộ với video' }}</button>
            </template>
            <template v-else-if="activeColumn === 'result'">
              <div v-if="currentJob && !currentJob.legacy">
                <label class="checkbox-field">
                  <input type="checkbox" :checked="currentJob.options.fit_speech_to_cues === true" :disabled="busy"
                    aria-describedby="fit-speech-note" @change="saveAlignmentPreference" />
                  <strong>Tự căn lời đọc theo mốc gốc</strong>
                </label>
                <p id="fit-speech-note" class="micro">Tăng tốc từng câu khi cần để lời đọc vừa thời gian câu gốc.</p>
              </div>
              <button v-if="currentJob?.stages?.synthesize?.status === 'ready' && currentJob.stages.align?.status !== 'ready'" class="btn" :disabled="!!runBlock('align')" :aria-busy="isStageLoading('align')" :title="runBlock('align')" @click="runStage('align')"><LoadingSpinner v-if="isStageLoading('align')" />{{ isStageLoading('align') ? 'Đang đồng bộ…' : currentJob.artifacts?.dubbed ? 'Đồng bộ lại với video' : 'Đồng bộ với video' }}</button>
              <p v-if="runBlock('mux')" class="micro action-reason">{{ runBlock('mux') }}</p><button class="btn primary" :disabled="!!runBlock('mux')" :aria-busy="activity === 'export' || isStageLoading('mux')" @click="exportJob"><LoadingSpinner v-if="activity === 'export' || isStageLoading('mux')" /><StudioIcon v-else name="download" :size="17" /> {{ activity === 'export' || isStageLoading('mux') ? 'Đang xuất video…' : currentJob?.output ? 'Xuất lại video' : 'Xuất video' }}</button>
            </template>
          </template>
        </WorkflowColumn>
      </div>
      <footer class="board-footer"><span><StudioIcon name="shield" :size="14" /> Xử lý trên máy · Kết quả được lưu theo từng bước</span><span v-if="selectedCue && ['source', 'translation', 'voice'].includes(activeColumn)" class="micro">Đang chọn đoạn {{ timestamp(selectedCue.start) }}</span></footer>
      <CueComparison v-if="comparisonCue" :segment="comparisonCue" :number="comparisonNumber"
        :audio-url="segmentAudio?.id === comparisonCue.id ? segmentAudio.url : ''" :loading="segmentLoadingId === comparisonCue.id" :error="comparisonError"
        @close="closeComparison" @preview="previewSegment(comparisonCue)" @open-source="openCueInVideo(comparisonCue)" />
    </main>

    <main v-else class="page-workspace" :class="{ 'settings-workspace': tab === 'settings' }">
      <div v-if="currentJob" class="page-back"><button class="text-button" @click="navigate('home')">Về dự án đang mở <StudioIcon name="arrow" :size="14" /></button></div>
      <ProjectLibrary v-if="tab === 'projects'" :operation="operation" :jobs="jobs" :current-id="currentJob?.id" :busy="busy" @open="openJob" @refresh="refreshHistory" @create="chooseVideo" @open-project="openProject" @delete-project="manageProject('delete_project', false, $event)" />
      <SettingsForm v-else-if="tab === 'settings'" :operation="operation" v-model="settingsDraft" :busy="busy" :dirty="settingsDirty" :dev-paths-locked="devPathsLocked" :model-choices="report?.model_choices" @choose-directory="chooseDirectory" @refresh-models="checkSystem()" @save="saveSettings" />
      <SystemCheck v-else :operation="operation" :report="report" :busy="busy" :checking="activity === 'check'" :installation="installation" :whisper-model="settings.whisper_model" :ollama-model="settings.ollama_model" :asr-device="settings.asr_device || settings.hardware_mode" @check="checkSystem()" @install="installDependencies" @cancel="cancelInstallation" @settings="navigate('settings')" @home="navigate('home')" />
    </main>

    <TranslationReview v-if="reviewOpen && currentJob" :operation="operation" v-model:drafts="drafts" :job="currentJob" :busy="busy" :processing="processing" :pausing="pausing" :error="reviewError" :notice="reviewNotice" :selected-id="selectedCueId"
      @close="closeReview" @select="selectCue" @save="saveReviewSegments([$event])" @save-all="saveReviewSegments($event, true)" @pause="pause" @source="reviewSource" />
    <div v-if="detailsOpen" class="dialog-backdrop" @click.self="closeDetails" @keydown.esc="closeDetails">
      <section class="detail-dialog" role="dialog" aria-modal="true" aria-labelledby="details-heading" tabindex="-1">
        <header class="dialog-heading"><div><h2 id="details-heading">Chi tiết xử lý và dữ liệu</h2><p class="micro">Kết quả từng bước, nhập tệp, thư mục và nhật ký.</p></div><button class="btn icon-btn" aria-label="Đóng chi tiết xử lý" autofocus @click="closeDetails"><StudioIcon name="close" :size="19" /></button></header>
        <ProcessMonitor :operation="operation" :preview-loading-path="artifactLoadingPath" :job="currentJob" :jobs="jobs" :filename="basename(processingSource)" :progress="progress" :stage="stage" :message="processMessage" :logs="logs" :active="processing" :busy="busy" :cancelling="cancelling" :can-cancel="canCancel" :ready="ready" :pausing="pausing" :selected-stage="selectedStage" :mode="mode" :stop-after="stopAfter" :dirty="allDirty" :media="resultMedia"
          @cancel="cancel" @retry="processVideo(true)" @open="openJob" @editor="showEditor" @home="openBoard" @refresh="refreshHistory" @pause="pause" @select-stage="selectStage" @run-stage="runStage" @mode="updateProject" @stop-after="stopAfter = $event" @import-artifact="importArtifact" @preview="previewArtifact" @manage="manageProject" @delete-project="manageProject('delete_project', false, $event)" @migrate="migrateProject" @duplicate="duplicateProject" @open-project="openProject" @relink="relinkSource" @media-error="error = 'Không phát được kết quả. Kiểm tra tệp trong thư mục dự án.'" />
      </section>
    </div>
    <div v-if="deleteConfirm" class="dialog-backdrop confirm-backdrop" @keydown.esc="deleteConfirm = null">
      <section class="panel project-dialog" role="alertdialog" aria-modal="true" aria-labelledby="delete-heading" aria-describedby="delete-description"><h2 id="delete-heading">Đưa dự án vào Thùng rác?</h2><p id="delete-description">Thư mục “{{ deleteConfirm.title || basename(deleteConfirm.source) }}”, lời thoại, âm thanh và các bản xuất bên trong sẽ được đưa vào Thùng rác. Video nguồn tham chiếu bên ngoài được giữ nguyên.</p><p class="artifact-path">{{ deleteConfirm.directory }}</p><div class="panel-actions"><button class="btn" autofocus @click="deleteConfirm = null">Giữ dự án</button><button class="btn danger" :disabled="busy" @click="manageProject('delete_project', true)">Đưa vào Thùng rác</button></div></section>
    </div>
  </div>
</template>

<style src="./style.css"></style>
