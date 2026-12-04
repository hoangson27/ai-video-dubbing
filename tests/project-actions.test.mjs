import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import ts from 'typescript'
import * as vue from 'vue'
import * as workflow from '../src/workflow.ts'
import * as presentation from '../src/presentation.ts'
import * as studio from '../src/studio.ts'
import { processingTime } from '../src/timing.ts'

// Exercise the actual App handlers without mounting a WebView or touching real projects.
const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'project-actions-test' }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText

function appState(failure, response = {}, nativeOverrides = {}, { saved = new Map(), tauri = false } = {}) {
  const calls = []
  const settingsCalls = []
  const native = { engine: async (_settings, action, args) => {
    calls.push({ action, ...args })
    settingsCalls.push({ action, settings: { ..._settings } })
    if (failure) throw new Error(failure)
    if (typeof response === 'function') return response(action, args)
    return response
  }, mediaUrl: async (path) => `media:${path}`, pickVideo: async () => null, pickDirectory: async () => null, ...nativeOverrides }
  const module = { exports: {} }
  const imports = (name) => {
    if (name === 'vue') return { ...vue, onMounted() {}, onBeforeUnmount() {} }
    if (name === './workflow') return workflow
    if (name === './presentation') return presentation
    if (name === './studio') return studio
    if (name === './native') return native
    if (name === '@tauri-apps/api/core') return { isTauri: () => tauri }
    if (name === '@tauri-apps/api/event') return { listen: async () => () => {} }
    if (name.endsWith('.vue')) return {}
    return require(name)
  }
  new Function('require', 'module', 'exports', 'localStorage', compiled)(
    imports, module, module.exports, { getItem: (key) => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) },
  )
  const app = module.exports.default.setup({}, { expose() {} })
  const first = { id: 'a', source: 'D:\\first.mp4', title: 'First', status: 'ready', segments: [], options: {} }
  const second = { ...first, id: 'b', source: 'D:\\second.mp4', title: 'Second' }
  app.jobs.value = [first, second]
  app.currentJob.value = first
  app.source.value = first.source
  app.processingSource.value = first.source
  app.sourceUrl.value = 'blob:first-preview'
  app.drafts.value = { cue: 'An unsaved translation' }
  app.sourceDrafts.value = { cue: { text: 'Unsaved source', start: 0, end: 1 } }
  app.segmentAudio.value = { id: 'cue', url: 'blob:first-audio' }
  app.pendingByJob.set(second.id, { cue: 'Saved draft for Second' })
  return { app, calls, settingsCalls, saved, first, second }
}

const settled = () => new Promise(setImmediate)

test('both new-project paths enable fitting even after the current project disabled it', async () => {
  for (const duplicate of [false, true]) {
    const path = 'D:\\new-video.mp4'
    const { app, calls, first } = appState(undefined, (_action, args) => ({
      ...first, id: 'new-project', source: path, options: { ...args.options },
      metadata: { duration: 2, audio_tracks: [] },
    }), { pickVideo: async () => path })
    first.options = { ...app.options.value, auto_resolve_warnings: false, fit_speech_to_cues: false }
    app.showJob(first)
    if (duplicate) { app.duplicateProject(); await settled() }
    else await app.inspectSource(path)
    const created = calls.find((call) => call.action === 'create_project')
    assert.equal(created.options.fit_speech_to_cues, true)
    assert.equal(created.options.auto_resolve_warnings, true)
    assert.equal(app.currentJob.value.options.fit_speech_to_cues, true)
    assert.equal(first.options.fit_speech_to_cues, false)
    assert.deepEqual(calls.map((call) => call.action), ['create_project'])
  }
})

test('loading old global defaults persists Hy-MT once and keeps project-specific models', () => {
  const saved = new Map([
    ['dubbing.settings.v1', JSON.stringify({ ollama_model: 'qwen2.5:3b', projects_dir: 'fixture://projects' })],
    ['dubbing.settings.version', '3'],
  ])
  const { app, first, calls } = appState(undefined, {}, {}, { saved })
  assert.equal(app.settings.value.ollama_model, 'hy-mt3:1.8b-q8_0')
  assert.equal(app.settingsDraft.value.ollama_model, 'hy-mt3:1.8b-q8_0')
  assert.equal(app.settingsDirty.value, false)
  assert.equal(JSON.parse(saved.get('dubbing.settings.v1')).ollama_model, 'hy-mt3:1.8b-q8_0')
  assert.equal(JSON.parse(saved.get('dubbing.settings.v1')).projects_dir, 'fixture://projects')
  assert.equal(saved.get('dubbing.settings.version'), '4')
  first.settings = { ollama_model: 'qwen2.5:3b' }
  app.showJob(first)
  assert.equal(app.projectSettings.value.ollama_model, 'qwen2.5:3b')
  assert.equal(app.projectDirty.value, false)
  assert.deepEqual(calls, [])

  saved.set('dubbing.settings.v1', JSON.stringify({ ollama_model: 'qwen2.5:3b' }))
  assert.equal(appState(undefined, {}, {}, { saved }).app.settings.value.ollama_model, 'qwen2.5:3b')
})

test('saving a selected translation model rechecks that model without overwriting project selections', async () => {
  const response = (action) => action === 'check'
    ? { ready: true, checks: [], voices: [], hardware: { gpus: [] }, model_choices: { whisper: [], ollama: ['hy-mt3:1.8b-q8_0', 'custom:model'] } }
    : []
  const { app, first, saved, calls, settingsCalls } = appState(undefined, response, {}, { tauri: true })
  first.options = { ...app.options.value }
  first.settings = { ollama_model: 'project:model' }
  app.showJob(first)
  app.settingsDraft.value.ollama_model = 'custom:model'
  app.saveSettings()
  await settled()
  assert.equal(app.settings.value.ollama_model, 'custom:model')
  assert.equal(app.settingsDirty.value, false)
  assert.equal(JSON.parse(saved.get('dubbing.settings.v1')).ollama_model, 'custom:model')
  assert.equal(settingsCalls.find((call) => call.action === 'check').settings.ollama_model, 'custom:model')
  assert.equal(app.ready.value, true)
  assert.deepEqual(app.report.value.model_choices.ollama, ['hy-mt3:1.8b-q8_0', 'custom:model'])
  assert.equal(app.projectSettings.value.ollama_model, 'project:model')
  assert.equal(app.projectDirty.value, false)
  assert.equal(calls.some((call) => call.action === 'update_project'), false)
})

