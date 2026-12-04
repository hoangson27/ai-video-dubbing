import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { segmentReviewWarnings, speechReviewState, canRepairTranslation, textQualitySummary, timingQualitySummary } from '../src/review.ts'

const row = (overrides = {}) => ({ id: 'one', start: 0, end: 1, text: 'Original speech.', translation: 'Xin chào bạn.', ...overrides })
const required = (segment, options) => segmentReviewWarnings(segment, options).filter((warning) => warning.impact === 'required')

test('library summary fixtures follow the same warning semantics as loaded cues', () => {
  const cases = JSON.parse(readFileSync(new URL('./fixtures/review-summary-cases.json', import.meta.url), 'utf8'))
  for (const item of cases) {
    assert.equal(segmentReviewWarnings(item.segment, item.options).length > 0, item.review, item.name)
  }
})

test('healthy saved dialogue has no warnings and enough text to attempt speech', () => {
  assert.deepEqual(segmentReviewWarnings(row()), [])
  assert.equal(speechReviewState(row()).needsFix, false)
})

test('saved blank or punctuation-only translations require action before new speech', () => {
  for (const translation of ['', '  \n', '…?!', '🎵']) {
    const segment = row({ translation })
    assert.equal(speechReviewState(segment).needsFix, true)
    assert.equal(required(segment).length, 1)
    assert.equal(required(segment)[0].category, 'speech')
  }
})

test('pending translations do not become review warnings from pending stale flags', () => {
  for (const translation of [undefined, null]) {
    const segment = row({ translation, translation_stale: true, translation_needs_review: true })
    assert.deepEqual(segmentReviewWarnings(segment), [])
    assert.equal(speechReviewState(segment).needsFix, true)
    assert.match(speechReviewState(segment).label, /Chưa có/)
  }
})

test('explicit failures remain visible when the model did not provide a string', () => {
  const warnings = segmentReviewWarnings(row({ translation: null, translation_error: 'Model không trả kết quả.' }))
  assert.ok(warnings.some((warning) => warning.impact === 'required'))
  assert.ok(warnings.some((warning) => warning.detail.includes('Model không trả kết quả.')))
})

test('nonspoken source and raw translation use silence even when a rule could add words', () => {
  const segment = row({ text: '…', translation: '...' })
  const options = { pronunciations: '... = Xin chào' }
  assert.equal(speechReviewState(segment, options).needsFix, false)
  assert.match(speechReviewState(segment, options).label, /khoảng lặng/)
  assert.deepEqual(required(segment, options), [])
})

test('stale saved translations require updating the prerequisite even for punctuation source', () => {
  const segment = row({ text: '…', translation: '...', translation_stale: true })
  assert.equal(speechReviewState(segment).needsFix, true)
  assert.ok(required(segment).some((warning) => warning.category === 'translation'))
})

test('foreign text and generation review alone do not add a language gate', () => {
  for (const translation of ['Bonjour monsieur.', '穿著一件', 'Áo màu 藍色']) {
    const segment = row({ translation, translation_error: 'Bản dịch có thể chưa phải tiếng Việt.', translation_generation_issue: 'Phản hồi chưa hoàn tất.' })
    assert.equal(speechReviewState(segment).needsFix, false)
    assert.ok(segmentReviewWarnings(segment).length)
    assert.ok(segmentReviewWarnings(segment).every((warning) => warning.impact === 'advisory'))
  }
})

test('identical generation and translation reasons are shown once', () => {
  const segment = row({ translation_error: '  Model chưa hoàn tất.  ', translation_generation_issue: 'Model chưa hoàn tất.', translation_needs_review: true })
  assert.equal(segmentReviewWarnings(segment).length, 1)
  assert.equal(segmentReviewWarnings(segment)[0].category, 'translation')
})

