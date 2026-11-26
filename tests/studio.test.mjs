import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as vue from 'vue'
import * as workflow from '../src/workflow.ts'
import { columnForStage, columnStatus, stageActionBlock, studioColumns } from '../src/studio.ts'

function project(stages = {}, overrides = {}) {
  return {
    id: 'studio-test', source: 'video.mp4', status: 'ready', stage: '', warnings: [],
    options: { source_language: 'auto', target_language: 'vi', voice: 'preset', speed: 1, style: '', glossary: '' },
    segments: [{ id: 'cue', start: 0, end: 1, text: 'Hello', translation: 'Xin chào' }],
    stages, ...overrides,
  }
}

test('each engine stage resolves to its horizontal work column', () => {
  assert.deepEqual(studioColumns.map(({ id, stages }) => ({ id, stages })), [
    { id: 'video', stages: ['probe', 'extract'] },
    { id: 'source', stages: ['transcribe'] },
    { id: 'translation', stages: ['translate'] },
    { id: 'voice', stages: ['synthesize', 'align'] },
    { id: 'result', stages: ['mux'] },
  ])
  for (const [stage, expected] of [
    ['probe', 'video'], ['extract', 'video'], ['transcribe', 'source'], ['translate', 'translation'],
    ['synthesize', 'voice'], ['align', 'voice'], ['mux', 'result'], ['', 'video'], ['unknown', 'video'],
  ]) assert.equal(columnForStage(stage), expected)
})

test('empty and partially completed columns remain pending', () => {
  assert.equal(columnStatus(null, 'video'), 'pending')
  assert.equal(columnStatus(project(), 'source'), 'pending')
  assert.equal(columnStatus(project({ probe: { status: 'ready' } }), 'video'), 'pending')
  assert.equal(columnStatus(project({ probe: { status: 'ready' }, extract: { status: 'ready' } }), 'video'), 'ready')
})

test('only the current live stage marks its column as running', () => {
  const job = project({
    synthesize: { status: 'ready' }, align: { status: 'pending' },
    translate: { status: 'running' },
  })
  assert.equal(columnStatus(job, 'voice', 'align', true), 'running')
  assert.equal(columnStatus(job, 'translation', 'align', true), 'paused')
  assert.equal(columnStatus(job, 'voice', 'align', false), 'pending')
  assert.equal(columnStatus(job, 'voice', 'unrecognized', true), 'pending')
})

test('interrupted persisted runs never appear live after reopening', () => {
  const saved = project({ translate: { status: 'running', completed: 2, total: 10 } }, { status: 'running', stage: 'translate' })
  assert.equal(columnStatus(saved, 'translation'), 'paused')
  assert.equal(columnStatus(saved, 'translation', 'translate', false), 'paused')
  assert.equal(columnStatus(project({}, { status: 'running', stage: 'align' }), 'voice'), 'paused')
})

test('failed and stale partial results take precedence over completed sibling stages', () => {
  assert.equal(columnStatus(project({ synthesize: { status: 'ready' }, align: { status: 'failed', completed: 2, total: 9 } }), 'voice'), 'failed')
  assert.equal(columnStatus(project({ probe: { status: 'stale' }, extract: { status: 'ready' } }), 'video'), 'stale')
  assert.equal(columnStatus(project({ synthesize: { status: 'paused' }, align: { status: 'stale' } }), 'voice'), 'stale')
  assert.equal(columnStatus(project({ synthesize: { status: 'stale' }, align: { status: 'failed' } }), 'voice'), 'failed')
  assert.equal(columnStatus(project({}, { status: 'failed', stage: 'transcribe' }), 'source'), 'failed')
  assert.equal(columnStatus(project({ synthesize: { status: 'ready' }, align: { status: 'paused' } }), 'voice'), 'paused')
})

test('action guards explain missing projects, busy operations, unsaved changes and legacy projects', () => {
  const job = project({ probe: { status: 'ready' } })
  assert.match(stageActionBlock(null, 'probe', true, true, false, false), /video|dự án/i)
  assert.match(stageActionBlock(job, 'probe', true, true, true, false), /chờ|hoàn tất|tạm dừng/i)
  assert.match(stageActionBlock(job, 'probe', true, true, false, true), /lưu/i)
  assert.match(stageActionBlock({ ...job, legacy: true }, 'probe', true, true, false, false), /chuyển|dữ liệu cũ/i)
  assert.equal(stageActionBlock(job, 'extract', true, true, false, false), '')
})

