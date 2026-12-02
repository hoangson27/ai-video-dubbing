import type { Job } from './workflow'

export const subtitleFonts = ['Arial', 'Segoe UI', 'Tahoma', 'Times New Roman'] as const
export interface Presentation {
  audio: { original_volume: number; dubbed_volume: number }
  subtitles: {
    enabled: boolean; font_family: typeof subtitleFonts[number]; font_size: number
    color: string; outline_color: string; outline: number; shadow: number
    bold: boolean; italic: boolean; position: 'top' | 'middle' | 'bottom'; margin_v: number
  }
}
export type PresentationInput = { audio?: Partial<Presentation['audio']>; subtitles?: Partial<Presentation['subtitles']> }
export type AlignmentPreview = 'before' | 'current'

export function presentationDefaults(value?: PresentationInput): Presentation {
  return {
    audio: { original_volume: 100, dubbed_volume: 100, ...value?.audio },
    subtitles: {
      enabled: false, font_family: 'Arial', font_size: 48, color: '#FFFFFF', outline_color: '#000000',
      outline: 2, shadow: 1, bold: false, italic: false, position: 'bottom', margin_v: 48, ...value?.subtitles,
    },
  }
}

export function presentationChanged(draft: Presentation, saved?: PresentationInput) {
  return JSON.stringify(presentationDefaults(draft)) !== JSON.stringify(presentationDefaults(saved))
}

export function presentationValidation(value: Presentation) {
  const inRange = (n: number, min: number, max: number) => Number.isFinite(n) && n >= min && n <= max
  if (![value.audio.original_volume, value.audio.dubbed_volume].every((n) => inRange(n, 0, 100))) return 'Âm lượng cần nằm trong khoảng 0–100%.'
  const sub = value.subtitles
  if (!inRange(sub.font_size, 12, 120) || !inRange(sub.outline, 0, 8) || !inRange(sub.shadow, 0, 8) || !inRange(sub.margin_v, 0, 300)) return 'Kiểm tra kích thước chữ, viền, bóng và lề phụ đề.'
  if (!subtitleFonts.includes(sub.font_family) || !['top', 'middle', 'bottom'].includes(sub.position) || ![sub.color, sub.outline_color].every((color) => /^#[0-9a-f]{6}$/i.test(color))) return 'Chọn kiểu chữ, vị trí và màu phụ đề hợp lệ.'
  return ''
}

export function presentationPreviewBlock(job: Job | null, start: number, alignment: AlignmentPreview = 'current') {
  if (!job?.metadata) return 'Hoàn tất bước Đồng bộ để xem thử âm lượng và phụ đề.'
  if (alignment === 'before') {
    if (!job.artifacts?.alignment_before) return 'Chưa có bản xem thử trước điều chỉnh.'
  } else if (!job.artifacts?.dubbed || job.stages?.align?.status !== 'ready') {
    return 'Hoàn tất bước Đồng bộ để xem thử âm lượng và phụ đề.'
  }
  if (job.source_available === false) return 'Chọn lại video gốc để xem thử.'
  if (!Number.isFinite(start) || start < 0 || start >= job.metadata.duration) return 'Mốc xem thử cần nằm trong thời lượng video.'
  return ''
}
