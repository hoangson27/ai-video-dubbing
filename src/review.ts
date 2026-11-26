import type { Options, Segment } from './workflow'

export type ReviewCategory = 'speech' | 'translation' | 'source' | 'timing'
export interface ReviewWarning {
  code: string
  category: ReviewCategory
  title: string
  detail: string
  impact: 'required' | 'advisory'
  tts: string
  action: string
}
interface SpeechState { needsFix: boolean; label: string; detail: string; hasAudio: boolean }
interface Assessment extends SpeechState { warning?: ReviewWarning }

const containsSpeech = (value: unknown) => typeof value === 'string' && /[\p{L}\p{N}]/u.test(value)
const message = (value: unknown) => typeof value === 'string' ? value.trim() : ''
const escaped = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const casefold = (value: string) => value.toLowerCase().replace(/ß/g, 'ss').replace(/ſ/g, 's').replace(/ς/g, 'σ')
interface PronunciationPlan { rules: { source: string; spoken: string }[]; expression: RegExp | null }
const pronunciationPlans = new Map<string, PronunciationPlan>()

function pronunciationPlan(raw: string): PronunciationPlan {
  const cached = pronunciationPlans.get(raw)
  if (cached) {
    pronunciationPlans.delete(raw)
    pronunciationPlans.set(raw, cached)
    return cached
  }
  const seen = new Set<string>()
  const rules: { source: string; spoken: string }[] = []
  for (const [index, line] of raw.split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const separator = line.indexOf('=')
    const source = separator >= 0 ? line.slice(0, separator).trim() : ''
    const spoken = separator >= 0 ? line.slice(separator + 1).trim() : ''
    if (!source || !spoken) throw new Error(`Cách đọc dòng ${index + 1} cần có dạng tên gốc = cách đọc.`)
    const identity = casefold(source)
    if (seen.has(identity)) throw new Error(`Cách đọc dòng ${index + 1} trùng tên gốc đã khai báo.`)
    seen.add(identity)
    rules.push({ source, spoken })
  }
  rules.sort((left, right) => Array.from(right.source).length - Array.from(left.source).length)
  // Python's Unicode IGNORECASE also treats dotted/dotless I as equivalent.
  const literal = (source: string) => Array.from(source).map((character) => /[iIıİ]/u.test(character) ? '[iIıİ]' : escaped(character)).join('')
  const alternatives = rules.map((rule, index) => `(?<rule${index}>${literal(rule.source)})`).join('|')
  const word = '[\\p{L}\\p{N}_]'
  const expression = rules.length ? new RegExp(`(?<!${word})(?:${alternatives})(?!${word})`, 'giu') : null
  const plan = { rules, expression }
  // Bound compiled configuration retention while sharing it across thousands of cues.
  if (pronunciationPlans.size >= 8) pronunciationPlans.delete(pronunciationPlans.keys().next().value!)
  pronunciationPlans.set(raw, plan)
  return plan
}

function spokenText(text: string, options: Partial<Options>) {
  const raw = options.pronunciations === undefined ? '' : options.pronunciations
  if (typeof raw !== 'string' || (raw.length > 4000 && Array.from(raw).length > 4000)) throw new Error('Cách đọc riêng phải là văn bản tối đa 4.000 ký tự.')
  const { rules, expression } = pronunciationPlan(raw)
  if (!expression) return text
  expression.lastIndex = 0
  return text.replace(expression, (...args: unknown[]) => {
    const groups = args.at(-1) as Record<string, string | undefined>
    const key = Object.keys(groups).find((name) => groups[name] !== undefined)!
    return rules[Number(key.slice(4))]!.spoken
  })
}

