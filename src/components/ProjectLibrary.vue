<script setup lang="ts">
import { computed, ref } from 'vue'
import StudioIcon from './StudioIcon.vue'
import { jobStatusLabels, segmentReviewWarnings, timestamp } from '../workflow'
import type { Job } from '../workflow'

const props = defineProps<{ jobs: Job[]; currentId?: string; busy: boolean }>()
defineEmits<{ open: [job: Job]; refresh: []; create: []; openProject: []; deleteProject: [job: Job] }>()

const search = ref('')
const title = (job: Job) => job.title?.trim() || job.source.split(/[\\/]/).at(-1) || job.id
const searchable = (value: string) => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLocaleLowerCase('vi-VN')
const filteredJobs = computed(() => {
  const query = searchable(search.value.trim())
  return query ? props.jobs.filter((job) => searchable(`${title(job)} ${job.source}`).includes(query)) : props.jobs
})
const status = (job: Job) => job.status === 'running' && job.id === props.currentId && props.busy ? 'Đang chạy' : jobStatusLabels[job.status]
const transcriptSummary = (job: Job) => {
  if (job.segments.length) return `${job.segments.length} đoạn thoại`
  const receipt = job.stages?.transcribe
  if (receipt?.progress_unit === 'chunks' && receipt.total) return `Nhận dạng ${receipt.completed ?? 0}/${receipt.total} khối âm thanh`
  if (receipt?.total && receipt.total > 0) return `${receipt.total} đoạn thoại`
  if (receipt?.status === 'ready') return 'Đã có lời gốc'
  if (receipt?.status === 'stale') return 'Có lời gốc cần cập nhật'
  return 'Chưa có lời thoại'
}
const reviewCount = (job: Job) => job.segments.filter((segment) => segmentReviewWarnings(segment, job.options).length > 0).length
const exportCount = (job: Job) => job.exports?.length || (job.output ? 1 : 0)
</script>

