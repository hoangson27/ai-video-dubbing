import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as vue from 'vue'
import * as workflow from '../src/workflow.ts'
import * as review from '../src/review.ts'
import * as presentation from '../src/presentation.ts'
import { processingTime } from '../src/timing.ts'

const require = createRequire(import.meta.url)
const cache = new Map()
function load(name) {
  if (cache.has(name)) return cache.get(name)
  const file = new URL(`../src/components/${name}.vue`, import.meta.url)
  const { descriptor } = parse(readFileSync(file, 'utf8'), { filename: file.pathname })
  const compiled = ts.transpileModule(compileScript(descriptor, { id: name, inlineTemplate: true }).content, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', compiled)((id) => {
    if (id === '../workflow') return workflow
    if (id === '../review') return review
    if (id === '../presentation') return presentation
    if (id === '../timing') return { processingTime }
    if (id.endsWith('.vue')) return load(id.split('/').at(-1).replace('.vue', ''))
    return require(id)
  }, module, module.exports)
  cache.set(name, module.exports.default)
  return module.exports.default
}
const render = (name, props) => renderToString(vue.createSSRApp(load(name), props))
function buttons(html) {
  return [...html.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)].map((match) => ({
    attributes: match[1], html: match[2], text: match[2].replace(/<[^>]*>/g, '').trim(),
  }))
}
function button(html, text) {
  const found = buttons(html).find((entry) => entry.text === text)
  assert.ok(found, `Missing button ${text}`)
  return found
}
const busy = (entry) => /aria-busy="true"/.test(entry.attributes)
const spinning = (entry) => /loading-spinner/.test(entry.html)
const operation = (action, target, label = 'Đang lưu…') => ({ action, target, label })
const segment = (id) => ({ id, start: 0, end: 1, text: 'Source', translation: 'Xin chào.', audio_path: 'fixture://voice.wav', translation_needs_review: true })
const job = () => ({ id: 'project-a', source: 'fixture://video.mp4', title: 'Fixture', status: 'ready', warnings: [],
  options: { source_language: 'auto', target_language: 'vi', voice_mode: 'single', voice: 'male', speed: 1, style: '', glossary: '' },
  metadata: { duration: 5 }, segments: [segment('cue-1'), segment('cue-2')] })
function editorProps(overrides = {}) {
  const saved = job()
  return { job: saved, busy: true, ready: true, dirty: true, embedded: true, pausing: false, audio: null,
    drafts: { 'cue-1': 'Tôi đã sửa.', 'cue-2': 'Xin chào.' },
    sourceDrafts: { 'cue-1': { text: 'Edited source', start: 0, end: 1 } }, ...overrides }
}

test('translation save loading belongs only to the selected cue and clears with the command', async () => {
  const props = editorProps({ view: 'translation', operation: operation('save-translation', 'cue-1') })
  const saving = await render('TranscriptEditor', props)
  assert.ok(busy(button(saving, 'Đang lưu…')))
  assert.ok(spinning(button(saving, 'Đang lưu…')))
  assert.equal(busy(button(saving, 'Dịch lại')), false)
  const other = await render('TranscriptEditor', { ...props, operation: operation('save-translation', 'cue-2') })
  assert.equal(busy(button(other, 'Lưu đoạn')), false)
  assert.doesNotMatch(other, /loading-spinner/)
  const done = await render('TranscriptEditor', { ...props, busy: false, operation: null })
  assert.equal(busy(button(done, 'Lưu đoạn')), false)
  assert.doesNotMatch(done, /loading-spinner/)
})

test('source save and speech actions get distinct targeted feedback', async () => {
  const source = await render('TranscriptEditor', editorProps({ view: 'source', operation: operation('save-source', 'cue-1', 'Đang lưu lời gốc…') }))
  assert.ok(busy(button(source, 'Đang lưu lời gốc…')))
  const voice = await render('TranscriptEditor', editorProps({ view: 'voice', operation: operation('regenerate-segment', 'cue-1', 'Đang tạo giọng…') }))
  assert.ok(busy(button(voice, 'Đang tạo giọng…')))
  assert.equal(busy(button(voice, 'Nghe đoạn')), false)
  assert.equal(busy(button(voice, 'Nhập WAV cho đoạn')), false)
})

