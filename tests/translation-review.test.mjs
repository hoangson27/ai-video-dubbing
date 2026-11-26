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

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/components/TranslationReview.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'translation-review-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../workflow' ? workflow : name === '../review' ? review : name.endsWith('.vue') ? { render: () => null } : require(name),
  module, module.exports,
)
const component = module.exports.default

function makeJob() {
  return {
    id: 'review-project', title: 'Video kiểm thử', source: 'fixture://video.mp4', warnings: [], status: 'ready',
    options: { source_language: 'en', target_language: 'vi', voice: 'preset', speed: 1, style: '', glossary: '' },
    segments: [
      { id: 'cue-1', start: 0, end: 1, text: 'Source one', translation: '', translation_error: 'Bản dịch trống.' },
      { id: 'cue-2', start: 1, end: 2, text: 'Source two', translation: 'Hello there.', translation_error: 'Có thể chưa phải tiếng Việt.' },
      { id: 'cue-3', start: 2, end: 3, text: 'Source three', translation: 'Xin chào bạn.', asr_warning: 'Nghe lại lời gốc.' },
      { id: 'cue-4', start: 3, end: 4, text: 'Source four', translation: 'Hẹn gặp lại.', duration_warning: 'Kiểm tra nhịp đọc.' },
      { id: 'cue-5', start: 4, end: 5, text: 'Source five', translation: 'Tôi đã sẵn sàng.' },
      { id: 'cue-6', start: 5, end: 6, text: 'Pending source', translation: undefined, translation_stale: true },
    ],
  }
}

function propsFor(job, overrides = {}) {
  return { job, busy: false, drafts: Object.fromEntries(job.segments.map((row) => [row.id, row.translation ?? ''])), ...overrides }
}

function reviewState(job = makeJob(), overrides = {}) {
  const props = vue.reactive(propsFor(job, overrides))
  let tree
  const captured = { ...component, setup(componentProps, context) {
    const render = component.setup(componentProps, context)
    return (...args) => { tree = render(...args); return null }
  } }
  const renderer = vue.createRenderer({
    createComment: () => ({}), createElement: () => ({}), createText: () => ({}),
    insert() {}, remove() {}, patchProp() {}, setText() {}, setElementText() {},
    parentNode: () => null, nextSibling: () => null,
  })
  const app = renderer.createApp({ setup: () => () => vue.h(captured, props) })
  app.mount({})
  const nodes = () => {
    const all = []
    function visit(node) {
      if (Array.isArray(node)) return node.forEach(visit)
      if (!node || typeof node !== 'object') return
      all.push(node)
      if (Array.isArray(node.children)) node.children.forEach(visit)
    }
    visit(tree)
    return all
  }
  const text = (node) => typeof node?.children === 'string' ? node.children : Array.isArray(node?.children) ? node.children.map(text).join('') : ''
  const button = (label) => {
    const value = nodes().find((node) => node.type === 'button' && (text(node).trim() === label || node.props?.['aria-label'] === label))
    assert.ok(value, `Missing button: ${label}`)
    return value
  }
  return {
    props, nodes, text, button, unmount: () => app.unmount(),
    rows: () => nodes().filter((node) => node.type === 'button' && node.props?.['data-review-id']),
    editor: () => nodes().find((node) => node.type === 'textarea'),
    filter: (value) => {
      const node = nodes().find((node) => node.props?.['data-review-filter'] === value)
      assert.ok(node, `Missing filter: ${value}`)
      node.props.onClick()
    },
    select: (id) => {
      const node = nodes().find((node) => node.props?.['data-review-id'] === id)
      assert.ok(node, `Missing row: ${id}`)
      node.props.onClick()
    },
    edit: (value) => {
      const node = nodes().find((node) => node.type === 'textarea')
      assert.ok(node, 'Missing translation editor')
      node.props['onUpdate:modelValue'](value)
    },
    search: (value) => {
      const node = nodes().find((node) => node.type === 'input' && node.props?.type === 'search')
      assert.ok(node, 'Missing review search')
      node.props['onUpdate:modelValue'](value)
    },
  }
}
const flush = async () => { await vue.nextTick(); await vue.nextTick() }

test('review dialog explains speech impact and excludes healthy or unprocessed cues', async () => {
  const html = await renderToString(vue.createSSRApp(component, propsFor(makeJob())))
  assert.match(html, /role="dialog"/)
  assert.match(html, /Rà soát bản dịch/)
  assert.match(html, /Cần sửa để tạo giọng/)
  assert.match(html, /Source one/)
  assert.match(html, /Ảnh hưởng đến tạo giọng/)
  assert.doesNotMatch(html, /data-review-id="cue-5"/)
  assert.doesNotMatch(html, /data-review-id="cue-6"/)
})