<template>
  <section class="project-library" aria-labelledby="library-heading">
    <header class="library-heading">
      <div><h1 id="library-heading">Video của tôi</h1><p>Mở video để tiếp tục từ kết quả đã lưu.</p></div>
      <div class="library-actions">
        <button class="btn" type="button" :disabled="busy" @click="$emit('openProject')"><StudioIcon name="folder" :size="17" /> Mở thư mục dự án</button>
        <button class="btn primary" type="button" :disabled="busy" @click="$emit('create')"><StudioIcon name="film" :size="17" /> Tạo dự án mới</button>
      </div>
    </header>
    <div class="library-toolbar">
      <label class="library-search" for="project-search"><span>Tìm video</span><input id="project-search" v-model="search" type="search" placeholder="Tên video hoặc tên tệp…" autocomplete="off" /></label>
      <p class="library-count" role="status">{{ filteredJobs.length }} / {{ jobs.length }} video</p>
      <button class="btn small" type="button" :disabled="busy" @click="$emit('refresh')"><StudioIcon name="refresh" :size="16" /> Làm mới danh sách</button>
    </div>
    <p v-if="busy" class="library-busy">Đang có thao tác chạy. Bạn có thể tìm và xem danh sách; mở hoặc xóa dự án sau khi thao tác hoàn tất.</p>
    <div v-if="!jobs.length" class="library-empty panel">
      <StudioIcon name="film" :size="32" /><h2>Chưa có video nào</h2><p>Chọn Tạo dự án mới để bắt đầu lồng tiếng, hoặc mở thư mục dự án đã có trên máy.</p>
    </div>
    <div v-else-if="!filteredJobs.length" class="library-empty panel">
      <h2>Không tìm thấy video phù hợp</h2><p>Thử một tên video hoặc tên tệp khác.</p><button class="btn" type="button" @click="search = ''">Xóa tìm kiếm</button>
    </div>
    <ul v-else class="library-list" aria-label="Dự án video">
      <li v-for="job in filteredJobs" :key="job.id" class="library-project" :class="{ current: job.id === currentId }">
        <div class="project-mark" aria-hidden="true"><StudioIcon name="film" :size="26" /></div>
        <div class="project-copy">
          <div class="project-title"><h2>{{ title(job) }}</h2><span v-if="job.id === currentId" class="current-label">Đang mở</span></div>
          <p class="project-source" :title="job.source">{{ job.source }}</p>
          <div class="project-facts">
            <span><StudioIcon name="clock" :size="14" /> {{ job.metadata?.duration ? timestamp(job.metadata.duration, false) : 'Chưa có thời lượng' }}</span>
            <span>{{ transcriptSummary(job) }}</span>
            <span v-if="reviewCount(job)" class="review-label"><StudioIcon name="alert" :size="14" /> {{ reviewCount(job) }} đoạn cần kiểm tra</span>
            <span>{{ exportCount(job) ? `${exportCount(job)} phiên bản đã xuất` : 'Chưa xuất video' }}</span>
          </div>
          <p v-if="job.source_available === false" class="source-missing"><StudioIcon name="alert" :size="14" /> Không tìm thấy video gốc. Mở dự án để chọn lại tệp.</p>
        </div>
        <span class="project-status" :class="job.status"><StudioIcon :name="job.status === 'completed' ? 'check' : job.status === 'failed' ? 'alert' : 'activity'" :size="15" /> {{ status(job) }}</span>
        <div class="project-actions">
          <button class="btn" type="button" :disabled="busy" :aria-label="`Mở dự án ${title(job)}`" @click="$emit('open', job)">Mở dự án <StudioIcon name="arrow" :size="16" /></button>
          <button class="btn small danger" type="button" :disabled="busy" :aria-label="`Xóa dự án ${title(job)}`" @click="$emit('deleteProject', job)">Xóa dự án</button>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.project-library { display: grid; gap: 22px; max-width: 1380px; margin: 0 auto; padding: 28px; color: var(--text, #172B3A); }
.library-heading, .library-toolbar, .library-actions, .project-title, .project-facts, .project-facts > span, .project-status, .source-missing { display: flex; align-items: center; }
.library-heading { justify-content: space-between; flex-wrap: wrap; gap: 20px; }
.library-heading h1 { font-size: 27px; line-height: 1.2; margin: 0 0 8px; letter-spacing: -.025em; }
.library-heading p:last-child { margin: 0; color: var(--muted, #526579); }
.library-actions { flex-wrap: wrap; gap: 10px; }
.library-toolbar { gap: 16px; padding: 15px 18px; border: 1px solid #D9E2E9; border-radius: 10px; background: var(--panel, #FFFFFF); }
.library-search { flex: 1; max-width: 520px; display: grid; gap: 6px; font-weight: 600; }
.library-search span { font-size: 12px; }
.library-search input { min-width: 0; width: 100%; min-height: 38px; padding: 8px 10px; border: 1px solid #C8D5DF; border-radius: 6px; background: var(--field, #F5F7FA); color: var(--text, #172B3A); font-size: 14px; font-weight: 400; }
.library-count { margin: 16px auto 0 0; color: var(--muted, #526579); white-space: nowrap; font-size: 13px; }
.library-toolbar > button { align-self: flex-end; }
.library-busy { margin: -10px 0 0; color: var(--muted, #526579); font-size: 13px; }
.library-list { list-style: none; display: grid; gap: 10px; padding: 0; margin: 0; }
.library-project { display: grid; grid-template-columns: 46px minmax(0, 1fr) auto auto; align-items: center; gap: 18px; padding: 22px; background: var(--panel, #FFFFFF); border: 1px solid #D9E2E9; border-radius: 10px; }
.library-project.current { border-color: #96BFCE; box-shadow: inset 3px 0 var(--accent, #176B87); }
.project-mark { color: var(--accent, #176B87); background: #EAF3F6; width: 46px; height: 52px; display: grid; place-items: center; border-radius: 8px; }
.project-copy { min-width: 0; }
.project-title { gap: 12px; flex-wrap: wrap; }
.project-title h2 { font-size: 16px; line-height: 1.4; margin: 0; overflow-wrap: anywhere; }
.current-label { font-size: 11px; color: var(--accent, #176B87); font-weight: 650; }
.project-source { margin: 5px 0 10px; color: var(--muted, #526579); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 12px; }
.project-facts { flex-wrap: wrap; gap: 8px 16px; color: var(--muted, #526579); font-size: 12px; }
.project-facts > span, .project-status, .source-missing { gap: 5px; }
.review-label, .source-missing { color: #875B15; }
.source-missing { margin: 10px 0 0; font-size: 12px; }
.project-status { white-space: nowrap; font-size: 12px; font-weight: 650; color: var(--muted, #526579); }
.project-status.completed { color: #25724C; }.project-status.failed { color: #A53535; }.project-status.running, .project-status.paused { color: #875B15; }
.project-actions { display: grid; justify-items: stretch; gap: 8px; }
.library-empty { display: grid; justify-items: center; gap: 12px; text-align: center; padding: 60px 24px; color: var(--muted, #526579); }
.library-empty h2 { color: var(--text, #172B3A); margin: 0; font-size: 19px; }.library-empty p { margin: 0; max-width: 500px; }
@media (max-width: 1000px) { .library-project { grid-template-columns: 40px minmax(0, 1fr) auto; gap: 13px; }.project-mark { width: 40px; }.project-status { grid-column: 2; }.project-actions { grid-column: 3; grid-row: 1 / 3; } }
@media (max-width: 650px) { .project-library { padding: 20px; }.library-toolbar { flex-wrap: wrap; }.library-search { flex-basis: 100%; max-width: none; }.library-count { margin-top: 0; }.library-project { grid-template-columns: minmax(0, 1fr) auto; padding: 16px; }.project-mark { display: none; }.project-status { grid-column: 1; }.project-actions { grid-column: 2; } }
</style>