test('saving new globals refreshes inherited models without turning untouched projects into model overrides', async () => {
  const { app, first, second, calls } = appState()
  app.showJob(first)
  app.options.value.style = 'An unsaved style'
  app.showJob(second)
  app.settingsDraft.value.ollama_model = 'custom:model'
  app.saveSettings()
  await settled()
  assert.equal(app.projectSettings.value.ollama_model, 'custom:model')
  assert.equal(app.projectDirty.value, false)
  app.showJob(first)
  assert.equal(app.projectSettings.value.ollama_model, 'custom:model')
  assert.equal(app.options.value.style, 'An unsaved style')
  assert.equal(first.settings, undefined)
  assert.equal(second.settings, undefined)
  assert.deepEqual(calls, [])
})

test('saving new globals preserves unsaved project model choices', () => {
  const { app, first, second } = appState()
  app.showJob(first)
  app.projectSettings.value.ollama_model = 'draft:model'
  app.showJob(second)
  app.settingsDraft.value.ollama_model = 'custom:model'
  app.saveSettings()
  app.showJob(first)
  assert.equal(app.projectSettings.value.ollama_model, 'draft:model')
  assert.equal(app.projectDirty.value, true)
})

function deferred() {
  let resolve, reject
  const promise = new Promise((accept, fail) => { resolve = accept; reject = fail })
  return { promise, resolve, reject }
}

test('command loading starts immediately, ignores repeat clicks and clears after failure', async () => {
  const waiting = deferred()
  const { app, first, calls } = appState(undefined, () => waiting.promise)
  first.segments = [{ id: 'cue', text: 'Source', translation: 'Cũ', start: 0, end: 1 }]
  app.showJob(first)
  await vue.nextTick()
  app.drafts.value.cue = 'Bản sửa'
  const pending = app.saveReviewSegments(first.segments)
  assert.deepEqual(app.operation.value, { action: 'save-translation', target: 'cue', label: 'Đang lưu bản dịch…' })
  assert.equal(app.busy.value, true)
  await app.saveReviewSegments(first.segments)
  assert.equal(calls.length, 1)
  waiting.reject(new Error('Storage failed'))
  await pending
  assert.equal(app.operation.value, null)
  assert.equal(app.busy.value, false)
  assert.match(app.reviewError.value, /Storage failed/)
  assert.equal(app.drafts.value.cue, 'Bản sửa')
})

test('cancelling the file picker clears its loading without reporting an error', async () => {
  const waiting = deferred()
  const { app, calls } = appState(undefined, {}, { pickVideo: () => waiting.promise })
  app.chooseVideo()
  assert.equal(app.operation.value.action, 'choose-video')
  waiting.resolve(null)
  await settled()
  assert.equal(app.operation.value, null)
  assert.equal(app.busy.value, false)
  assert.equal(app.error.value, '')
  assert.deepEqual(calls, [])
})

test('bulk loading reports persisted progress and clears on success even with a single edit', async () => {
  const waiting = deferred()
  const { app, first } = appState(undefined, () => waiting.promise)
  first.segments = [{ id: 'cue', text: 'Source', translation: 'Cũ', start: 0, end: 1 }]
  app.showJob(first)
  await vue.nextTick()
  app.drafts.value.cue = 'Bản sửa'
  const pending = app.saveReviewSegments(first.segments, true)
  assert.equal(app.operation.value.action, 'save-translations')
  assert.equal(app.operation.value.target, first.id)
  assert.match(app.operation.value.label, /0\/1/)
  waiting.resolve({ ...first, segments: [{ ...first.segments[0], translation: 'Bản sửa' }] })
  await pending
  assert.equal(app.operation.value, null)
  assert.equal(app.busy.value, false)
  assert.match(app.reviewNotice.value, /1\/1/)
})

test('media loading follows the newest request and stale completions do not clear it', async () => {
  const waits = [deferred(), deferred(), deferred()]
  let index = 0
  const { app, first, second } = appState(undefined, {}, { mediaUrl: () => waits[index++].promise })
  const old = app.previewSegment({ id: 'one', audio_path: 'one.wav' })
  assert.equal(app.segmentLoadingId.value, 'one')
  const latest = app.previewSegment({ id: 'two', audio_path: 'two.wav' })
  waits[0].resolve('media:one'); await old
  assert.equal(app.segmentLoadingId.value, 'two')
  waits[1].resolve('media:two'); await latest
  assert.equal(app.segmentLoadingId.value, '')
  assert.equal(app.segmentAudio.value.id, 'two')
  const artifact = app.previewArtifact('output.mp4')
  assert.equal(app.artifactLoadingPath.value, 'output.mp4')
  app.showJob(second)
  assert.equal(app.artifactLoadingPath.value, '')
  waits[2].resolve('media:old-output'); await artifact
  assert.equal(app.resultMedia.value, null)
  assert.equal(app.artifactLoadingPath.value, '')
  assert.equal(app.currentJob.value.id, second.id)
})

test('source and artifact loading clear after errors without letting an old source error replace the new request', async () => {
  const waits = [deferred(), deferred(), deferred()]
  let index = 0
  const { app, first } = appState(undefined, {}, { mediaUrl: () => waits[index++].promise })
  const old = app.loadSourceMedia(first)
  const latest = app.loadSourceMedia(first)
  assert.equal(app.sourceMediaLoading.value, true)
  waits[0].reject(new Error('Old source error')); await old
  assert.equal(app.sourceMediaLoading.value, true)
  assert.equal(app.videoError.value, false)
  waits[1].resolve('media:latest'); await latest
  assert.equal(app.sourceMediaLoading.value, false)
  assert.equal(app.sourceUrl.value, 'media:latest')
  const artifact = app.previewArtifact('missing.mp4')
  waits[2].reject(new Error('Missing media')); await artifact
  assert.equal(app.artifactLoadingPath.value, '')
  assert.equal(app.error.value, 'Missing media')
  assert.equal(app.busy.value, false, 'Preview loading must not reserve the command lock')
})

