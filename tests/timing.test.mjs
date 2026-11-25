import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, createSSRApp, nextTick } from 'vue'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as timing from '../src/timing.ts'

const snapshot = { started_at: 100, finished_at: null, elapsed_ms: 10000, active_since: 110,
  run_started_at: 100, run_elapsed_ms: 3000, run_count: 2, status: 'running', interrupted: false }

test('processing timer advances from the persisted anchor only during an active processing command', () => {
  const value = timing.processingTime(snapshot, true, 115000)
  assert.equal(value.totalMs, 15000)
  assert.equal(value.runMs, 8000)
  assert.equal(value.running, true)
})

test('paused and completed timers exclude idle time and stale running snapshots freeze', () => {
  for (const status of ['paused', 'completed', 'failed', 'cancelled']) {
    assert.equal(timing.processingTime({ ...snapshot, status }, true, 500000).totalMs, 10000)
  }
  const stale = timing.processingTime(snapshot, false, 500000)
  assert.equal(stale.totalMs, 10000)
  assert.equal(stale.running, false)
  assert.equal(stale.interrupted, true)
})

test('timer handles old projects, invalid snapshots and backwards wall clocks without NaN', () => {
  assert.equal(timing.processingTime(undefined, false, 1).totalMs, 0)
  assert.equal(timing.processingTime(snapshot, true, 105000).totalMs, 10000)
  const invalid = timing.processingTime({ ...snapshot, elapsed_ms: NaN, run_elapsed_ms: -1, active_since: null }, true, 500000)
  assert.equal(invalid.totalMs, 0)
  assert.equal(invalid.runMs, 0)
})

test('duration formatting includes hours beyond one day without timezone wrapping', () => {
  assert.equal(timing.formatProcessingDuration(90061000), '25:01:01')
  assert.equal(timing.formatProcessingDuration(-1), '00:00:00')
  assert.equal(timing.formatProcessingDuration(NaN), '00:00:00')
})

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/components/ProcessingTime.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'processing-time-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../timing' ? timing : require(name), module, module.exports,
)

test('saved completion timing renders total, last run and start/end fields after reopening', async () => {
  const html = await renderToString(createSSRApp(module.exports.default, {
    timing: { ...snapshot, elapsed_ms: 90000, run_elapsed_ms: 30000, finished_at: 130, active_since: null, status: 'completed' }, active: false,
  }))
  for (const text of ['00:01:30', '00:00:30', 'Bắt đầu xử lý', 'Kết thúc lượt', 'Không tính thời gian tạm dừng']) assert.ok(html.includes(text), text)
})

test('old projects render a truthful empty state rather than invented elapsed time', async () => {
  const html = await renderToString(createSSRApp(module.exports.default, { active: false }))
  assert.ok(html.includes('Chưa có dữ liệu thời gian'))
  assert.ok(!html.includes('00:00:00'))
})

test('compact timing shows total and latest run without the full timing grid', async () => {
  const html = await renderToString(createSSRApp(module.exports.default, {
    timing: { ...snapshot, elapsed_ms: 90000, run_elapsed_ms: 30000, finished_at: 130, active_since: null, status: 'completed' }, active: false, compact: true,
  }))
  assert.match(html, /00:01:30/)
  assert.match(html, /00:00:30/)
  assert.match(html, /Tổng/)
  assert.match(html, /Lượt gần nhất/)
  assert.doesNotMatch(html, /class="timing-grid"/)
})

test('compact interrupted and old project timers remain truthful', async () => {
  const interrupted = await renderToString(createSSRApp(module.exports.default, { timing: snapshot, active: false, compact: true }))
  assert.match(interrupted, /00:00:10/)
  assert.match(interrupted, /gián đoạn/)
  const empty = await renderToString(createSSRApp(module.exports.default, { active: false, compact: true }))
  assert.match(empty, /Chưa có dữ liệu thời gian/)
  assert.doesNotMatch(empty, /00:00:00/)
})

test('mounted timer ticks while running and releases its interval when leaving the screen', async () => {
  let now = 115000, tick, cleared = false
  const oldNow = Date.now, oldWindow = globalThis.window
  Date.now = () => now
  globalThis.window = {
    setInterval(callback) { tick = callback; return 7 },
    clearInterval(id) { cleared = id === 7 },
  }
  const node = (text = '') => ({ text, children: [], parent: null })
  const remove = (child) => {
    if (child.parent) child.parent.children.splice(child.parent.children.indexOf(child), 1)
    child.parent = null
  }
  const renderer = createRenderer({
    createElement: () => node(), createText: node, createComment: () => node(),
    setText: (target, text) => { target.text = text },
    setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp() {}, remove,
    insert(child, parent, anchor) { remove(child); parent.children.splice(anchor ? parent.children.indexOf(anchor) : parent.children.length, 0, child); child.parent = parent },
    parentNode: (target) => target.parent,
    nextSibling: (target) => target.parent?.children[target.parent.children.indexOf(target) + 1] ?? null,
  })
  const text = (target) => target.text + target.children.map(text).join('')
  const root = node()
  const app = renderer.createApp(module.exports.default, { timing: snapshot, active: true })
  try {
    app.mount(root)
    assert.ok(text(root).includes('00:00:15'))
    assert.equal(typeof tick, 'function')
    now += 1000
    tick()
    await nextTick()
    assert.ok(text(root).includes('00:00:16'))
    app.unmount()
    assert.equal(cleared, true)
  } finally {
    Date.now = oldNow
    if (oldWindow === undefined) delete globalThis.window
    else globalThis.window = oldWindow
  }
})