test('filters distinguish required corrections from content, source and timing advisories', async (t) => {
  const state = reviewState()
  t.after(state.unmount)
  assert.equal(state.rows().length, 4)
  state.filter('required'); await flush()
  assert.deepEqual(state.rows().map((row) => row.props['data-review-id']), ['cue-1'])
  state.filter('source'); await flush()
  assert.deepEqual(state.rows().map((row) => row.props['data-review-id']), ['cue-3'])
  state.filter('timing'); await flush()
  assert.deepEqual(state.rows().map((row) => row.props['data-review-id']), ['cue-4'])
  state.filter('translation'); await flush()
  state.select('cue-2'); await flush()
  assert.match(state.nodes().map(state.text).join(''), /Có thể chưa phải tiếng Việt/)
  assert.equal(state.editor().props.disabled, false)
})

test('editing shares drafts, previews unsaved speech impact and emits save without performing inference', async (t) => {
  const saved = []
  const job = makeJob()
  job.segments[0].translation_generation_issue = 'Model trả về bản dịch trống.'
  const state = reviewState(job, { onSave: (row) => saved.push(row.id) })
  t.after(state.unmount)
  assert.equal(state.button('Lưu đoạn').props.disabled, true)
  state.edit('Xin chào bạn.'); await flush()
  assert.equal(state.props.drafts['cue-1'], 'Xin chào bạn.')
  assert.match(state.nodes().map(state.text).join(''), /Sau khi lưu bản sửa/)
  assert.equal(state.button('Lưu đoạn').props.disabled, false)
  state.button('Lưu đoạn').props.onClick()
  assert.deepEqual(saved, ['cue-1'])
  state.filter('timing'); await flush()
  assert.equal(state.props.drafts['cue-1'], 'Xin chào bạn.')
})

test('save all includes shared dirty translations and protects invalid edits', async (t) => {
  const saved = []
  const state = reviewState(makeJob(), { onSaveAll: (rows) => saved.push(rows.map((row) => row.id)) })
  t.after(state.unmount)
  state.edit('Xin chào bạn.')
  state.props.drafts['cue-5'] = 'Bản sửa từ bàn làm việc.'
  await flush()
  state.filter('changed'); await flush()
  assert.deepEqual(state.rows().map((row) => row.props['data-review-id']), ['cue-1', 'cue-5'])
  const all = state.button('Lưu tất cả bản sửa (2)')
  assert.equal(all.props.disabled, false)
  all.props.onClick()
  assert.deepEqual(saved, [['cue-1', 'cue-5']])
  state.select('cue-5'); state.edit('  '); await flush()
  assert.equal(state.button('Lưu đoạn').props.disabled, true)
  assert.equal(state.button('Lưu tất cả bản sửa (2)').props.disabled, true)
  state.edit('x'.repeat(2001)); await flush()
  assert.equal(state.button('Lưu đoạn').props.disabled, true)
  assert.match(state.nodes().map(state.text).join(''), /2.000/)
})

test('saved corrections keep the selected detail visible and closing never deletes unsaved edits', async (t) => {
  const closed = []
  const state = reviewState(makeJob(), { onClose: () => closed.push(true) })
  t.after(state.unmount)
  state.edit('Đã sửa bản dịch.'); await flush()
  state.props.job.segments[0] = { ...state.props.job.segments[0], translation: 'Đã sửa bản dịch.', translation_error: null }
  state.props.notice = 'Đã lưu đoạn 1.'
  await flush()
  assert.equal(state.rows().some((row) => row.props['data-review-id'] === 'cue-1'), false)
  assert.equal(state.editor().props['data-review-editor-id'], 'cue-1')
  assert.match(state.nodes().map(state.text).join(''), /Không còn cảnh báo cho đoạn này/)
  state.select('cue-2'); state.edit('Bản sửa chưa lưu.'); await flush()
  state.props.error = 'Không lưu được đoạn 2.'; await flush()
  assert.match(state.nodes().map(state.text).join(''), /Không lưu được đoạn 2/)
  state.button('Đóng rà soát bản dịch').props.onClick()
  assert.equal(state.props.drafts['cue-2'], 'Bản sửa chưa lưu.')
  assert.deepEqual(closed, [true])
})

test('processing allows inspection and pause while edit/save controls remain disabled', async (t) => {
  const pauses = []
  const state = reviewState(makeJob(), { busy: true, processing: true, onPause: () => pauses.push(true) })
  t.after(state.unmount)
  assert.equal(state.editor().props.disabled, true)
  assert.equal(state.button('Lưu đoạn').props.disabled, true)
  state.button('Tạm dừng để chỉnh sửa').props.onClick()
  assert.deepEqual(pauses, [true])
  state.props.pausing = true; await flush()
  assert.equal(state.button('Đang chờ tạm dừng').props.disabled, true)
})