test('large project updates reconcile source drafts without repeated full cue scans', () => {
  const { app, first } = appState()
  const count = 200
  let identityReads = 0
  const segments = Array.from({ length: count }, (_, index) => ({
    get id() { identityReads++; return `cue-${index}` },
    text: `Source ${index}`, translation: `Bản dịch ${index}`, start: index, end: index + .8,
  }))
  app.showJob({ ...first, segments })
  app.sourceDrafts.value['cue-12'] = { text: 'An unsaved source edit', start: 12.1, end: 12.7 }
  app.drafts.value['cue-12'] = 'An unsaved translation'
  const incoming = segments.map((segment) => ({ ...segment })).reverse()
  incoming.find((segment) => segment.id === 'cue-13').text = 'A newly saved source'
  identityReads = 0
  app.storeJob({ ...first, segments: incoming })
  assert.ok(identityReads <= count * 20, `Source reconciliation repeatedly scanned previous cues (${identityReads} identity reads)`)
  assert.deepEqual(app.sourceDrafts.value['cue-12'], { text: 'An unsaved source edit', start: 12.1, end: 12.7 })
  assert.equal(app.sourceDrafts.value['cue-13'].text, 'A newly saved source')
  assert.equal(app.drafts.value['cue-12'], 'An unsaved translation')
})

test('source reconciliation preserves pending edits across project switches and cue additions or removals', () => {
  const { app, first, second } = appState()
  const cue = (id, text) => ({ id, text, translation: `Bản dịch ${id}`, start: 0, end: 1 })
  const initial = { ...first, segments: [cue('keep', 'Original'), cue('remove', 'Removed')] }
  app.showJob(initial)
  app.sourceDrafts.value.keep = { text: 'Unsaved source', start: .1, end: .9 }
  app.drafts.value.keep = 'Unsaved translation'
  app.storeJob({ ...second, segments: [cue('keep', 'Other project source')] })
  assert.equal(app.sourceDrafts.value.keep.text, 'Other project source')
  const returned = { ...first, segments: [cue('new', 'Added source'), cue('keep', 'Updated saved source')] }
  app.storeJob(returned)
  assert.deepEqual(Object.keys(app.sourceDrafts.value), ['new', 'keep'])
  assert.deepEqual(app.sourceDrafts.value.keep, { text: 'Unsaved source', start: .1, end: .9 })
  assert.equal(app.sourceDrafts.value.new.text, 'Added source')
  assert.equal(app.drafts.value.keep, 'Unsaved translation')
})

test('warning review opens without losing drafts and closes when switching projects', async () => {
  const { app, first, second } = appState()
  first.segments = [{ id: 'review-1', text: 'Hello', translation: '', start: 0, end: 1, translation_error: 'Empty output' }]
  app.showJob(first)
  app.drafts.value['review-1'] = 'Bản sửa chưa lưu'
  app.openReview()
  assert.equal(app.reviewOpen.value, true)
  assert.equal(app.followColumns.value, false)
  app.closeReview()
  assert.equal(app.drafts.value['review-1'], 'Bản sửa chưa lưu')
  app.openReview()
  app.showJob(second)
  await vue.nextTick()
  assert.equal(app.reviewOpen.value, false)
  app.showJob(first)
  assert.equal(app.drafts.value['review-1'], 'Bản sửa chưa lưu')
})

test('review saves offline using the existing manual edit API and updates shared drafts', async () => {
  const response = {}
  const { app, first, calls } = appState(undefined, response)
  first.segments = [{ id: 'review-1', text: 'Hello', translation: '', start: 0, end: 1, translation_error: 'Empty output' }]
  app.showJob(first)
  app.openReview()
  app.drafts.value['review-1'] = 'Xin chào'
  Object.assign(response, first, { segments: [{ ...first.segments[0], translation: 'Xin chào', translation_error: null }] })
  await app.saveReviewSegments(first.segments)
  assert.deepEqual(calls.map(({ action, segment_id, text }) => ({ action, segment_id, text })), [
    { action: 'edit_segment', segment_id: 'review-1', text: 'Xin chào' },
  ])
  assert.equal(app.drafts.value['review-1'], 'Xin chào')
  assert.equal(app.editorDirty.value, false)
  assert.match(app.reviewNotice.value, /Đã lưu/)
})

test('bulk review saving uses one request and keeps every draft if the batch fails', async () => {
  const { app, first, calls } = appState('disk full')
  first.segments = [1, 2, 3].map((index) => ({ id: `review-${index}`, text: 'Source', translation: '', start: index, end: index + 1, translation_error: 'Empty output' }))
  app.showJob(first)
  for (const row of first.segments) app.drafts.value[row.id] = `Bản sửa ${row.id}`
  await app.saveReviewSegments(first.segments, true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'edit_segments')
  assert.deepEqual(calls[0].edits, first.segments.map((row) => ({ id: row.id, text: `Bản sửa ${row.id}` })))
  assert.equal(app.currentJob.value.segments[0].translation, '')
  assert.equal(app.drafts.value['review-1'], 'Bản sửa review-1')
  assert.equal(app.drafts.value['review-2'], 'Bản sửa review-2')
  assert.equal(app.drafts.value['review-3'], 'Bản sửa review-3')
  assert.match(app.reviewError.value, /disk full/)
  assert.equal(app.busy.value, false)
})

test('save all commits many translations once and keeps unrelated drafts and source edits', async () => {
  const { app, first, calls } = appState(undefined, (_action, args) => ({
    ...first,
    segments: first.segments.map((row) => ({ ...row, translation: args.edits.find((edit) => edit.id === row.id)?.text ?? row.translation })),
  }))
  first.segments = [1, 2, 3].map((index) => ({ id: `review-${index}`, text: 'Source', translation: 'Old', start: index, end: index + 1 }))
  app.showJob(first)
  app.drafts.value['review-1'] = '  Bản sửa một.  '
  app.drafts.value['review-2'] = 'Bản sửa hai.'
  app.drafts.value['review-3'] = 'Bản nháp chưa chọn.'
  app.sourceDrafts.value['review-1'].text = 'Unsaved source'
  await app.saveReviewSegments(first.segments.slice(0, 2), true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'edit_segments')
  assert.deepEqual(calls[0].edits, [{ id: 'review-1', text: 'Bản sửa một.' }, { id: 'review-2', text: 'Bản sửa hai.' }])
  assert.equal(app.currentJob.value.segments[0].translation, 'Bản sửa một.')
  assert.equal(app.drafts.value['review-3'], 'Bản nháp chưa chọn.')
  assert.equal(app.sourceDrafts.value['review-1'].text, 'Unsaved source')
  assert.match(app.reviewNotice.value, /2\/2/)
  assert.equal(app.busy.value, false)
})