test('processing readiness cannot be bypassed by existing results or export readiness', () => {
  const job = project({ translate: { status: 'ready' }, synthesize: { status: 'ready' } })
  assert.match(stageActionBlock(job, 'synthesize', false, true, false, false), /thiết lập|hệ thống/i)
  assert.match(stageActionBlock(job, 'mux', false, false, false, false), /thiết lập|hệ thống/i)
})

test('cached aligned audio allows repeated export while optional AI setup is unavailable', () => {
  const job = project({ probe: { status: 'ready' }, align: { status: 'ready' }, mux: { status: 'ready' } }, { artifacts: { dubbed: 'aligned.wav' } })
  assert.equal(stageActionBlock(job, 'mux', false, true, false, false), '')
  assert.equal(stageActionBlock(job, 'mux', false, true, false, false, true), '')
  assert.ok(stageActionBlock(job, 'mux', false, true, true, false))
  assert.ok(stageActionBlock(job, 'mux', false, true, false, true))
})

test('stage actions preserve direct prerequisite checks and forced rerun validation', () => {
  const imported = project({ transcribe: { status: 'ready', manual: true }, translate: { status: 'ready' } })
  assert.equal(stageActionBlock(imported, 'translate', true, true, false, false), '')
  assert.equal(stageActionBlock(imported, 'transcribe', true, true, false, false), '')
  assert.match(stageActionBlock(imported, 'transcribe', true, true, false, false, true), /Tách âm thanh/)
  assert.match(stageActionBlock(project(), 'synthesize', true, true, false, false), /Dịch thoại/)
  assert.match(stageActionBlock(project({ probe: { status: 'ready' }, align: { status: 'stale' } }), 'mux', true, true, false, false), /Đồng bộ/)
})

test('advisory language review flags do not block speech or export or change a ready column', () => {
  const job = project({ translate: { status: 'ready' }, probe: { status: 'ready' }, align: { status: 'ready' } }, {
    segments: [{ id: 'review', start: 0, end: 1, text: 'Hello', translation: 'Hello', translation_needs_review: true, warning: 'Review language' }],
    warnings: ['Translation may contain source-language words'],
  })
  assert.equal(stageActionBlock(job, 'synthesize', true, true, false, false), '')
  assert.equal(stageActionBlock(job, 'mux', false, true, false, false), '')
  assert.equal(columnStatus(job, 'translation'), 'ready')
})

test('the column shell exposes an accessible heading, status and independent content and action slots', async () => {
  const require = createRequire(import.meta.url)
  const { descriptor } = parse(readFileSync(new URL('../src/components/WorkflowColumn.vue', import.meta.url), 'utf8'))
  const compiled = ts.transpileModule(compileScript(descriptor, { id: 'workflow-column-test', inlineTemplate: true }).content, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  const spinnerDescriptor = parse(readFileSync(new URL('../src/components/LoadingSpinner.vue', import.meta.url), 'utf8')).descriptor
  const spinnerCode = ts.transpileModule(compileScript(spinnerDescriptor, { id: 'column-spinner', inlineTemplate: true }).content, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const spinner = { exports: {} }
  new Function('require', 'module', 'exports', spinnerCode)(require, spinner, spinner.exports)
  new Function('require', 'module', 'exports', compiled)(
    (name) => name === '../workflow' ? workflow : name === './LoadingSpinner.vue' ? spinner.exports : require(name), module, module.exports,
  )
  const html = await renderToString(vue.createSSRApp({ render: () => vue.h(module.exports.default, {
    id: 'source', title: 'Lời gốc', description: 'Rà soát lời thoại', index: 1, status: 'paused',
  }, { default: () => vue.h('p', 'Selected cue content'), actions: () => vue.h('button', 'Run recognition') }) }))
  assert.match(html, /<article[^>]*id="column-source"[^>]*data-column="source"/)
  assert.match(html, /aria-labelledby="column-source-heading"/)
  assert.match(html, /<h2 id="column-source-heading">Lời gốc<\/h2>/)
  assert.match(html, /Tạm dừng/)
  assert.match(html, /class="column-body"[^>]*>(?:<!--.*?-->)*<p>Selected cue content<\/p>/)
  assert.match(html, /<footer[^>]*>.*<button>Run recognition<\/button>/)
})