test('source uncertainty and alignment notes remain separate advisory categories', () => {
  const segment = row({ asr_warning: 'Nghe lại lời gốc.', duration_warning: 'Câu quá dài.', warning: 'Đã tăng tốc khi đồng bộ.' })
  const warnings = segmentReviewWarnings(segment)
  assert.equal(warnings.length, 3)
  assert.deepEqual(warnings.map((warning) => warning.category), ['source', 'timing', 'timing'])
  assert.ok(warnings.every((warning) => warning.impact === 'advisory'))
  assert.equal(speechReviewState(segment).needsFix, false)
  assert.equal(segmentReviewWarnings(row({ asr_metadata: { avg_logprob: -2 } })).length, 0)
})

test('an existing audio path does not falsely exempt broken text or stale translation', () => {
  for (const overrides of [{ translation: '' }, { translation_stale: true }]) {
    const state = speechReviewState(row({ audio_path: 'take.wav', audio_manual: true, ...overrides }))
    assert.equal(state.hasAudio, true)
    assert.equal(state.needsFix, true)
    assert.match(state.detail, /nếu tệp còn hợp lệ/)
    assert.match(state.detail, /giọng mới/)
  }
  const state = speechReviewState(row({ audio_path: 'take.wav', audio_manual: true }))
  assert.equal(state.hasAudio, true)
  assert.equal(state.needsFix, false)
  assert.match(state.detail, /nếu tệp còn hợp lệ/)
  assert.match(speechReviewState(row({ audio_path: 'take.wav', translation_stale: true })).detail, /Dù đã có WAV, bước tạo giọng vẫn chờ/)
})

test('literal pronunciation rules are longest first, case insensitive and do not cascade', () => {
  const options = { pronunciations: 'John = Giôn\nJohn Smith = !!!\nGiôn = ???' }
  assert.equal(speechReviewState(row({ translation: 'JOHN SMITH' }), options).needsFix, true)
  assert.equal(speechReviewState(row({ translation: 'john' }), options).needsFix, false)
  assert.equal(speechReviewState(row({ translation: 'Johnson' }), options).needsFix, false)
  assert.equal(speechReviewState(row({ translation: 'Giôn' }), options).needsFix, true)
})

test('changing pronunciation configurations and reusing them does not leak regex state', () => {
  const segment = row({ translation: 'John' })
  const blocked = { pronunciations: 'John = !!!' }
  assert.equal(speechReviewState(segment, blocked).needsFix, true)
  for (let index = 0; index < 10; index += 1) {
    assert.equal(speechReviewState(segment, { pronunciations: `John = Giôn ${index}` }).needsFix, false)
  }
  assert.equal(speechReviewState(segment, blocked).needsFix, true)
  assert.equal(speechReviewState(segment, blocked).needsFix, true)
})

test('pronunciation literals do not execute regex and respect Unicode word boundaries', () => {
  const options = { pronunciations: 'a.b = !!!\nJohn = ???\nĐan = ...\nipek = !!!' }
  assert.equal(speechReviewState(row({ translation: 'a.b' }), options).needsFix, true)
  assert.equal(speechReviewState(row({ translation: 'axb' }), options).needsFix, false)
  assert.equal(speechReviewState(row({ translation: 'ÀJohn' }), options).needsFix, false)
  assert.equal(speechReviewState(row({ translation: 'đAN' }), options).needsFix, true)
  assert.equal(speechReviewState(row({ translation: 'İPEK' }), options).needsFix, true)
})

test('invalid pronunciation configuration is explicit instead of predicting speech success', () => {
  for (const pronunciations of [null, 'missing separator', 'John = ', 'John = A\njOHN = B', 'a'.repeat(4001)]) {
    const options = { pronunciations }
    assert.equal(speechReviewState(row(), options).needsFix, true)
    assert.ok(required(row(), options).some((warning) => warning.code === 'pronunciation_config'))
  }
})