test('review validates the entire save selection before writing any cue', async () => {
  const { app, first, calls } = appState()
  first.segments = [1, 2].map((index) => ({ id: `review-${index}`, text: 'Source', translation: 'Old', start: index, end: index + 1 }))
  app.showJob(first)
  await vue.nextTick()
  app.drafts.value['review-1'] = 'Valid edit'
  app.drafts.value['review-2'] = 'x'.repeat(2001)
  await app.saveReviewSegments(first.segments)
  assert.equal(calls.length, 0)
  assert.match(app.reviewError.value, /2.000|2000/)
  assert.equal(app.drafts.value['review-1'], 'Valid edit')
})

test('review confirmation saves an unchanged stale translation without needing an AI check', async () => {
  const response = {}
  const { app, first, calls } = appState(undefined, response)
  first.segments = [{ id: 'review-1', text: 'Hello', translation: 'Xin chào', start: 0, end: 1, translation_stale: true }]
  app.showJob(first)
  Object.assign(response, first, { segments: [{ ...first.segments[0], translation_stale: false }] })
  await app.saveReviewSegments(first.segments)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'edit_segment')
  assert.equal(calls[0].text, 'Xin chào')
})

test('structured progress follows cue IDs only during a matching live operation and resets on stage or project changes', async () => {
  const { app, first, second } = appState()
  first.segments = [{ id: 'cue-1', text: 'First', start: 0, end: 1, translation: 'Một' }, { id: 'cue-45', text: 'Original', start: 2, end: 3, translation: '' }]
  app.showJob(first)
  await vue.nextTick()
  const output = { type: 'progress', stage: 'translate', progress: 42, message: 'Translated a batch', segment_id: 'cue-45' }
  app.onEngineEvent(output)
  assert.equal(app.progressCue.value, null, 'Idle events must not move a column')
  app.activity.value = 'run'
  app.onEngineEvent(output)
  assert.deepEqual(app.progressCue.value, { stage: 'translate', id: 'cue-45' })
  assert.equal(app.selectedCueId.value, 'cue-1')
  assert.equal(app.seekRequest.value, null, 'Following output must not seek or play the source video')
  app.onEngineEvent({ ...output, segment_id: 'unknown-cue' })
  assert.deepEqual(app.progressCue.value, { stage: 'translate', id: 'cue-45' })
  app.onEngineEvent({ type: 'progress', stage: 'synthesize', progress: 52, message: 'Preparing voice' })
  assert.equal(app.progressCue.value, null)
  app.onEngineEvent({ ...output, stage: 'synthesize' })
  assert.deepEqual(app.progressCue.value, { stage: 'synthesize', id: 'cue-45' })
  app.followColumns.value = false
  app.onEngineEvent({ type: 'project', data: { ...first } })
  await vue.nextTick()
  assert.equal(app.followColumns.value, false, 'A checkpoint must preserve the shared manual pause')
  app.showJob(second)
  await vue.nextTick()
  assert.equal(app.progressCue.value, null)
  assert.equal(app.followColumns.value, true, 'A new project starts synchronized following enabled')
})

test('new and legacy project forms default to Vietnamese without changing saved options', () => {
  const { app, calls, first } = appState()
  assert.equal(app.options.value.target_language, 'vi')
  app.showJob(first)
  assert.equal(app.options.value.target_language, 'vi')
  assert.equal(first.options.target_language, undefined)
  assert.equal(workflow.projectOptionsChanged(app.options.value, first.options), false)
  assert.deepEqual(calls, [])
})

test('opening a different video clears the former proxy and selected cue state', async () => {
  const { app, first, second } = appState()
  app.showJob(first)
  app.usingProxy.value = true
  app.sourceUrl.value = 'media:old-proxy.mp4'
  app.selectedCueId.value = 'old-cue'
  app.seekRequest.value = { time: 95, nonce: 1 }
  app.showJob(second)
  await vue.nextTick()
  assert.equal(app.usingProxy.value, false)
  assert.equal(app.sourceUrl.value, '')
  assert.equal(app.selectedCueId.value, '')
  assert.equal(app.seekRequest.value, null)
})

test('opening verbatim model output containing surrounding whitespace does not invent unsaved edits', () => {
  const { app, first } = appState()
  first.segments = [{ id: 'raw', text: 'Source', start: 0, end: 1, translation: '  Xin chào\n' }]
  app.showJob(first)
  assert.equal(app.drafts.value.raw, '  Xin chào\n')
  assert.equal(app.editorDirty.value, false)
  assert.equal(app.allDirty.value, false)
})

test('live translation checkpoints hydrate previously untranslated drafts without inventing unsaved changes', () => {
  for (const translation of [undefined, null]) {
    const { app, first } = appState()
    first.segments = [{ id: 'pending', text: 'Source', start: 0, end: 1, translation }]
    app.showJob(first)
    assert.equal(app.drafts.value.pending, '')
    app.activity.value = 'run'
    app.onEngineEvent({ type: 'project', data: {
      ...first, status: 'running', stage: 'translate',
      segments: [{ ...first.segments[0], translation: '  Kết quả model mới\n' }],
    } })
    assert.equal(app.drafts.value.pending, '  Kết quả model mới\n')
    assert.equal(app.editorDirty.value, false)
    assert.equal(app.sourceDirty.value, false)
    assert.equal(app.allDirty.value, false)
  }
})

test('media requested for a previous project cannot replace the current project preview', async () => {
  const { app, first, second } = appState()
  app.showJob(first)
  const artifact = app.previewArtifact('D:\\first-output.mp4')
  const speech = app.previewSegment({ id: 'cue', audio_path: 'D:\\first-cue.wav' })
  const source = app.loadSourceMedia(first)
  app.showJob(second)
  await Promise.all([artifact, speech, source])
  assert.equal(app.resultMedia.value, null)
  assert.equal(app.segmentAudio.value, null)
  assert.equal(app.sourceUrl.value, '')
  await app.loadSourceMedia(second)
  assert.equal(app.sourceUrl.value, 'media:D:\\second.mp4')
})