test('unchanged reviewed text can be explicitly confirmed and source correction returns its cue', async (t) => {
  const job = makeJob()
  job.segments[1].translation_stale = true
  const saved = [], source = []
  const state = reviewState(job, { selectedId: 'cue-2', onSave: (row) => saved.push(row.id), onSource: (row) => source.push(row.id) })
  t.after(state.unmount)
  assert.equal(state.button('Xác nhận bản dịch').props.disabled, false)
  state.button('Xác nhận bản dịch').props.onClick()
  assert.deepEqual(saved, ['cue-2'])
  assert.equal(state.props.drafts['cue-2'], 'Hello there.')
  state.filter('source'); await flush()
  state.button('Sửa lời gốc trên bàn làm việc').props.onClick()
  assert.deepEqual(source, ['cue-3'])
})

test('a content warning is not presented as dismissible just by confirming unchanged foreign text', async (t) => {
  const job = makeJob()
  job.segments[1].translation_needs_review = true
  const state = reviewState(job, { selectedId: 'cue-2' })
  t.after(state.unmount)
  assert.equal(state.button('Lưu đoạn').props.disabled, true)
  assert.equal(state.nodes().some((node) => node.type === 'button' && state.text(node).includes('Xác nhận bản dịch')), false)
  state.edit('Xin chào bạn.'); await flush()
  assert.equal(state.button('Lưu đoạn').props.disabled, false)
})

test('Escape closes the modal without clearing a draft', async (t) => {
  const closed = []
  const state = reviewState(makeJob(), { onClose: () => closed.push(true) })
  t.after(state.unmount)
  state.edit('Giữ bản nháp này.'); await flush()
  const dialog = state.nodes().find((node) => node.props?.role === 'dialog')
  let prevented = 0, stopped = 0
  dialog.props.onKeydown({ key: 'Escape', preventDefault: () => prevented++, stopPropagation: () => stopped++ })
  assert.equal(prevented, 1)
  assert.equal(stopped, 1)
  assert.equal(state.props.drafts['cue-1'], 'Giữ bản nháp này.')
  assert.deepEqual(closed, [true])
})

test('closing restores keyboard focus without scrolling the board back to its review button', async () => {
  const previousDocument = globalThis.document
  const focused = []
  globalThis.document = { activeElement: { isConnected: true, focus: (options) => focused.push(options) } }
  try {
    const state = reviewState()
    await flush()
    state.unmount()
    assert.deepEqual(focused, [{ preventScroll: true }])
  } finally {
    if (previousDocument === undefined) delete globalThis.document
    else globalThis.document = previousDocument
  }
})

test('review pagination bounds a long video and search keeps transcript ordinals', async (t) => {
  const job = makeJob()
  job.segments = Array.from({ length: 2696 }, (_, index) => ({ id: `cue-${index + 1}`, start: index * 2, end: index * 2 + 1,
    text: `Source ${index + 1}`, translation: `Bản dịch ${index + 1}`, translation_error: 'Cần kiểm tra.' }))
  const state = reviewState(job)
  t.after(state.unmount)
  assert.equal(state.rows().length, 50)
  state.button('Trang sau cảnh báo').props.onClick(); await flush()
  assert.equal(state.rows()[0].props['data-review-id'], 'cue-51')
  state.search('Source 2696'); await flush()
  assert.equal(state.rows().length, 1)
  assert.match(state.text(state.rows()[0]), /2696/)
  const nextJob = { ...makeJob(), id: 'another-project' }
  state.props.drafts = Object.fromEntries(nextJob.segments.map((row) => [row.id, row.translation ?? '']))
  state.props.job = nextJob; await flush()
  assert.equal(state.rows().length, 4)
})

test('opening and externally selecting a later warning reveals its page', async (t) => {
  const job = makeJob()
  job.segments = Array.from({ length: 130 }, (_, index) => ({ id: `cue-${index + 1}`, start: index, end: index + 1,
    text: 'Source', translation: 'Bản dịch', translation_needs_review: true }))
  const state = reviewState(job, { selectedId: 'cue-111' })
  t.after(state.unmount)
  assert.equal(state.editor().props['data-review-editor-id'], 'cue-111')
  assert.equal(state.rows()[0].props['data-review-id'], 'cue-101')
  state.props.selectedId = 'cue-72'; await flush()
  assert.equal(state.rows()[0].props['data-review-id'], 'cue-51')
  assert.equal(state.editor().props['data-review-editor-id'], 'cue-72')
})
