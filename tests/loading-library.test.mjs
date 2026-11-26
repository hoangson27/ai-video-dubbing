import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as vue from 'vue'
import * as workflow from '../src/workflow.ts'

const require = createRequire(import.meta.url)
const cache = new Map()
function load(name) {
  if (cache.has(name)) return cache.get(name)
  const { descriptor } = parse(readFileSync(new URL(`../src/components/${name}.vue`, import.meta.url), 'utf8'))
  const compiled = ts.transpileModule(compileScript(descriptor, { id: `loading-${name}`, inlineTemplate: true }).content, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', compiled)((dependency) => {
    if (dependency === '../workflow') return workflow
    if (dependency === './ProcessingTime.vue') return { render: () => null }
    if (dependency.endsWith('.vue')) return load(dependency.slice(2, -4))
    return require(dependency)
  }, module, module.exports)
  cache.set(name, module.exports.default)
  return module.exports.default
}
const html = (name, props) => renderToString(vue.createSSRApp(load(name), props))
const job = (id) => ({ id, source: `fixture://${id}.mp4`, title: `Video ${id}`, status: 'ready', segments: [], options: {},
  stages: Object.fromEntries(workflow.stages.map(({ id }) => [id, { status: 'pending' }])), artifacts: {}, warnings: [] })
const operation = (action, target) => ({ action, target, label: 'Đang xử lý yêu cầu…' })

test('library shows loading before an empty refresh resolves and restores the empty state afterward', async () => {
  const pending = await html('ProjectLibrary', { jobs: [], busy: true, operation: operation('refresh-projects') })
  assert.match(pending, /Đang tải danh sách dự án/)
  assert.doesNotMatch(pending, /Chưa có video nào/)
  assert.match(pending, /loading-spinner/)
  const idle = await html('ProjectLibrary', { jobs: [], busy: false })
  assert.match(idle, /Chưa có video nào/)
  assert.doesNotMatch(idle, /loading-spinner/)
})

test('opening one library project marks only that project action busy', async () => {
  const output = await html('ProjectLibrary', { jobs: [job('a'), job('b')], busy: true, operation: operation('open-project', 'b') })
  const openButtons = [...output.matchAll(/<button[^>]*aria-label="Mở dự án Video ([ab])"[^>]*>[\s\S]*?<\/button>/g)]
  assert.equal(openButtons.length, 2)
  assert.doesNotMatch(openButtons[0][0], /aria-busy="true"|loading-spinner/)
  assert.match(openButtons[1][0], /aria-busy="true"/)
  assert.match(openButtons[1][0], /loading-spinner/)
})

test('system checking has spinner and busy semantics without marking unrelated disabled check buttons busy', async () => {
  const base = { report: null, installation: { status: 'idle', logs: [], message: '', progress: 0 }, whisperModel: 'large-v3-turbo', ollamaModel: 'qwen2.5:3b' }
  const checking = await html('SystemCheck', { ...base, busy: true, checking: true })
  assert.match(checking, /aria-busy="true"/)
  assert.match(checking, /loading-spinner/)
  const unrelated = await html('SystemCheck', { ...base, busy: true, checking: false })
  assert.doesNotMatch(unrelated, /loading-spinner/)
})

function videoState(overrides = {}) {
  const props = vue.reactive({ filename: 'video.mp4', metadata: null, videoUrl: 'fixture://video.mp4', videoError: false, usingProxy: false, busy: false, probing: false, ...overrides })
  let tree
  const component = load('VideoSource')
  const captured = { ...component, setup(componentProps, context) { const render = component.setup(componentProps, context); return (...args) => { tree = render(...args); return null } } }
  const renderer = vue.createRenderer({ createComment: () => ({}), createElement: () => ({}), createText: () => ({}), insert() {}, remove() {}, patchProp() {}, setText() {}, setElementText() {}, parentNode: () => null, nextSibling: () => null })
  const app = renderer.createApp({ setup: () => () => vue.h(captured, props) }); app.mount({})
  const nodes = () => { const all = []; const visit = (node) => { if (Array.isArray(node)) return node.forEach(visit); if (!node || typeof node !== 'object') return; all.push(node); if (Array.isArray(node.children)) node.children.forEach(visit) }; visit(tree); return all }
  return { props, nodes, player: () => nodes().find((node) => node.type === 'video'), loading: () => nodes().find((node) => node.props?.class === 'source-loading'), unmount: () => app.unmount() }
}

test('source video loading clears on metadata preload, recovers on waiting and clears on error', async (t) => {
  let failures = 0
  const state = videoState({ onFailed: () => failures++ }); t.after(state.unmount)
  assert.ok(state.loading())
  state.player().props.onLoadedmetadata(); await vue.nextTick()
  assert.equal(state.loading(), undefined)
  state.player().props.onWaiting(); await vue.nextTick()
  assert.ok(state.loading())
  state.player().props.onCanplay(); await vue.nextTick()
  assert.equal(state.loading(), undefined)
  state.player().props.onWaiting(); await vue.nextTick()
  state.player().props.onError(); await vue.nextTick()
  assert.equal(state.loading(), undefined)
  assert.equal(failures, 1)
})

test('source URL preparation is visible even before a playable URL exists', async () => {
  const output = await html('VideoSource', { filename: 'video.mp4', metadata: null, videoUrl: '', videoError: false, usingProxy: false, busy: true, probing: false, mediaLoading: true })
  assert.match(output, /Đang tải video/)
  assert.match(output, /aria-busy="true"/)
})

test('processing details keep real progress and indicate only the selected rerun control', async () => {
  const output = await html('ProcessMonitor', { job: job('a'), jobs: [], filename: '', progress: 42, stage: 'translate', message: 'Dịch 8/20 đoạn', logs: [], active: true, busy: true, cancelling: false, canCancel: true, ready: true, pausing: false, selectedStage: 'translate', mode: 'manual', stopAfter: '', dirty: false, media: null, operation: operation('rerun-stage', 'translate') })
  assert.match(output, /42%/)
  assert.match(output, /Dịch 8\/20 đoạn/)
  assert.match(output, /aria-busy="true"/)
  assert.match(output, /Đang chạy lại bước/)
  assert.doesNotMatch(output, /Đang chạy bước này/)
})