test('project option and model drafts survive switches and clear after an explicit save', async () => {
  const response = {}
  const { app, first, second, calls } = appState(undefined, response)
  app.showJob(first)
  app.options.value.glossary = 'Alice = An'
  app.projectSettings.value.whisper_model = 'small'
  assert.equal(app.projectDirty.value, true)
  app.showJob(second)
  assert.notEqual(app.options.value.glossary, 'Alice = An')
  app.showJob(first)
  assert.equal(app.options.value.glossary, 'Alice = An')
  assert.equal(app.projectSettings.value.whisper_model, 'small')
  assert.equal(app.projectDirty.value, true)
  Object.assign(response, first, { options: { ...app.options.value }, settings: { whisper_model: 'small' } })
  app.updateProject()
  await settled()
  assert.equal(calls[0].action, 'update_project')
  assert.equal(app.projectDirty.value, false)
  app.showJob(second)
  app.showJob({ ...response, options: { ...response.options, glossary: 'New saved glossary' } })
  assert.equal(app.options.value.glossary, 'New saved glossary')
})

test('reopening the current project preserves its newest option draft instead of an older snapshot', () => {
  const { app, first, second } = appState()
  app.showJob(first)
  app.options.value.glossary = 'First draft'
  app.showJob(second)
  app.showJob(first)
  app.options.value.glossary = 'Second draft'
  app.projectSettings.value.whisper_model = 'medium'
  app.showJob({ ...first })
  assert.equal(app.options.value.glossary, 'Second draft')
  assert.equal(app.projectSettings.value.whisper_model, 'medium')
  assert.equal(app.projectDirty.value, true)
})

test('presentation drafts survive project events and switching projects, and block automatic export', async () => {
  const { app, calls, first, second } = appState()
  app.showJob(first)
  assert.equal(app.presentationDraft.value.audio.original_volume, 100)
  app.presentationDraft.value.audio.original_volume = 80
  app.storeJob({ ...first, stage: 'align' })
  assert.equal(app.presentationDraft.value.audio.original_volume, 80)
  app.showJob({ ...second, presentation: { audio: { original_volume: 40, dubbed_volume: 90 } } })
  assert.equal(app.presentationDraft.value.audio.original_volume, 40)
  app.showJob(first)
  assert.equal(app.presentationDraft.value.audio.original_volume, 80)
  assert.equal(app.presentationDirty.value, true)
  app.report.value = { ready: true, checks: [], voices: [], hardware: { gpus: [] } }
  app.processVideo()
  app.exportJob()
  app.runStage('mux')
  await settled()
  assert.deepEqual(calls, [])
})

test('saving presentation persists only its settings and clears its draft without AI readiness', async () => {
  const updated = {}
  const { app, calls, first } = appState(undefined, updated)
  app.showJob(first)
  app.presentationDraft.value.audio.dubbed_volume = 90
  Object.assign(updated, first, { presentation: structuredClone(vue.toRaw(app.presentationDraft.value)) })
  app.savePresentation()
  await settled()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'update_project')
  assert.equal(calls[0].presentation.audio.dubbed_volume, 90)
  assert.equal(calls[0].options, undefined)
  assert.equal(app.presentationDirty.value, false)
})

test('presentation preview sends unsaved settings and chosen start and resolves registered media', async () => {
  const updated = {}
  const { app, calls, first } = appState(undefined, updated)
  first.metadata = { duration: 30, width: 1920, height: 1080, fps: 30, audio_tracks: [] }
  first.stages = { align: { status: 'ready' }, probe: { status: 'ready' } }
  first.artifacts = { dubbed: 'aligned.wav' }
  app.showJob(first)
  app.presentationDraft.value.audio.original_volume = 0
  app.presentationStart.value = 7
  Object.assign(updated, first, { artifacts: { ...first.artifacts, presentation_preview: 'preview.mp4' } })
  app.previewPresentation()
  await settled()
  assert.equal(calls[0].action, 'preview_presentation')
  assert.equal(calls[0].presentation.audio.original_volume, 0)
  assert.equal(calls[0].start, 7)
  assert.equal(calls[0].duration, 10)
  assert.equal(app.presentationMedia.value.url, 'media:preview.mp4')
  assert.equal(app.presentationDirty.value, true)
})

test('export remains available with aligned audio when optional AI dependencies are unavailable', async () => {
  const { app, calls, first } = appState(undefined, new Promise(() => {}))
  first.stages = { align: { status: 'ready' }, probe: { status: 'ready' } }
  first.artifacts = { dubbed: 'aligned.wav' }
  app.showJob(first)
  app.exportJob()
  await settled()
  assert.equal(calls[0]?.action, 'export')
})

test('changing preview settings marks the existing rendition stale and invalid starts never render', async () => {
  const { app, calls, first } = appState()
  first.metadata = { duration: 30 }
  first.stages = { align: { status: 'ready' } }
  first.artifacts = { dubbed: 'aligned.wav' }
  app.showJob(first)
  app.presentationMedia.value = {
    url: 'media:old-preview.mp4', alignment: 'current', start: 0, audioPath: 'aligned.wav',
    presentation: presentation.presentationDefaults(app.presentationDraft.value),
  }
  assert.equal(app.presentationMediaStale.value, false)
  app.presentationDraft.value.audio.original_volume = 20
  await vue.nextTick()
  assert.equal(app.presentationMedia.value.url, 'media:old-preview.mp4')
  assert.equal(app.presentationMediaStale.value, true)
  app.presentationStart.value = 30
  app.previewPresentation()
  await settled()
  assert.deepEqual(calls, [])
})