test('a valid saved line can have an explicitly unsaved blocking preview without changing saved warnings', () => {
  const segment = row({ spoken_text: 'Older recording', audio_path: 'take.wav' })
  assert.equal(speechReviewState(segment, {}, '!!!').needsFix, true)
  assert.deepEqual(segmentReviewWarnings(segment), [])
  assert.equal(speechReviewState(segment).needsFix, false)
})

test('numbers in any supported Unicode script count as speech input and helper does not mutate data', () => {
  const segment = Object.freeze(row({ translation: '٠١٢ १२३ ４５６', duration_warning: 'Kiểm tra nhịp đọc.' }))
  const options = Object.freeze({ pronunciations: 'John = Giôn' })
  assert.equal(speechReviewState(segment, options).needsFix, false)
  segmentReviewWarnings(segment, options)
  assert.equal(segment.translation, '٠١٢ १२३ ４５６')
})

test('manual edit length is not mistaken for a bulk TTS text guard', () => {
  assert.equal(speechReviewState(row({ translation: 'Xin chào '.repeat(300) })).needsFix, false)
})

const timing = (status, findings) => ({ version: 1, key: 'timing', dependency_key: 'current', status, findings, metrics: {} })
const finding = (severity, overrides = {}) => ({ code: 'overflow', severity, phase: 'measured', blocks: severity === 'error' ? ['align', 'mux'] : [], segment_ids: ['one'], message: 'Measured timing finding.', action: 'Review speech.', metrics: {}, key: severity, ...overrides })

test('current informational timing replaces legacy warnings and does not enter review or translation repair', () => {
  const segment = row({ duration_warning: 'Old estimate', warning: 'Old alignment', timing_quality: timing('adjusted', [finding('info')]) })
  assert.deepEqual(segmentReviewWarnings(segment), [])
  assert.equal(canRepairTranslation(segment, segmentReviewWarnings(segment)), false)
  assert.deepEqual(textQualitySummary({ segments: [segment] }), { processed: 1, ready: 0, blocked: 0, review: 0 })
})

test('timing errors stay separate from speech prerequisites and translation repair', () => {
  const segment = row({ timing_quality: timing('blocked', [finding('error')]) })
  const warnings = segmentReviewWarnings(segment)
  assert.equal(warnings.length, 1)
  assert.equal(warnings[0].title, 'Cần xử lý thời gian')
  assert.equal(warnings[0].category, 'timing')
  assert.equal(speechReviewState(segment).needsFix, false)
  assert.equal(canRepairTranslation(segment, warnings), false)
  assert.equal(textQualitySummary({ segments: [segment] }).blocked, 0)
})

test('stale or pending timing receipts stop counting old findings without reviving legacy estimates', () => {
  for (const status of ['stale', 'pending']) {
    assert.deepEqual(segmentReviewWarnings(row({ duration_warning: 'Old estimate', warning: 'Old alignment', timing_quality: timing(status, [finding('error')]) })), [])
  }
})

test('fallback timing summary counts adjusted cues as ready and warning review independently', () => {
  const adjusted = row({ audio_measurement: { frames: 48000, rate: 48000 }, timing_quality: timing('adjusted', [finding('info'), finding('warning')]) })
  const blocked = row({ id: 'two', audio_measurement: { frames: 96000, rate: 48000 }, timing_quality: timing('blocked', [finding('error')]) })
  const stale = row({ id: 'three', timing_quality: timing('stale', [finding('error')]) })
  assert.deepEqual(timingQualitySummary({ segments: [adjusted, blocked, stale] }), { total: 3, measured: 2, ready: 1, adjusted: 1, blocked: 1, review: 1, pending: 1 })
})

test('legacy timing messages count their cue once for review while waiting for a measured receipt', () => {
  const segment = row({ duration_warning: 'Estimate', warning: 'Old alignment' })
  assert.deepEqual(timingQualitySummary({ segments: [segment] }), { total: 1, measured: 0, ready: 0, adjusted: 0, blocked: 0, review: 1, pending: 1 })
})
