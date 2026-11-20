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
const { descriptor } = parse(readFileSync(new URL('../src/components/TranscriptEditor.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'translation-editor-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../workflow' ? workflow : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports,
)
const component = module.exports.default

function makeJob(count = 3, errorIndexes = [1], id = 'project') {
  return {
    id, status: 'ready', warnings: [], options: { voice_mode: 'single' },
    segments: Array.from({ length: count }, (_, index) => ({
      id: `cue-${index}`, start: index, end: index + 1,
      text: `Nguồn đoạn ${index + 1}`, translation: `Bản dịch ${index + 1}`,
      ...(errorIndexes.includes(index) ? { translation_error: `Lỗi dịch đoạn ${index + 1}`, translation_needs_review: true } : {}),
    })),
  }
}

function editorProps(job, overrides = {}) {
  return {
    job, busy: false, ready: true, dirty: false, audio: null, pausing: false,
    drafts: Object.fromEntries(job.segments.map((segment) => [segment.id, segment.translation])),
    sourceDrafts: {}, ...overrides,
  }
}

const render = (props) => renderToString(vue.createSSRApp(component, props))

// Run the real component setup, watchers and template handlers without a WebView.
// Its render function is inspected as VNodes, so no DOM or form directives are mocked.
function editorState(job, overrides = {}) {
  const props = vue.reactive(editorProps(job, overrides))
  let tree
  const captured = { ...component, setup(componentProps, context) {
    const renderEditor = component.setup(componentProps, context)
    return (...args) => { tree = renderEditor(...args); return null }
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
  return {
    props, nodes, text, unmount: () => app.unmount(),
    rows: () => nodes().filter((node) => node.type === 'li'),
    button: (label) => {
      const button = nodes().find((node) => node.type === 'button' && text(node).trim() === label)
      assert.ok(button, `Missing button: ${label}`)
      return button
    },
    pagination: () => nodes().find((node) => node.type === 'nav' && node.props?.['aria-label'] === 'Phân trang lời thoại'),
  }
}

test('translation errors show a review count and their reason beside the affected translation', async () => {
  const job = makeJob()
  job.segments[2].translation_needs_review = true
  const html = await render(editorProps(job))
  assert.match(html, /<button[^>]*aria-pressed="false"[^>]*>[^]*?Cần kiểm tra \(1\)/)
  const rows = [...html.matchAll(/<li\b[^>]*>[^]*?<\/li>/g)].map((match) => match[0])
  assert.match(rows[1], /Lỗi dịch đoạn 2/)
  assert.match(rows[1], /Bản dịch 2/)
  assert.doesNotMatch(rows[0], /Lỗi dịch đoạn 2/)
  assert.match(html, /Lời gốc hoặc ngữ cảnh đã thay đổi/)
})

test('language review warnings retain editable output and allow voice generation and export', async (t) => {
  const job = makeJob(1, [0])
  job.segments[0].translation = 'This output can be reviewed manually.'
  job.segments[0].translation_error = 'Bản dịch có thể chưa phải tiếng Việt.'
  const html = await render(editorProps(job, { exportReady: true }))
  assert.match(html, /Cảnh báo không chặn xử lý/)
  assert.match(html, /Bạn có thể sửa bản dịch tại đây/)
  assert.match(html, /This output can be reviewed manually\./)

  const actions = []
  const editor = editorState(job, {
    exportReady: true,
    onRegenerate: (segment) => actions.push(['regenerate', segment.id]),
    onExport: () => actions.push(['export']),
    onSave: (segment) => actions.push(['save', segment.id]),
  })
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (1)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.button('Tạo lại giọng').props.disabled, false)
  assert.equal(editor.button('Xuất video').props.disabled, false)
  editor.button('Tạo lại giọng').props.onClick()
  editor.button('Xuất video').props.onClick()
  const translation = editor.nodes().find((node) => node.type === 'textarea' && node.props?.maxlength === '2000')
  assert.equal(translation.props.disabled, false)
  translation.props['onUpdate:modelValue']('Tôi đã sửa bản dịch.')
  await vue.nextTick()
  assert.equal(editor.props.drafts['cue-0'], 'Tôi đã sửa bản dịch.')
  assert.equal(editor.button('Lưu đoạn').props.disabled, false)
  editor.button('Lưu đoạn').props.onClick()
  assert.deepEqual(actions, [['regenerate', 'cue-0'], ['export'], ['save', 'cue-0']])
})

test('review filter resets pagination and shows only error segments across the project', async (t) => {
  const editor = editorState(makeJob(65, [1, 33, 64]))
  t.after(editor.unmount)
  editor.button('Sau').props.onClick()
  await vue.nextTick()
  assert.match(editor.text(editor.pagination()), /31–60 \/ 65/)
  editor.button('Cần kiểm tra (3)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.button('Cần kiểm tra (3)').props['aria-pressed'], true)
  assert.equal(editor.rows().length, 3)
  assert.deepEqual(editor.rows().map((row) => editor.text(row).match(/Lỗi dịch đoạn \d+/)?.[0]), [
    'Lỗi dịch đoạn 2', 'Lỗi dịch đoạn 34', 'Lỗi dịch đoạn 65',
  ])
  assert.deepEqual(editor.nodes().filter((node) => node.type === 'span' && node.props?.class === 'cue').map(editor.text), ['02', '34', '65'])
  assert.match(editor.text(editor.pagination()), /1–3 \/ 3/)
  editor.button('Cần kiểm tra (3)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 30)
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
})

test('resolved errors clamp filtered pages and leave a visible way back to every segment', async (t) => {
  const editor = editorState(makeJob(65, Array.from({ length: 65 }, (_, index) => index)))
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (65)').props.onClick()
  await vue.nextTick()
  editor.button('Sau').props.onClick()
  editor.button('Sau').props.onClick()
  await vue.nextTick()
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  editor.props.job.segments = editor.props.job.segments.map((segment, index) => ({ ...segment, translation_error: index ? null : segment.translation_error }))
  await vue.nextTick()
  assert.equal(editor.rows().length, 1)
  assert.match(editor.text(editor.pagination()), /1–1 \/ 1/)
  editor.props.job.segments[0].translation_error = null
  await vue.nextTick()
  assert.equal(editor.rows().length, 0)
  assert.match(editor.nodes().map(editor.text).join(''), /Không có đoạn dịch cần kiểm tra/)
  assert.match(editor.text(editor.pagination()), /0–0 \/ 0/)
  assert.equal(editor.button('Cần kiểm tra (0)').props['aria-pressed'], true)
  editor.button('Xem tất cả').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 30)
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
})

test('opening another project resets the page and review filter', async (t) => {
  const editor = editorState(makeJob(65, Array.from({ length: 65 }, (_, index) => index)))
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (65)').props.onClick()
  await vue.nextTick()
  editor.button('Sau').props.onClick()
  await vue.nextTick()
  editor.props.job = makeJob(65, [64], 'other-project')
  await vue.nextTick()
  assert.equal(editor.button('Cần kiểm tra (1)').props['aria-pressed'], false)
  assert.equal(editor.rows().length, 30)
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
})

test('filtered rows retain manual save and retry actions while processing keeps edits disabled', async (t) => {
  const saves = []
  const retries = []
  const job = makeJob()
  job.segments[1].audio_path = 'segment-2.wav'
  const editor = editorState(job, { audio: { id: 'cue-1', url: 'media:segment-2.wav' }, onSave: (segment) => saves.push(segment.id), onTranslate: (segment) => retries.push(segment.id) })
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (1)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.nodes().find((node) => node.type === 'audio').props['aria-label'], 'Âm thanh đoạn 2')
  editor.button('Dịch lại').props.onClick()
  assert.deepEqual(retries, ['cue-1'])
  const translation = editor.nodes().find((node) => node.type === 'textarea' && node.props?.maxlength === '2000')
  translation.props['onUpdate:modelValue']('Bản dịch đã sửa')
  await vue.nextTick()
  assert.equal(editor.props.drafts['cue-1'], 'Bản dịch đã sửa')
  assert.equal(editor.button('Lưu đoạn').props.disabled, false)
  editor.button('Lưu đoạn').props.onClick()
  assert.deepEqual(saves, ['cue-1'])
  editor.props.busy = true
  await vue.nextTick()
  assert.equal(editor.button('Lưu đoạn').props.disabled, true)
  assert.equal(editor.button('Dịch lại').props.disabled, true)
  assert.equal(editor.nodes().find((node) => node.type === 'textarea').props.disabled, true)
  assert.equal(editor.button('Cần kiểm tra (1)').props.disabled, undefined)
})