test('preview can play the earlier alignment while the new alignment is waiting to run', async () => {
  const updated = {}
  const { app, calls, first } = appState(undefined, updated)
  first.metadata = { duration: 30 }
  first.stages = { align: { status: 'stale' }, probe: { status: 'ready' } }
  first.artifacts = { dubbed: 'old.wav', alignment_before: 'old.wav' }
  app.showJob(first)
  app.presentationStart.value = 7
  Object.assign(updated, first, { artifacts: { ...first.artifacts, presentation_preview: 'before.mp4' } })
  app.previewPresentation('before')
  await settled()
  assert.equal(calls[0].alignment, 'before')
  assert.equal(calls[0].start, 7)
  assert.equal(app.presentationMedia.value.url, 'media:before.mp4')
  assert.equal(app.presentationMedia.value.alignment, 'before')
})

test('starting a new processing request freezes a stale old running timer until a fresh event arrives', async () => {
  for (const method of ['processVideo', 'runStage', 'exportJob']) {
    const { app, calls, first } = appState(undefined, new Promise(() => {}))
    first.options = { ...app.options.value, voice: 'preset' }
    first.settings = { ...app.settings.value }
    first.timing = { started_at: 100, finished_at: null, elapsed_ms: 12000, active_since: 112,
      run_started_at: 100, run_elapsed_ms: 12000, run_count: 1, status: 'running', interrupted: false }
    app.options.value = { ...first.options }
    app.projectSettings.value = { ...first.settings }
    app.report.value = { ready: true, checks: [], voices: [{ id: 'preset', label: 'Preset' }], hardware: { gpus: [] } }
    if (method === 'runStage') app.runStage('probe')
    else app[method]()
    await settled()
    assert.equal(calls.length, 1, method)
    assert.equal(processingTime(app.currentJob.value.timing, true, 500000).totalMs, 12000, method)
  }
})

test('legacy option normalization does not create a false draft or discard real option edits', () => {
  const { app, first } = appState()
  first.options = { voice: 'preset', glossary: '', source_language: 'auto', speed: 1, style: '' }
  app.options.value = { ...first.options }
  app.projectSettings.value = { ...app.settings.value }
  assert.equal(app.projectDirty.value, false)
  const normalized = { ...first, options: { voice_mode: 'single', male_voice: '', female_voice: '', ...first.options } }
  app.storeJob(normalized)
  assert.equal(app.projectDirty.value, false)
  app.options.value.glossary = 'An unsaved glossary'
  app.storeJob({ ...normalized, options: { ...normalized.options } })
  assert.equal(app.options.value.glossary, 'An unsaved glossary')
  assert.equal(app.projectDirty.value, true)
})

test('saved two-voice projects cannot bypass missing classifier readiness from project controls', async () => {
  const { app, calls, first } = appState()
  first.options = { ...app.options.value, voice: 'm', voice_mode: 'gender', male_voice: 'm', female_voice: 'f' }
  first.settings = { ...app.settings.value }
  first.stages = { synthesize: { status: 'pending' }, translate: { status: 'ready' } }
  app.options.value = { ...first.options }
  app.projectSettings.value = { ...first.settings }
  app.report.value = { ready: true, checks: [{ id: 'voice_gender', status: 'missing' }], voices: [{ id: 'm', label: 'Male' }, { id: 'f', label: 'Female' }], hardware: { gpus: [] } }
  app.processVideo()
  await settled()
  assert.deepEqual(calls, [])
  assert.match(app.hint.value, /Hệ thống/)
  app.runStage('synthesize')
  await settled()
  assert.deepEqual(calls, [])
})

test('correcting a voice label saves only the override and preserves translation drafts', async () => {
  const updated = {}
  const { app, calls, first } = appState(undefined, updated)
  const segment = { id: 'cue', start: 0, end: 1, text: 'Hello', translation: 'Xin chào', voice_gender: 'male' }
  first.segments = [segment]
  first.options = { ...app.options.value, voice_mode: 'gender', male_voice: 'm', female_voice: 'f' }
  Object.assign(updated, first, { segments: [{ ...segment, voice_gender_override: 'female' }] })
  app.setSegmentVoice(segment, 'female')
  await settled()
  assert.deepEqual(calls, [{ action: 'update_project', job_id: first.id, voice_overrides: { cue: 'female' } }])
  assert.equal(app.currentJob.value.segments[0].voice_gender_override, 'female')
  assert.equal(app.drafts.value.cue, 'An unsaved translation')
  assert.equal(app.segmentAudio.value, null)
})

test('changing a saved project ASR model becomes dirty and persists the explicit selection', async () => {
  const updated = {}
  const { app, calls, first } = appState(undefined, updated)
  first.settings = { ...workflow.defaultSettings, whisper_model: 'small' }
  app.projectSettings.value = { ...first.settings }
  app.options.value = { ...first.options }
  app.drafts.value = {}
  app.sourceDrafts.value = {}
  assert.equal(app.projectDirty.value, false)
  app.projectSettings.value.whisper_model = 'large-v3-turbo'
  assert.equal(app.projectDirty.value, true)
  Object.assign(updated, first, { settings: { ...first.settings, whisper_model: 'large-v3-turbo' } })
  app.updateProject()
  await settled()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'update_project')
  assert.equal(calls[0].job_id, first.id)
  assert.equal(calls[0].settings.whisper_model, 'large-v3-turbo')
  assert.equal(app.projectSettings.value.whisper_model, 'large-v3-turbo')
  assert.equal(app.projectDirty.value, false)
})

test('saving automatic warning processing persists both flags and keeps pending project edits', async () => {
  const waiting = deferred()
  const { app, calls, first } = appState(undefined, () => waiting.promise)
  first.options = { ...app.options.value, style: 'Saved style', fit_speech_to_cues: false, auto_resolve_warnings: false }
  app.showJob(first)
  app.options.value.style = 'Unsaved style'
  const checkbox = { checked: true }
  const saving = app.saveAlignmentPreference({ target: checkbox })
  assert.equal(checkbox.checked, false)
  assert.deepEqual(calls, [{ action: 'update_project', job_id: first.id, options: { auto_resolve_warnings: true, fit_speech_to_cues: true } }])
  waiting.resolve({ ...first, options: { ...first.options, auto_resolve_warnings: true, fit_speech_to_cues: true }, stages: { align: { status: 'stale' } } })
  await saving
  assert.equal(app.currentJob.value.options.fit_speech_to_cues, true)
  assert.equal(app.options.value.fit_speech_to_cues, true)
  assert.equal(app.options.value.style, 'Unsaved style')
  assert.equal(app.projectDirty.value, true)
})

