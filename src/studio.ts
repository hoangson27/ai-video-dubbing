import { stageBlock } from './workflow.ts'
import type { Job, StageId, StageStatus } from './workflow'

export type StudioColumnId = 'video' | 'source' | 'translation' | 'voice' | 'result'

export const studioColumns: { id: StudioColumnId; title: string; description: string; stages: StageId[] }[] = [
  { id: 'video', title: 'Video gốc', description: 'Video nguồn và tùy chọn dự án', stages: ['probe', 'extract'] },
  { id: 'source', title: 'Lời gốc', description: 'Nhận dạng và rà soát lời thoại', stages: ['transcribe'] },
  { id: 'translation', title: 'Bản dịch', description: 'Biên tập lời thoại tiếng Việt', stages: ['translate'] },
  { id: 'voice', title: 'Giọng đọc', description: 'Nghe từng đoạn và đồng bộ âm thanh', stages: ['synthesize', 'align'] },
  { id: 'result', title: 'Kết quả', description: 'Xem trước và xuất phiên bản video', stages: ['mux'] },
]

export function columnForStage(stage: string): StudioColumnId {
  return studioColumns.find((column) => column.stages.some((id) => id === stage))?.id ?? 'video'
}

export function columnStatus(job: Job | null, id: StudioColumnId, activeStage = '', active = false): StageStatus {
  if (!job) return 'pending'
  const stages = studioColumns.find((column) => column.id === id)!.stages
  if (active && stages.some((stage) => stage === activeStage)) return 'running'
  const statuses = stages.map((stage): StageStatus => {
    const status = job.stages?.[stage]?.status
    if (status) return status === 'running' ? 'paused' : status
    if (job.stage === stage) {
      if (job.status === 'failed') return 'failed'
      if (job.status === 'paused' || job.status === 'running') return 'paused'
    }
    return 'pending'
  })
  for (const status of ['failed', 'stale', 'paused'] as const) {
    if (statuses.includes(status)) return status
  }
  return statuses.every((status) => status === 'ready') ? 'ready' : 'pending'
}

export function stageActionBlock(job: Job | null, id: StageId, ready: boolean, exportReady: boolean, busy: boolean, dirty: boolean, force = false): string {
  if (!job) return stageBlock(job, id, force)
  if (busy) return 'Chờ thao tác hiện tại hoàn tất trước khi chạy bước này.'
  if (dirty) return 'Lưu các thay đổi trước khi chạy bước này.'
  if (job.legacy) return 'Chuyển dữ liệu cũ thành dự án trước khi chạy từng bước.'
  if (!(id === 'mux' ? exportReady : ready)) return 'Kiểm tra thiết lập hệ thống trước khi chạy bước này.'
  return stageBlock(job, id, force)
}