test('independent speech preview only disables its own listen button', async () => {
  const html = await render('TranscriptEditor', editorProps({ view: 'voice', busy: false, drafts: { 'cue-1': 'Xin chào.' }, previewLoadingId: 'cue-1' }))
  const listen = button(html, 'Đang mở âm thanh…')
  assert.ok(busy(listen))
  assert.match(listen.attributes, /disabled/)
  assert.equal(busy(button(html, 'Tạo lại giọng')), false)
})

test('empty transcript shows a waiting state only when its data is being prepared', async () => {
  const saved = { ...job(), segments: [] }
  const loading = await render('TranscriptEditor', editorProps({ job: saved, processing: true }))
  assert.match(loading, /Đang chuẩn bị lời thoại…/)
  assert.match(loading, /loading-spinner/)
  assert.doesNotMatch(loading, /Chưa có đoạn thoại để chỉnh sửa/)
  const unrelated = await render('TranscriptEditor', editorProps({ job: saved, operation: operation('check', undefined, 'Đang kiểm tra…') }))
  assert.match(unrelated, /Chưa có đoạn thoại để chỉnh sửa/)
  assert.doesNotMatch(unrelated, /loading-spinner/)
})

test('review distinguishes single save from bulk progress without dropping drafts', async () => {
  const saved = job()
  const props = { job: saved, busy: true, selectedId: 'cue-1', drafts: { 'cue-1': 'Tôi đã sửa.', 'cue-2': 'Bản sửa khác.' } }
  const single = await render('TranslationReview', { ...props, operation: operation('save-translation', 'cue-1', 'Đang lưu đoạn…') })
  assert.ok(busy(button(single, 'Đang lưu đoạn…')))
  assert.equal(busy(button(single, 'Lưu tất cả bản sửa (2)')), false)
  assert.match(single, /role="status"[^>]*>[\s\S]*?Đang lưu đoạn…/)
  const bulk = await render('TranslationReview', { ...props, operation: operation('save-translations', saved.id, 'Đang lưu 1/2 đoạn…') })
  assert.ok(busy(button(bulk, 'Đang lưu 1/2 đoạn…')))
  assert.equal(busy(button(bulk, 'Lưu đoạn')), false)
  assert.match(bulk, /Tôi đã sửa\./)
  const other = await render('TranslationReview', { ...props, operation: operation('save-translations', 'another-project') })
  assert.equal(buttons(other).some(busy), false)
})

test('review pause displays progress independently of manual saves', async () => {
  const saved = job()
  const html = await render('TranslationReview', { job: saved, busy: true, processing: true, pausing: true, drafts: { 'cue-1': 'Xin chào.' } })
  assert.ok(busy(button(html, 'Đang chờ tạm dừng')))
  assert.ok(spinning(button(html, 'Đang chờ tạm dừng')))
})

test('voice options indicate only the requested sample voice', async () => {
  const props = { busy: true, ready: true, metadata: null, activity: 'voice', voiceUrl: '', projectSettings: workflow.defaultSettings,
    modelValue: { ...job().options, voice_mode: 'gender', male_voice: 'male', female_voice: 'female', voice: 'fallback' },
    report: { voices: [{ id: 'male', label: 'Nam', gender: 'male' }, { id: 'female', label: 'Nữ', gender: 'female' }, { id: 'fallback', label: 'Dự phòng' }], checks: [] },
    operation: operation('preview-voice', 'female', 'Đang tạo mẫu giọng…') }
  const html = await render('ProjectOptions', props)
  assert.equal(buttons(html).filter(busy).length, 1)
  assert.ok(busy(button(html, 'Đang tạo mẫu giọng…')))
  assert.equal(buttons(html).filter((entry) => entry.text === 'Nghe thử').length, 2)
})

test('presentation save, rendering and cancel use independent command states', async () => {
  const props = { modelValue: presentation.presentationDefaults(), start: 0, busy: true, dirty: true, previewBlock: '',
    duration: 5, media: null, cancelling: false, projectId: 'project-a' }
  const save = await render('PresentationEditor', { ...props, operation: operation('save-presentation', 'project-a', 'Đang lưu âm lượng…') })
  assert.ok(busy(button(save, 'Đang lưu âm lượng…')))
  assert.equal(busy(button(save, 'Xem thử 10 giây')), false)
  const rendering = await render('PresentationEditor', { ...props, rendering: true, cancelling: true })
  assert.ok(busy(button(rendering, 'Đang tạo bản xem thử…')))
  assert.ok(busy(button(rendering, 'Đang hủy…')))
  const other = await render('PresentationEditor', { ...props, operation: operation('save-presentation', 'project-b') })
  assert.equal(buttons(other).some(busy), false)
})