test('enabling warning processing saves then resolves once within the same cancellable operation', async () => {
  const saving = deferred(), aligning = deferred()
  const { app, calls, first } = appState(undefined, (action) => action === 'update_project' ? saving.promise : aligning.promise)
  first.options = { ...app.options.value, fit_speech_to_cues: false, auto_resolve_warnings: false }
  first.segments = [{ id: 'cue', text: 'Source', translation: 'Bản dịch', start: 0, end: 1, audio_path: 'cue.wav' }]
  first.stages = { probe: { status: 'ready' }, synthesize: { status: 'ready' }, align: { status: 'ready' } }
  app.report.value = { ready: true, checks: [], voices: [], hardware: { gpus: [] } }
  app.drafts.value = {}; app.sourceDrafts.value = {}
  app.showJob(first)
  const pending = app.saveAlignmentPreference({ target: { checked: true } })
  await app.saveAlignmentPreference({ target: { checked: true } })
  assert.equal(calls.length, 1)
  saving.resolve({ ...first, options: { ...first.options, auto_resolve_warnings: true, fit_speech_to_cues: true }, stages: { ...first.stages, align: { status: 'stale' } } })
  await settled()
  assert.deepEqual(calls.map((call) => call.action), ['update_project', 'resolve_warnings'])
  assert.deepEqual(calls[1], { action: 'resolve_warnings', job_id: first.id })
  assert.equal(app.busy.value, true)
  assert.equal(app.canCancel.value, true)
  aligning.resolve({ ...first, options: { ...first.options, fit_speech_to_cues: true }, status: 'paused', pause_reason: 'timing_review_required', error: null })
  await pending
  assert.equal(app.busy.value, false)
  assert.equal(app.error.value, '')
  assert.match(app.processMessage.value, /thời gian/)
  assert.equal(app.currentJob.value.options.fit_speech_to_cues, true)
})

test('manual warning resolution and undo preserve unsaved drafts and reject unlisted history IDs', async () => {
  const { app, first, calls } = appState()
  first.options = { ...app.options.value, auto_resolve_warnings: true }
  first.warning_resolution_history = [{ id: 'owned-run', state: 'completed', created: 1 }]
  app.showJob(first)
  app.options.value.style = 'Unsaved style'
  await app.resolveWarnings()
  await app.restoreWarningResolution('owned-run')
  assert.deepEqual(calls, [])
  assert.equal(app.options.value.style, 'Unsaved style')
  app.options.value.style = first.options.style
  await app.restoreWarningResolution('unknown-run')
  assert.deepEqual(calls, [])
})

test('warning processing preserves pause and cancel control and finishes with saved outcome state', async () => {
  for (const control of ['pause', 'cancel']) {
    const waiting = deferred(), nativeControls = []
    const { app, first, calls } = appState(undefined, () => waiting.promise, {
      pauseEngine: async () => nativeControls.push('pause'), cancelEngine: async () => nativeControls.push('cancel'),
    })
    first.options = { ...app.options.value, auto_resolve_warnings: true }
    first.segments = [{ id: 'cue', start: 0, end: 1, text: 'Source', translation: 'Bản dịch' }]
    app.drafts.value = {}; app.sourceDrafts.value = {}
    app.report.value = { ready: true, checks: [], voices: [], hardware: { gpus: [] } }
    app.showJob(first)
    const processing = app.resolveWarnings()
    assert.deepEqual(calls, [{ action: 'resolve_warnings', job_id: first.id }])
    assert.equal(app.canCancel.value, true)
    await app[control]()
    assert.deepEqual(nativeControls, [control])
    waiting.resolve({ ...first, status: control === 'pause' ? 'paused' : 'cancelled', warning_resolution: {
      version: 1, id: 'run', state: 'paused', phase: 'translation', created: 1,
      summary: { total: 1, fixed: 0, remaining: 1, attempted: 1, blocked: 0 }, items: [],
    } })
    await processing
    assert.equal(app.canCancel.value, false)
    assert.equal(app.busy.value, false)
    assert.equal(app.currentJob.value.warning_resolution.state, 'paused')
    assert.match(app.hint.value, /tạm dừng|Đã dừng/)
  }
})

test('enabling fitting before audio is ready saves the preference and explains the next synthesis', async () => {
  const { app, calls, first } = appState(undefined, (action) => ({ ...first, options: { ...first.options, fit_speech_to_cues: true } }))
  app.showJob(first)
  await app.saveAlignmentPreference({ target: { checked: true } })
  assert.deepEqual(calls.map((call) => call.action), ['update_project'])
  assert.match(app.hint.value, /chờ.*giọng|giọng.*tiếp theo/i)
  app.showJob(app.currentJob.value)
  await settled()
  assert.equal(calls.length, 1, 'Opening the saved preference must never schedule another alignment')
})

test('speech proposal stays unapplied and failed approval keeps the manual draft for retry', async () => {
  const { app, calls, first } = appState(undefined, (action) => {
    if (action === 'propose_spoken_text') return { ...first, segments: [{ ...first.segments[0], speech_proposal: { text: 'Lời ngắn.', base_key: 'base', status: 'proposed' } }] }
    throw new Error('Cannot save speech')
  })
  first.segments = [{ id: 'cue', text: 'Source', translation: 'Bản dịch đầy đủ.', start: 0, end: 1, audio_path: 'cue.wav' }]
  app.showJob(first)
  app.drafts.value.cue = first.segments[0].translation
  app.sourceDrafts.value.cue = { text: 'Source', start: 0, end: 1 }
  await app.runSpeechAction('propose_spoken_text', first.segments[0])
  assert.deepEqual(calls.map((call) => call.action), ['propose_spoken_text'])
  assert.equal(app.currentJob.value.segments[0].translation, 'Bản dịch đầy đủ.')
  app.speechDrafts.value.cue = 'Bản sửa thủ công.'
  await app.runSpeechAction('apply_spoken_text', app.currentJob.value.segments[0])
  assert.equal(calls[1].text, 'Bản sửa thủ công.')
  assert.equal('proposal_key' in calls[1], false)
  assert.equal(app.speechDrafts.value.cue, 'Bản sửa thủ công.')
  assert.match(app.timingError.value, /Cannot save speech/)
})