function assessSpeech(segment: Segment, options: Partial<Options>, preview?: string): Assessment {
  const hasAudio = !!message(segment.audio_path)
  const audioNote = (required = false, stale = false) => !hasAudio ? '' : stale
    ? ' Dù đã có WAV, bước tạo giọng vẫn chờ bản dịch được cập nhật và lưu trước khi tạo giọng mới. Sau đó WAV cũ chỉ có thể dùng lại nếu tệp còn hợp lệ và nội dung vẫn phù hợp.'
    : ' WAV đã lưu có thể dùng lại nếu tệp còn hợp lệ và nội dung vẫn phù hợp.' + (required ? ' Tạo giọng mới vẫn cần sửa nội dung.' : '')
  const text = typeof preview === 'string' ? preview : segment.translation
  const required = (code: string, category: ReviewCategory, label: string, detail: string, action: string): Assessment => ({
    needsFix: true, label, detail: detail + audioNote(true, code === 'stale_translation'), hasAudio,
    warning: { code, category, title: label, detail, impact: 'required', tts: 'Cần xử lý trước khi tạo giọng mới.' + audioNote(true, code === 'stale_translation'), action },
  })
  if (typeof text !== 'string') {
    return required('missing_translation', 'speech', 'Chưa có bản dịch', 'Cần có kết quả dịch trước bước tạo giọng.', 'Dịch hoặc nhập nội dung cho đoạn này rồi lưu.')
  }
  let spoken: string
  try {
    spoken = spokenText(text, options)
  } catch (error) {
    return required('pronunciation_config', 'speech', 'Cách đọc riêng chưa hợp lệ', error instanceof Error ? error.message : 'Kiểm tra cấu hình cách đọc riêng.', 'Sửa cách đọc trong tùy chọn dự án rồi lưu.')
  }
  if (typeof segment.translation === 'string' && segment.translation_stale) {
    return required('stale_translation', 'translation', 'Cần cập nhật bản dịch', 'Lời gốc hoặc cấu hình dịch đã thay đổi. Kiểm tra và lưu bản dịch trước bước tạo giọng.', 'Kiểm tra và lưu lại bản dịch, hoặc dịch lại đoạn này.')
  }
  if (typeof segment.text === 'string' && !containsSpeech(segment.text) && !containsSpeech(text)) {
    return { needsFix: false, label: 'Giữ khoảng lặng', detail: 'Lời gốc và bản dịch đều không có chữ hoặc số; khi tạo mới, ứng dụng giữ khoảng lặng cho đoạn này.' + audioNote(), hasAudio }
  }
  if (!containsSpeech(spoken)) {
    return required(text.trim() ? 'no_spoken_text' : 'empty_translation', 'speech', 'Cần sửa nội dung tạo giọng',
      text.trim() ? 'Nội dung sau khi áp dụng cách đọc chỉ còn dấu hoặc ký hiệu. Giọng mới cần có chữ hoặc số.' : 'Bản dịch đang trống hoặc chỉ có khoảng trắng. Giọng mới cần có chữ hoặc số.',
      'Nhập bản dịch có chữ hoặc số, kiểm tra cách đọc riêng rồi lưu.')
  }
  return { needsFix: false, label: 'Đủ nội dung để thử tạo giọng', detail: 'Văn bản có chữ hoặc số. Hãy kiểm tra các cảnh báo nội dung và nghe lại kết quả.' + audioNote(), hasAudio }
}

export function speechReviewState(segment: Segment, options: Partial<Options> = {}, text?: string): SpeechState {
  const { needsFix, label, detail, hasAudio } = assessSpeech(segment, options, text)
  return { needsFix, label, detail, hasAudio }
}

export function segmentReviewWarnings(segment: Segment, options: Partial<Options> = {}): ReviewWarning[] {
  const warnings: ReviewWarning[] = []
  const hasResult = typeof segment.translation === 'string'
  const generation = message(segment.translation_generation_issue)
  const translation = message(segment.translation_error)
  const state = assessSpeech(segment, options)
  // A waiting cue is not an error merely because it has no translation yet.
  if (state.warning && (hasResult || generation || translation)) warnings.push(state.warning)
  const add = (code: string, category: ReviewCategory, title: string, detail: string, tts: string, action: string) => {
    if (detail) warnings.push({ code, category, title, detail, impact: 'advisory', tts, action })
  }
  add('translation_generation', 'translation', 'Model trả kết quả cần rà soát', generation,
    'Cảnh báo này không tự chặn tạo giọng; bản dịch có thể thiếu hoặc sai nội dung.', 'Đối chiếu lời gốc, sửa hoặc xác nhận bản dịch rồi lưu.')
  if (translation !== generation) {
    add('translation_error', 'translation', 'Bản dịch cần kiểm tra', translation,
      'Cảnh báo nội dung không tự chặn tạo giọng; cách đọc hoặc ý nghĩa có thể chưa đúng.', 'Đối chiếu lời gốc và sửa bản dịch nếu cần rồi lưu.')
  }
  if (hasResult && segment.translation_needs_review && !generation && !translation && !segment.translation_stale) {
    add('translation_context', 'translation', 'Ngữ cảnh cần rà soát', 'Lời gốc hoặc ngữ cảnh đã thay đổi; cần kiểm tra lại bản dịch.',
      'Cảnh báo này không tự chặn tạo giọng; xưng hô và ý nghĩa có thể cần sửa.', 'Kiểm tra bản dịch theo lời gốc và các đoạn lân cận rồi lưu.')
  }
  add('source_asr', 'source', 'Lời gốc chưa chắc chắn', message(segment.asr_warning),
    'Cảnh báo này không tự chặn tạo giọng; lời gốc sai có thể làm bản dịch và giọng đọc sai theo.', 'Nghe lại video; sửa lời gốc và bản dịch nếu cần.')
  add('duration', 'timing', 'Nhịp đọc có thể chưa khớp', message(segment.duration_warning),
    'Cảnh báo này không tự chặn tạo giọng; khi đồng bộ, lời đọc có thể phải tăng tốc hoặc bị cắt.', 'Nghe thử, rút gọn bản dịch hoặc chỉnh mốc thời gian nếu cần.')
  add('alignment', 'timing', 'Cần nghe lại bản đồng bộ', message(segment.warning),
    'Đây là cảnh báo đồng bộ, không tự chặn tạo giọng mới.', 'Nghe lại đoạn đã đồng bộ và chỉnh bản dịch hoặc thời gian nếu cần.')
  return warnings
}
