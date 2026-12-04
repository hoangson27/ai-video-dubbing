import type { Job, Options, Segment, SpeechIssue, TextQualitySummary, TimingFinding, TimingQualitySummary } from './workflow'

export type ReviewCategory = 'speech' | 'translation' | 'source' | 'timing'
export interface ReviewWarning {
  code: string
  category: ReviewCategory
  title: string
  detail: string
  impact: 'required' | 'advisory'
  tts: string
  action: string
  severity?: TimingFinding['severity']
  blocks?: string[]
}
interface SpeechState { needsFix: boolean; label: string; detail: string; hasAudio: boolean; spokenText?: string }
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

function assessLegacySpeech(segment: Segment, options: Partial<Options>, preview?: string): Assessment {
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

export function speechQualityReceipt(segment: Segment, options?: Partial<Options>) {
  const receipt = segment.speech_quality
  if (!receipt || receipt.source !== segment.text || receipt.translation !== (segment.translation ?? null)) return
  if (options && (receipt.pronunciations !== (options.pronunciations ?? '')
    || (receipt.target_language !== undefined && receipt.target_language !== (options.target_language ?? 'vi'))
    || (receipt.source_language !== undefined && receipt.source_language !== (options.source_language ?? 'auto')))) return
  return receipt
}

export function speechReviewState(segment: Segment, options?: Partial<Options>, text?: string, invalidated = false): SpeechState {
  const receipt = speechQualityReceipt(segment, options)
  const hasAudio = !!message(segment.audio_path)
  const draft = invalidated || (typeof text === 'string' && text.trim() !== (segment.translation ?? '').trim())
  if (invalidated || (segment.speech_quality && (draft || !receipt))) {
    return { hasAudio, needsFix: false, label: 'Chờ kiểm tra bản sửa', detail: 'Lưu thay đổi để cập nhật kiểm tra và lời đọc.' }
  }
  if (receipt) {
    const spokenText = receipt.status === 'pending' ? undefined : receipt.spoken_text
    if (receipt.blockers.length || receipt.status === 'blocked') {
      return { hasAudio, spokenText, needsFix: true, label: 'Cần sửa để tạo giọng', detail: receipt.blockers[0]?.message || 'Bản dịch cần được sửa trước khi tạo giọng mới.' }
    }
    if (receipt.status === 'pending') {
      return { hasAudio, needsFix: true, label: 'Chưa có bản dịch', detail: 'Chờ kết quả dịch để kiểm tra lời đọc.' }
    }
    const checked = receipt.normalizer_checked ? 'Đã kiểm tra lời đọc bằng bộ tạo giọng.'
      : 'Đã qua các kiểm tra văn bản. Ứng dụng kiểm tra bộ tạo giọng khi chuẩn bị tạo giọng.'
    return { hasAudio, spokenText, needsFix: false, label: 'Đủ điều kiện tạo giọng',
      detail: checked + (receipt.status === 'review' ? ' Đối chiếu các mục cần rà soát.' : '') }
  }
  const { needsFix, label, detail } = assessLegacySpeech(segment, options ?? {}, text)
  return { needsFix, label, detail, hasAudio }
}

function qualityWarning(issue: SpeechIssue, impact: ReviewWarning['impact']): ReviewWarning {
  const category: ReviewCategory = issue.code.startsWith('source_') && issue.code !== 'source_echo' ? 'source'
    : ['timing', 'duration'].includes(issue.code) ? 'timing'
      : /^(tts_|pronunciation|missing_spoken)/.test(issue.code) ? 'speech' : 'translation'
  const title = category === 'source' ? 'Lời gốc cần rà soát' : category === 'timing' ? 'Nhịp đọc cần rà soát'
    : impact === 'required' ? 'Cần sửa để tạo giọng' : 'Bản dịch cần rà soát'
  return { code: issue.code, category, title, detail: issue.message, impact,
    tts: impact === 'required' ? 'Cần xử lý trước khi tạo giọng mới.' : 'Có thể tạo giọng và tiếp tục rà soát nội dung.', action: '' }
}

export function segmentReviewWarnings(segment: Segment, options?: Partial<Options>): ReviewWarning[] {
  const receipt = speechQualityReceipt(segment, options)
  if (receipt) {
    const currentIssues = (issues: SpeechIssue[]) => segment.timing_quality ? issues.filter((issue) => !['timing', 'duration'].includes(issue.code)) : issues
    const warnings = [...currentIssues(receipt.blockers).map((issue) => qualityWarning(issue, 'required')),
      ...currentIssues(receipt.warnings).map((issue) => qualityWarning(issue, 'advisory')),
      ...timingReviewWarnings(segment)]
    const alignment = segment.timing_quality ? '' : message(segment.warning)
    if (alignment && !warnings.some((warning) => warning.detail === alignment)) {
      warnings.push({ ...qualityWarning({ code: 'timing', message: alignment }, 'advisory'), code: 'alignment',
        title: 'Cần nghe lại bản đồng bộ', action: 'Nghe lại đoạn đã đồng bộ và chỉnh bản dịch hoặc thời gian nếu cần.' })
    }
    return warnings
  }
  const warnings: ReviewWarning[] = []
  const hasResult = typeof segment.translation === 'string'
  const generation = message(segment.translation_generation_issue)
  const translation = message(segment.translation_error)
  const state = assessLegacySpeech(segment, options ?? {})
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
  if (segment.timing_quality) warnings.push(...timingReviewWarnings(segment))
  else {
    add('duration', 'timing', 'Nhịp đọc có thể chưa khớp', message(segment.duration_warning),
      'Ước tính trước khi đo giọng; không tự chặn tạo giọng.', 'Nghe đủ lời đọc và kiểm tra mốc thời gian nếu cần.')
    add('alignment', 'timing', 'Cần nghe lại bản đồng bộ', message(segment.warning),
      'Đây là cảnh báo đồng bộ, không tự chặn tạo giọng mới.', 'Nghe lại đoạn đã đồng bộ và kiểm tra lời đọc hoặc thời gian nếu cần.')
  }
  return warnings
}

export function textQualitySummary(job: Job | null): TextQualitySummary {
  if (job?.text_quality_summary) return job.text_quality_summary
  const summary = { processed: 0, ready: 0, blocked: 0, review: 0 }
  for (const segment of job?.segments ?? []) {
    if (typeof segment.translation === 'string') summary.processed++
    const quality = speechQualityReceipt(segment, job?.options)
    const warnings = segmentReviewWarnings(segment, job?.options)
    if (quality?.status === 'ready' || quality?.status === 'review') summary.ready++
    if (warnings.some((warning) => warning.category !== 'timing' && warning.impact === 'required')) summary.blocked++
    if (warnings.some((warning) => warning.category !== 'timing' && warning.impact === 'advisory')) summary.review++
  }
  return summary
}

export function canRepairTranslation(segment: Segment, warnings: ReviewWarning[]) {
  return !segment.translation_manual && warnings.some((warning) => warning.category !== 'timing' && warning.impact === 'required')
}

export function segmentTimingFindings(segment: Segment): TimingFinding[] {
  const quality = segment.timing_quality
  if (quality) return quality.status === 'stale' || quality.status === 'pending' ? [] : quality.findings
  return ([['duration', segment.duration_warning], ['alignment', segment.warning]] as const).flatMap(([code, detail]) => message(detail) ? [{
    code, severity: 'warning' as const, phase: code === 'duration' ? 'estimate' as const : 'aligned' as const,
    blocks: [], segment_ids: [segment.id], message: message(detail), action: 'Nghe đủ lời đọc và kiểm tra mốc nguồn.', metrics: {}, key: `legacy:${code}:${segment.id}`,
  }] : [])
}

function timingReviewWarnings(segment: Segment): ReviewWarning[] {
  return segmentTimingFindings(segment).filter((finding) => finding.severity !== 'info').map((finding) => ({
    code: finding.code, category: 'timing', title: finding.severity === 'error' ? 'Cần xử lý thời gian' : 'Thời gian cần rà soát',
    detail: finding.message, impact: 'advisory', severity: finding.severity, blocks: finding.blocks,
    tts: finding.severity === 'error' ? 'Cần xử lý trước khi đồng bộ hoặc xuất mới. Vẫn có thể tạo giọng.' : 'Có thể tạo giọng và nghe lại kết quả.', action: finding.action,
  }))
}

export function timingQualitySummary(job: Job | null): TimingQualitySummary {
  if (job?.timing_quality_summary) return job.timing_quality_summary
  const summary: TimingQualitySummary = { total: job?.segments.length ?? 0, measured: 0, ready: 0, adjusted: 0, blocked: 0, review: 0, pending: 0 }
  for (const segment of job?.segments ?? []) {
    const quality = segment.timing_quality
    if (quality && quality.status !== 'pending' && quality.status !== 'stale' && segment.audio_measurement) summary.measured++
    if (!quality || quality.status === 'pending' || quality.status === 'stale') {
      summary.pending++
      if (!quality && segmentTimingFindings(segment).length) summary.review++
      continue
    }
    const findings = segmentTimingFindings(segment)
    const blocked = quality.status === 'blocked' || findings.some((finding) => finding.severity === 'error')
    if (blocked) summary.blocked++
    else {
      summary.ready++
      if (quality.status === 'adjusted') summary.adjusted++
    }
    if (quality.status === 'review' || findings.some((finding) => finding.severity === 'warning')) summary.review++
  }
  return summary
}

export function timingStageBlock(job: Job, stage: string) {
  if (stage !== 'align' && stage !== 'mux') return ''
  return job.segments.some((segment) => segmentTimingFindings(segment).some((finding) => finding.severity === 'error' && finding.blocks.includes(stage)))
    ? 'Cần xử lý thời gian trong Căn lời đọc trước khi đồng bộ hoặc xuất mới.' : ''
}