test('unchanged current proposal approval sends its identity and stale proposal cannot be applied', async () => {
  const { app, calls, first } = appState(undefined, () => first)
  const cue = { id: 'cue', text: 'Source', translation: 'Bản dịch đầy đủ.', start: 0, end: 1, speech_proposal: { text: 'Lời ngắn.', base_key: 'base', status: 'proposed' } }
  first.segments = [cue]
  app.showJob(first)
  await app.runSpeechAction('apply_spoken_text', cue)
  assert.equal(calls[0].proposal_key, 'base')
  assert.equal(calls[0].text, 'Lời ngắn.')
  const stale = { ...cue, speech_proposal: { ...cue.speech_proposal, status: 'stale' } }
  app.storeJob({ ...first, segments: [stale] })
  await app.runSpeechAction('apply_spoken_text', stale)
  assert.equal(calls.length, 1)
  app.speechDrafts.value.cue = 'Lời sửa mới.'
  await app.runSpeechAction('apply_spoken_text', stale)
  assert.equal(calls.length, 2)
  assert.equal('proposal_key' in calls[1], false)
})

test('group playback resolves the full selected group and rejects invalidated metadata', async () => {
  const paths = []
  const { app, first } = appState(undefined, {}, { mediaUrl: async (path) => { paths.push(path); return `media:${path}` } })
  const group = { key: 'group', segment_ids: ['one', 'two'], text: 'Lời nhóm.', voice: 'preset', speed: 1, start: 0, end: 3, audio_path: 'full-group.wav', selected: true }
  first.speech_groups = [group]
  app.showJob(first)
  app.segmentAudio.value = { id: 'one', url: 'media:individual.wav' }
  await app.previewSpeechGroup(group)
  assert.deepEqual(paths, ['full-group.wav'])
  assert.deepEqual(app.groupAudio.value, { key: 'group', url: 'media:full-group.wav' })
  assert.equal(app.segmentAudio.value, null, 'Starting group playback stops the individual cue player')
  first.speech_groups = [{ ...group, selected: false }]
  app.storeJob(first)
  await app.previewSpeechGroup(group)
  assert.equal(paths.length, 1)
})

test('deleting a list row targets the confirmed project and preserves the other open editor', async () => {
  const { app, calls, first, second } = appState()
  app.manageProject('delete_project', false, second)
  assert.equal(app.deleteConfirm.value.id, second.id)
  assert.deepEqual(calls, [])
  app.manageProject('delete_project', true)
  await settled()
  assert.deepEqual(calls, [{ action: 'delete_project', job_id: second.id }])
  assert.deepEqual(app.jobs.value.map(job => job.id), [first.id])
  assert.equal(app.currentJob.value.id, first.id)
  assert.equal(app.source.value, first.source)
  assert.equal(app.processingSource.value, first.source)
  assert.equal(app.sourceUrl.value, 'blob:first-preview')
  assert.equal(app.drafts.value.cue, 'An unsaved translation')
  assert.equal(app.sourceDrafts.value.cue.text, 'Unsaved source')
  assert.equal(app.segmentAudio.value.url, 'blob:first-audio')
  assert.equal(app.pendingByJob.has(second.id), false)
})

test('cancelled confirmation cannot fall back to deleting the currently selected project', async () => {
  const { app, calls, second } = appState()
  app.manageProject('delete_project', false, second)
  app.deleteConfirm.value = null
  app.manageProject('delete_project', true)
  await settled()
  assert.deepEqual(calls, [])
  assert.equal(app.jobs.value.length, 2)
})

test('deleting the selected project clears its previews and drafts only after success', async () => {
  const { app, calls, first, second } = appState()
  app.pendingByJob.set(first.id, { cue: 'Old draft' })
  app.manageProject('delete_project')
  app.manageProject('delete_project', true)
  await settled()
  assert.deepEqual(calls, [{ action: 'delete_project', job_id: first.id }])
  assert.deepEqual(app.jobs.value.map(job => job.id), [second.id])
  assert.equal(app.currentJob.value, null)
  assert.equal(app.source.value, '')
  assert.equal(app.processingSource.value, '')
  assert.equal(app.sourceUrl.value, '')
  assert.equal(app.segmentAudio.value, null)
  assert.deepEqual(app.drafts.value, {})
  assert.equal(app.pendingByJob.has(first.id), false)
  assert.equal(app.pendingByJob.has(second.id), true)
})

test('backend deletion failure retains the project, open editor and unsaved changes', async () => {
  const { app, calls, first, second } = appState('Recycle Bin unavailable')
  app.manageProject('delete_project', false, second)
  app.manageProject('delete_project', true)
  await settled()
  assert.deepEqual(calls, [{ action: 'delete_project', job_id: second.id }])
  assert.deepEqual(app.jobs.value.map(job => job.id), [first.id, second.id])
  assert.equal(app.currentJob.value.id, first.id)
  assert.equal(app.drafts.value.cue, 'An unsaved translation')
  assert.equal(app.pendingByJob.has(second.id), true)
  assert.equal(app.error.value, 'Recycle Bin unavailable')
})

test('project deletion cannot be requested while a pipeline is running', async () => {
  const { app, calls, second } = appState()
  app.activity.value = 'run'
  app.manageProject('delete_project', false, second)
  assert.equal(app.deleteConfirm.value, null)
  assert.deepEqual(calls, [])
})

test('explicit reapproval sends unchanged stale approved words as a fresh manual approval', async () => {
  const { app, calls, first } = appState()
  const cue = { id: 'cue', start: 0, end: 1, text: 'Source', translation: 'Bản dịch.',
    speech_proposal: { text: 'Lời đã duyệt.', status: 'applied', base_key: 'old-proposal' },
    speech_override: { text: 'Lời đã duyệt.', status: 'stale' } }
  app.currentJob.value = { ...first, segments: [cue] }
  await app.runSpeechAction('apply_spoken_text', cue, true)
  assert.deepEqual(calls.map(({ action, ...args }) => ({ action, ...args })), [
    { action: 'apply_spoken_text', job_id: first.id, segment_id: 'cue', text: 'Lời đã duyệt.' },
  ])
})
