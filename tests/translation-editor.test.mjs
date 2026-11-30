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
    select: (id) => {
      const button = nodes().find((node) => node.type === 'button' && node.props?.['data-cue-id'] === id)
      assert.ok(button, `Missing cue: ${id}`)
      button.props.onClick()
    },
    search: (query) => {
      const input = nodes().find((node) => node.type === 'input' && node.props?.['aria-label'] === 'Tìm đoạn thoại')
      assert.ok(input, 'Missing cue search')
      input.props['onUpdate:modelValue'](query)
    },
    button: (label) => {
      const button = nodes().find((node) => node.type === 'button' && text(node).trim() === label)
      assert.ok(button, `Missing button: ${label}`)
      return button
    },
    pagination: () => nodes().find((node) => node.type === 'nav' && node.props?.['aria-label'] === 'Phân trang lời thoại'),
  }
}

const flushEditor = async () => { await vue.nextTick(); await vue.nextTick() }

function columnScroll(editor, { rowTop = 620, rowBottom = 680, scrollTop = 120, scrollHeight = 2000, controlsBottom } = {}) {
  const scrolls = []
  const selectionScrolls = []
  const outside = { scrollTop: 15, scrollLeft: 90 }
  let followedNumber
  const body = {
    scrollTop, scrollLeft: 77, scrollHeight, clientHeight: 400, clientTop: 0,
    getBoundingClientRect: () => ({ top: 100, bottom: 500 }),
    scrollTo(options) {
      scrolls.push({ cue: followedNumber, ...options })
      this.scrollTop = options.top
      if (options.left !== undefined) this.scrollLeft = options.left
    },
  }
  const list = editor.nodes().find((node) => node.type === 'ol')
  assert.ok(list.ref?.r, 'The list must expose its element for column-local scrolling')
  list.ref.r.value = {
    closest(selector) {
      assert.equal(selector, '.column-body')
      return body
    },
    querySelector(selector) {
      assert.ok(['[data-followed="true"]', '[data-selected="true"]'].includes(selector))
      const selected = selector === '[data-selected="true"]'
      const followed = editor.rows().find((row) => row.props?.[selected ? 'data-selected' : 'data-followed'] === true)
      if (!followed) return null
      followedNumber = followed.props.value
      return {
        getBoundingClientRect: () => ({ top: rowTop, bottom: rowBottom }),
        scrollIntoView(options) {
          if (selected) selectionScrolls.push(options)
          else assert.fail('Following must not move the viewport or neighboring columns')
        },
      }
    },
  }
  if (controlsBottom !== undefined) {
    const controls = editor.nodes().find((node) => node.props?.class === 'cue-actions cue-follow-controls')
    assert.ok(controls.ref?.r, 'Pinned controls must expose their bounds so followed cues remain visible')
    controls.ref.r.value = { getBoundingClientRect: () => ({ bottom: controlsBottom }) }
  }
  return { body, outside, scrolls, selectionScrolls }
}

test('synchronized editors follow the same cue during either processing stage including the source column', async (t) => {
  for (const view of ['source', 'translation', 'voice']) {
    for (const activeStage of ['translate', 'synthesize']) {
      const actions = []
      const editor = editorState(makeJob(65), { view, synchronizedFollow: true, processing: true, activeStage, selectedId: 'cue-0',
        onSelect: (cue) => actions.push(cue.id), onSeek: (cue) => actions.push(cue.id) })
      t.after(editor.unmount)
      const { scrolls } = columnScroll(editor)
      editor.props.progressId = 'cue-64'
      await vue.nextTick()
      await vue.nextTick()
      assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
      assert.equal(editor.rows().find((row) => row.props['data-followed'] === true)?.props.value, 65)
      assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
      assert.equal(scrolls.at(-1)?.cue, 65)
      assert.deepEqual(actions, [])
    }
  }
})

test('a synchronized stage transition with the same cue replaces a pending follow callback', async (t) => {
  const editor = editorState(makeJob(65), { view: 'source', synchronizedFollow: true, processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const { scrolls } = columnScroll(editor)
  editor.props.progressId = 'cue-64'
  await vue.nextTick()
  editor.props.activeStage = 'synthesize'
  await vue.nextTick()
  await vue.nextTick()
  assert.equal(editor.rows().find((row) => row.props['data-followed'] === true)?.props.value, 65)
  assert.equal(scrolls.at(-1)?.cue, 65)
})

test('translation progress follows its actual sparse cue ID across pages without selecting or editing it', async (t) => {
  const job = makeJob(65, [])
  job.segments[64] = { ...job.segments[64], id: 'sparse-output-900', translation: '' }
  const actions = []
  const editor = editorState(job, {
    view: 'translation', embedded: true, processing: true, activeStage: 'translate', selectedId: 'cue-0',
    drafts: { 'cue-0': 'Bản nháp đang sửa', 'sparse-output-900': '' },
    sourceDrafts: { 'cue-0': { text: 'Lời gốc đang sửa', start: 0, end: 1 } },
    onSelect: (segment) => actions.push(['select', segment.id]),
    onSeek: (segment) => actions.push(['seek', segment.id]),
  })
  t.after(editor.unmount)
  const draftsBefore = structuredClone(vue.toRaw(editor.props.drafts))
  const sourceBefore = structuredClone(vue.toRaw(editor.props.sourceDrafts))
  const dom = columnScroll(editor)
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  editor.props.progressId = 'sparse-output-900'
  await flushEditor()
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  const followed = editor.rows().find((row) => row.props['data-followed'] === true)
  assert.equal(followed.props.value, 65)
  assert.equal(followed.props['data-selected'], false)
  assert.match(editor.text(followed), /Đang theo dõi/)
  assert.match(editor.text(followed), /Chưa có bản dịch/)
  assert.deepEqual(dom.scrolls, [{ cue: 65, top: 300, behavior: 'auto' }])
  assert.equal(dom.body.scrollLeft, 77)
  assert.deepEqual(dom.outside, { scrollTop: 15, scrollLeft: 90 })
  assert.equal(editor.props.selectedId, 'cue-0')
  assert.deepEqual(actions, [])
  assert.deepEqual(vue.toRaw(editor.props.drafts), draftsBefore)
  assert.deepEqual(vue.toRaw(editor.props.sourceDrafts), sourceBefore)
  assert.equal(editor.nodes().some((node) => node.type === 'audio'), false)
})

test('only the matching processing column follows translation or voice progress', async (t) => {
  for (const [view, activeStage, processing, expected] of [
    ['translation', 'translate', true, true],
    ['voice', 'synthesize', true, true],
    ['source', 'translate', true, false],
    ['source', 'synthesize', true, false],
    ['translation', 'synthesize', true, false],
    ['voice', 'translate', true, false],
    ['translation', 'export', true, false],
    ['translation', 'translate', false, false],
    ['voice', 'synthesize', false, false],
  ]) {
    const editor = editorState(makeJob(65), { view, activeStage, processing, embedded: true })
    t.after(editor.unmount)
    const dom = columnScroll(editor)
    editor.props.progressId = 'cue-64'
    await flushEditor()
    assert.equal(editor.nodes().some((node) => node.type === 'button' && editor.text(node).trim() === 'Theo dõi mới nhất'), expected, `${view}/${activeStage}/${processing}`)
    assert.equal(dom.scrolls.length, expected ? 1 : 0)
    assert.match(editor.text(editor.pagination()), expected ? /61–65 \/ 65/ : /1–30 \/ 65/)
  }
})

test('the follow toggle holds position and resumes at the newest cue with filters cleared', async (t) => {
  const editor = editorState(makeJob(65, [1]), { view: 'translation', processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'cue-33'
  await flushEditor()
  editor.button('Theo dõi mới nhất').props.onClick()
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], false)
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.match(editor.text(editor.pagination()), /31–60 \/ 65/)
  assert.equal(dom.body.scrollTop, 300)
  assert.equal(dom.scrolls.length, 1)
  editor.search('Nguồn đoạn 2')
  editor.button('Cần kiểm tra (1)').props.onClick()
  await flushEditor()
  assert.equal(editor.rows().length, 1)
  editor.button('Theo dõi mới nhất').props.onClick()
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.equal(editor.button('Cần kiểm tra (1)').props['aria-pressed'], false)
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  assert.equal(editor.rows().find((row) => row.props['data-followed'] === true).props.value, 65)
  assert.equal(dom.scrolls.length, 2)
})

test('manual selection, pagination, search, review filtering and shared selection pause following', async (t) => {
  for (const [name, inspect] of [
    ['row selection', (editor) => editor.select('cue-32')],
    ['pagination', (editor) => editor.button('Trước').props.onClick()],
    ['search', (editor) => editor.search('Nguồn đoạn 34')],
    ['review filter', (editor) => editor.button('Cần kiểm tra (1)').props.onClick()],
    ['external selection', (editor) => { editor.props.selectedId = 'cue-0' }],
  ]) {
    const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate', selectedId: 'cue-1' })
    t.after(editor.unmount)
    const dom = columnScroll(editor)
    editor.props.progressId = 'cue-33'
    await flushEditor()
    inspect(editor)
    await flushEditor()
    const inspectedPage = editor.text(editor.pagination())
    const inspectedScroll = dom.body.scrollTop
    assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], false, name)
    editor.props.progressId = 'cue-64'
    await flushEditor()
    assert.equal(editor.text(editor.pagination()), inspectedPage, name)
    assert.equal(dom.body.scrollTop, inspectedScroll, name)
    assert.equal(dom.scrolls.length, 1, name)
    assert.equal(editor.rows().some((row) => row.props['data-followed'] === true), false, name)
  }
})

test('scrolling upward in the list pauses follow until the button resumes it', async (t) => {
  const editor = editorState(makeJob(65), { view: 'voice', processing: true, activeStage: 'synthesize' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'cue-33'
  await flushEditor()
  const list = editor.nodes().find((node) => node.type === 'ol')
  const wheel = list.props.onWheelPassive
  assert.equal(typeof wheel, 'function')
  wheel({ deltaY: 30 })
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  wheel({ deltaY: -30 })
  await flushEditor()
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], false)
  assert.equal(dom.scrolls.length, 1)
  editor.button('Theo dõi mới nhất').props.onClick()
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.equal(editor.rows().find((row) => row.props['data-followed'] === true).props.value, 65)
  assert.equal(dom.scrolls.at(-1).cue, 65)
})

test('idle checkpoints hold position and a new run follows the same cue even when its output is unchanged', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'cue-64'
  await flushEditor()
  editor.props.processing = false
  await flushEditor()
  const output = editor.props.job.segments[64].translation
  editor.props.job.segments = editor.props.job.segments.map((segment) => ({ ...segment }))
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.equal(dom.scrolls.length, 1)
  assert.equal(dom.body.scrollTop, 300)
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  assert.equal(editor.rows().some((row) => row.props['data-followed'] === true), false)
  editor.props.processing = true
  await flushEditor()
  assert.equal(editor.props.job.segments[64].translation, output)
  assert.deepEqual(dom.scrolls.map((scroll) => scroll.cue), [65, 65])
  editor.props.activeStage = 'export'
  editor.props.progressId = 'cue-1'
  await flushEditor()
  assert.equal(dom.scrolls.length, 2)
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
})

test('unknown progress IDs never guess a cue from list position or available output', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'missing-output-65'
  await flushEditor()
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
  assert.equal(dom.scrolls.length, 0)
  assert.equal(editor.rows().some((row) => row.props['data-followed'] === true), false)
  editor.props.progressId = 'cue-64'
  await flushEditor()
  editor.props.progressId = 'missing-output-2'
  await flushEditor()
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  assert.equal(dom.scrolls.length, 1)
  assert.equal(editor.rows().some((row) => row.props['data-followed'] === true), false)
})

test('pending follows check the latest stage and ID before touching the column', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'cue-33'
  editor.props.activeStage = 'export'
  await flushEditor()
  assert.equal(dom.scrolls.length, 0)
  editor.props.activeStage = 'translate'
  editor.props.progressId = 'cue-1'
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.deepEqual(dom.scrolls.map((scroll) => scroll.cue), [65])
})

test('switching projects cancels a queued follow and resets the local follow preference', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.progressId = 'cue-64'
  const nextJob = makeJob(65, [], 'next-project')
  nextJob.segments = nextJob.segments.map((segment) => ({ ...segment, id: `next-${segment.id}` }))
  editor.props.job = nextJob
  await flushEditor()
  assert.equal(dom.scrolls.length, 0)
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
  assert.equal(editor.rows().find((row) => row.props['data-selected'] === true).props.value, 1)
  editor.button('Theo dõi mới nhất').props.onClick()
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], false)
  editor.props.job = { ...nextJob, id: 'third-project' }
  editor.props.progressId = 'next-cue-64'
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.deepEqual(dom.scrolls.map((scroll) => scroll.cue), [65])
})

test('a project and shared selection changing together keep the new project default follow enabled', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate', selectedId: 'cue-1' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.button('Theo dõi mới nhất').props.onClick()
  await flushEditor()
  editor.props.job = makeJob(65, [], 'next-project')
  editor.props.selectedId = 'cue-2'
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  assert.deepEqual(dom.scrolls.map((scroll) => scroll.cue), [65])
  editor.props.selectedId = 'cue-0'
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], false)
})

test('automatic initial shared selection leaves follow enabled and does not scroll another column', async (t) => {
  const editor = editorState(makeJob(65), { view: 'voice', processing: true, activeStage: 'synthesize', selectedId: '' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  editor.props.selectedId = 'cue-0'
  await flushEditor()
  assert.equal(editor.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.equal(dom.selectionScrolls.length, 0)
  assert.equal(editor.rows().find((row) => row.props['data-selected'] === true).props.value, 1)
  editor.props.progressId = 'cue-64'
  await flushEditor()
  assert.deepEqual(dom.scrolls.map((scroll) => scroll.cue), [65])
})

test('follow scrolls only enough to reveal a row and clamps within its own column', async (t) => {
  for (const [bounds, top, calls] of [
    [{ rowTop: 60, rowBottom: 90 }, 80, 1],
    [{ rowTop: 90, rowBottom: 140, controlsBottom: 152 }, 58, 1],
    [{ rowTop: 180, rowBottom: 240 }, 120, 0],
    [{ rowTop: 2600, rowBottom: 2660 }, 1600, 1],
    [{ rowTop: 620, rowBottom: 680, scrollHeight: 200 }, 0, 1],
  ]) {
    const editor = editorState(makeJob(), { view: 'translation', processing: true, activeStage: 'translate' })
    t.after(editor.unmount)
    const dom = columnScroll(editor, bounds)
    editor.props.progressId = 'cue-2'
    await flushEditor()
    assert.equal(dom.body.scrollTop, top)
    assert.equal(dom.scrolls.length, calls)
    assert.equal(dom.body.scrollLeft, 77)
  }
  const editor = editorState(makeJob(), { view: 'voice', processing: true, activeStage: 'synthesize' })
  t.after(editor.unmount)
  const dom = columnScroll(editor)
  delete dom.body.scrollTo
  editor.props.progressId = 'cue-2'
  await flushEditor()
  assert.equal(dom.body.scrollTop, 300)
  assert.equal(dom.body.scrollLeft, 77)
})

test('each output column keeps an independent follow preference', async (t) => {
  const translation = editorState(makeJob(65), { view: 'translation', processing: true, activeStage: 'translate' })
  const voice = editorState(makeJob(65), { view: 'voice', processing: true, activeStage: 'synthesize' })
  t.after(translation.unmount)
  t.after(voice.unmount)
  const translationDom = columnScroll(translation)
  const voiceDom = columnScroll(voice)
  translation.button('Theo dõi mới nhất').props.onClick()
  translation.props.progressId = 'cue-64'
  voice.props.progressId = 'cue-64'
  await flushEditor()
  assert.equal(translation.button('Theo dõi mới nhất').props['aria-pressed'], false)
  assert.equal(voice.button('Theo dõi mới nhất').props['aria-pressed'], true)
  assert.equal(translationDom.scrolls.length, 0)
  assert.equal(voiceDom.scrolls.length, 1)
})

test('translation errors show a review count and their reason beside the affected translation', async () => {
  const job = makeJob()
  job.segments[2].translation_needs_review = true
  const html = await render(editorProps(job, { selectedId: 'cue-1' }))
  assert.match(html, /<button[^>]*aria-pressed="false"[^>]*>[^]*?Cần kiểm tra \(2\)/)
  const rows = [...html.matchAll(/<li\b[^>]*>[^]*?<\/li>/g)].map((match) => match[0])
  assert.match(rows[1], /Cần xem lại/)
  assert.match(rows[1], /Bản dịch 2/)
  assert.doesNotMatch(rows[0], /Lỗi dịch đoạn 2/)
  assert.match(html, /Chi tiết đoạn thoại[^]*?Lỗi dịch đoạn 2/)
})

test('pending untranslated cues are excluded from review counts and changed-source explanations', async (t) => {
  const job = makeJob(3, [])
  job.segments[0] = { ...job.segments[0], translation: undefined, translation_stale: true, translation_needs_review: true }
  job.segments[1] = { ...job.segments[1], translation: null, translation_stale: true, translation_needs_review: true }
  job.segments[2] = { ...job.segments[2], translation: '', translation_stale: true }
  const editor = editorState(job)
  t.after(editor.unmount)
  for (const row of editor.rows().slice(0, 2)) assert.doesNotMatch(editor.text(row), /Lời gốc.*thay đổi|Cần xem lại/)
  editor.select('cue-2')
  await vue.nextTick()
  assert.match(inspectorText(editor), /Lời gốc đã thay đổi/)
  editor.button('Cần kiểm tra (1)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 1)
  assert.equal(editor.rows()[0].props.value, 3)
})

test('language review warnings retain editable output and allow voice generation and export', async (t) => {
  const job = makeJob(1, [0])
  job.segments[0].translation = 'This output can be reviewed manually.'
  job.segments[0].translation_error = 'Bản dịch có thể chưa phải tiếng Việt.'
  const html = await render(editorProps(job, { exportReady: true }))
  assert.match(html, /Cảnh báo không chặn xử lý/)
  assert.match(html, /Chọn đoạn để xem và chỉnh sửa/)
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

const inspectorText = (editor) => editor.text(editor.nodes().find((node) => node.props?.class === 'cue-inspector'))

test('recognition and duration advisories share the filter and spoken form is inspectable', async (t) => {
  const job = makeJob(3, [])
  job.segments[0].asr_warning = 'Nghe lại lời gốc.'
  job.segments[1].duration_warning = 'Kiểm tra nhịp đọc.'
  job.segments[0].translation = 'John gặp Anna.'
  job.segments[0].audio_path = 'take.wav'
  job.segments[0].spoken_text = 'Giôn gặp An Na.'
  const editor = editorState(job, { view: 'voice', embedded: true })
  t.after(editor.unmount)
  assert.match(inspectorText(editor), /Nội dung đã tạo giọng: Giôn gặp An Na\./)
  assert.match(inspectorText(editor), /Nghe lại lời gốc\./)
  assert.match(editor.text(editor.rows()[1]), /Cần xem lại/)
  editor.button('Cần kiểm tra (2)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 2)
  assert.equal(editor.button('Tạo lại giọng').props.disabled, false)
  editor.select('cue-1')
  await vue.nextTick()
  assert.match(inspectorText(editor), /Kiểm tra nhịp đọc\./)
  editor.select('cue-0')
  editor.props.job.segments[0].audio_path = null
  await vue.nextTick()
  assert.doesNotMatch(inspectorText(editor), /Nội dung đã tạo giọng/)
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
  assert.ok(editor.rows().every((row) => editor.text(row).includes('Cần xem lại')))
  assert.deepEqual(editor.nodes().filter((node) => node.type === 'span' && node.props?.class === 'cue').map(editor.text), ['02', '34', '65'])
  assert.match(editor.text(editor.pagination()), /1–3 \/ 3/)
  editor.button('Cần kiểm tra (3)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 30)
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
})

test('resolved review flags clamp filtered pages and leave a visible way back to every segment', async (t) => {
  const editor = editorState(makeJob(65, Array.from({ length: 65 }, (_, index) => index)))
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (65)').props.onClick()
  await vue.nextTick()
  editor.button('Sau').props.onClick()
  editor.button('Sau').props.onClick()
  await vue.nextTick()
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  editor.props.job.segments = editor.props.job.segments.map((segment, index) => ({ ...segment, translation_error: index ? null : segment.translation_error, translation_needs_review: !index }))
  await vue.nextTick()
  assert.equal(editor.rows().length, 1)
  assert.match(editor.text(editor.pagination()), /1–1 \/ 1/)
  editor.props.job.segments[0].translation_error = null
  editor.props.job.segments[0].translation_needs_review = false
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
  editor.select('cue-1')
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

test('a large translation list expands only its selected cue and selection seeks the actual segment', async (t) => {
  const job = makeJob(2696)
  const actions = []
  const editor = editorState(job, {
    view: 'translation', embedded: true,
    onSelect: (segment) => actions.push(['select', segment.id]),
    onSeek: (segment) => actions.push(['seek', segment.id]),
  })
  t.after(editor.unmount)
  assert.equal(editor.rows().length, 30)
  assert.equal(editor.nodes().filter((node) => node.type === 'textarea').length, 1)
  editor.select('cue-12')
  await vue.nextTick()
  assert.deepEqual(actions, [['select', 'cue-12'], ['seek', 'cue-12']])
  assert.equal(editor.nodes().filter((node) => node.type === 'textarea').length, 1)
  const selectedRow = editor.rows().find((row) => row.props?.['data-selected'] === true)
  assert.match(editor.text(selectedRow), /Nguồn đoạn 13/)
  assert.equal(editor.nodes().some((node) => node.type === 'button' && editor.text(node).trim() === 'Xuất video'), false)
})

test('embedded columns show compact review badges and keep full reasons available on selection', async (t) => {
  for (const view of ['source', 'translation', 'voice']) {
    const job = makeJob()
    job.segments[0].warning = 'Khoảng nghỉ của đoạn đầu hơi ngắn.'
    job.segments[2].translation_needs_review = true
    const editor = editorState(job, { view, embedded: true, dirty: true })
    t.after(editor.unmount)
    assert.equal(editor.nodes().some((node) => node.props?.class === 'cue-count'), false)
    assert.equal(editor.nodes().some((node) => node.type === 'input' && node.props?.['aria-label'] === 'Tìm đoạn thoại'), true)
    assert.ok(editor.pagination())
    assert.match(editor.nodes().map(editor.text).join(''), /Lưu các đoạn và tùy chọn đã sửa/)
    const reviewButton = editor.nodes().find((node) => node.type === 'button' && editor.text(node).trim() === 'Cần kiểm tra (3)')
    assert.equal(!!reviewButton, true)
    assert.equal(editor.nodes().some((node) => node.type === 'p' && editor.text(node).includes('Cảnh báo không chặn xử lý')), true)
    assert.match(inspectorText(editor), /Khoảng nghỉ của đoạn đầu hơi ngắn/)
    assert.match(editor.text(editor.rows()[1]), /Cần xem lại/)
    assert.doesNotMatch(editor.text(editor.rows()[1]), /Lỗi dịch đoạn 2/)
    assert.match(editor.text(editor.rows()[2]), /Cần xem lại/)
    assert.doesNotMatch(editor.text(editor.rows()[2]), /Lời gốc hoặc ngữ cảnh đã thay đổi/)
    editor.select('cue-1')
    await vue.nextTick()
    assert.match(inspectorText(editor), /Lỗi dịch đoạn 2/)
    assert.match(editor.text(editor.rows()[1]), /Cần xem lại/)
    assert.match(editor.text(editor.rows()[0]), /Cần xem lại/)
    assert.doesNotMatch(editor.text(editor.rows()[0]), /Khoảng nghỉ của đoạn đầu hơi ngắn/)
  }
})

test('search finds source or translation across all pages while keeping real cue numbers', async (t) => {
  const editor = editorState(makeJob(65), { view: 'translation' })
  t.after(editor.unmount)
  editor.button('Sau').props.onClick()
  await vue.nextTick()
  editor.search('nguồn đoạn 65')
  await vue.nextTick()
  assert.equal(editor.rows().length, 1)
  assert.match(editor.text(editor.rows()[0]), /Bản dịch 65/)
  assert.deepEqual(editor.nodes().filter((node) => node.type === 'span' && node.props?.class === 'cue').map(editor.text), ['65'])
  assert.match(editor.text(editor.pagination()), /1–1 \/ 1/)
  editor.search('BẢN DỊCH 34')
  await vue.nextTick()
  assert.equal(editor.rows().length, 1)
  assert.match(editor.text(editor.rows()[0]), /Nguồn đoạn 34/)
})

test('shared selection reveals an off-page cue and removes incompatible local filters', async (t) => {
  const editor = editorState(makeJob(65, [1]), { view: 'source', selectedId: 'cue-1' })
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (1)').props.onClick()
  editor.search('Nguồn đoạn 2')
  await vue.nextTick()
  editor.props.selectedId = 'cue-64'
  await vue.nextTick()
  assert.match(editor.text(editor.pagination()), /61–65 \/ 65/)
  assert.equal(editor.button('Cần kiểm tra (1)').props['aria-pressed'], false)
  assert.match(editor.text(editor.rows().find((row) => row.props?.['data-selected'] === true)), /Nguồn đoạn 65/)
})

test('review filter includes metadata-only review and stale flags across all pages', async (t) => {
  const job = makeJob(65, [1])
  job.segments[33].translation_needs_review = true
  job.segments[64].translation_stale = true
  const editor = editorState(job, { view: 'translation', selectedId: 'cue-33' })
  t.after(editor.unmount)
  editor.button('Cần kiểm tra (3)').props.onClick()
  await vue.nextTick()
  assert.equal(editor.rows().length, 3)
  assert.deepEqual(editor.rows().map((row) => row.props.value), [2, 34, 65])
  assert.match(inspectorText(editor), /Lời gốc hoặc ngữ cảnh đã thay đổi/)
  editor.select('cue-1')
  await vue.nextTick()
  assert.match(inspectorText(editor), /Lỗi dịch đoạn 2/)
  editor.select('cue-64')
  await vue.nextTick()
  assert.match(inspectorText(editor), /Lời gốc đã thay đổi/)
  assert.equal(editor.nodes().find((node) => node.type === 'textarea').props.disabled, false)
  editor.props.job.segments[33].translation_needs_review = false
  await vue.nextTick()
  assert.equal(editor.button('Cần kiểm tra (2)').props['aria-pressed'], true)
  assert.deepEqual(editor.rows().map((row) => row.props.value), [2, 65])
})

test('external selection scrolls the selected row into view while local browsing and updates keep the scroll position', async (t) => {
  const editor = editorState(makeJob(65), { selectedId: 'cue-0', embedded: true, view: 'translation' })
  t.after(editor.unmount)
  const list = editor.nodes().find((node) => node.type === 'ol')
  assert.ok(list.ref?.r, 'The list must expose its element for linked-column scrolling')
  const scrolls = []
  list.ref.r.value = {
    querySelector(selector) {
      assert.equal(selector, '[data-selected="true"]')
      const selected = editor.rows().find((row) => row.props['data-selected'] === true)
      return { scrollIntoView: (options) => scrolls.push([selected.props.value, options]) }
    },
  }
  editor.select('cue-1')
  await vue.nextTick()
  assert.deepEqual(scrolls, [])
  editor.props.selectedId = 'cue-64'
  await vue.nextTick()
  await vue.nextTick()
  assert.deepEqual(scrolls, [[65, { block: 'nearest', inline: 'nearest' }]])
  const selectedButton = editor.nodes().find((node) => node.type === 'button' && node.props?.['data-cue-id'] === 'cue-64')
  assert.equal(selectedButton.props['aria-label'], 'Chọn đoạn 65')
  editor.props.job.segments = editor.props.job.segments.map((segment) => ({ ...segment }))
  editor.search('65')
  await vue.nextTick()
  assert.equal(scrolls.length, 1)
})

test('live updates preserve selection and drafts; a different job resets local navigation', async (t) => {
  const job = makeJob(65)
  const editor = editorState(job, { view: 'translation', selectedId: 'cue-64' })
  t.after(editor.unmount)
  const input = editor.nodes().find((node) => node.type === 'textarea')
  assert.ok(input, 'Off-page selection must be revealed on mount')
  input.props['onUpdate:modelValue']('Bản nháp chưa lưu')
  editor.props.job.segments = editor.props.job.segments.map((segment) => ({ ...segment }))
  await vue.nextTick()
  assert.match(editor.text(editor.rows().find((row) => row.props?.['data-selected'] === true)), /Nguồn đoạn 65/)
  assert.equal(editor.props.drafts['cue-64'], 'Bản nháp chưa lưu')
  editor.search('65')
  await vue.nextTick()
  editor.props.job = makeJob(65, [], 'new-project')
  await vue.nextTick()
  assert.match(editor.text(editor.pagination()), /1–30 \/ 65/)
  assert.match(editor.text(editor.rows().find((row) => row.props?.['data-selected'] === true)), /Nguồn đoạn 1/)
})

test('source view retains timing validation, source saves and busy pause without translation controls', async (t) => {
  const job = makeJob(1, [])
  const actions = []
  const editor = editorState(job, {
    view: 'source',
    sourceDrafts: { 'cue-0': { text: job.segments[0].text, start: 0, end: 1 } },
    onSaveSource: (segment) => actions.push(['saveSource', segment.id]),
    onPause: () => actions.push(['pause']),
  })
  t.after(editor.unmount)
  assert.equal(editor.nodes().filter((node) => node.type === 'textarea').length, 1)
  assert.equal(editor.button('Lưu lời gốc và thời gian').props.disabled, true)
  editor.props.sourceDrafts['cue-0'].end = -1
  await vue.nextTick()
  assert.equal(editor.button('Lưu lời gốc và thời gian').props.disabled, true)
  editor.props.sourceDrafts['cue-0'].end = 2
  await vue.nextTick()
  assert.equal(editor.button('Lưu lời gốc và thời gian').props.disabled, false)
  editor.button('Lưu lời gốc và thời gian').props.onClick()
  editor.props.busy = true
  editor.props.job.status = 'running'
  await vue.nextTick()
  assert.equal(editor.button('Lưu lời gốc và thời gian').props.disabled, true)
  assert.equal(editor.nodes().find((node) => node.type === 'textarea').props.disabled, true)
  assert.equal(editor.nodes().filter((node) => node.type === 'input' && node.props?.type === 'number').every((node) => node.props.disabled), true)
  editor.button('Tạm dừng an toàn').props.onClick()
  editor.props.pausing = true
  await vue.nextTick()
  assert.equal(editor.button('Chờ lưu và tạm dừng').props.disabled, true)
  assert.deepEqual(actions, [['saveSource', 'cue-0'], ['pause']])
})

test('voice view retains override, preview and WAV import and guards dirty source and translation', async (t) => {
  const job = makeJob(1, [0])
  job.options.voice_mode = 'gender'
  job.segments[0].audio_path = 'cue.wav'
  const actions = []
  const editor = editorState(job, {
    view: 'voice', embedded: true,
    sourceDrafts: { 'cue-0': { text: job.segments[0].text, start: 0, end: 1 } },
    onVoiceGender: (segment, gender) => actions.push(['voiceGender', segment.id, gender]),
    onPreview: (segment) => actions.push(['preview', segment.id]),
    onImportAudio: (segment) => actions.push(['importAudio', segment.id]),
    onRegenerate: (segment) => actions.push(['regenerate', segment.id]),
  })
  t.after(editor.unmount)
  assert.equal(editor.nodes().filter((node) => node.type === 'textarea').length, 0)
  const voiceSelect = () => editor.nodes().find((node) => node.type === 'select')
  voiceSelect().props.onChange({ target: { value: 'female' } })
  editor.button('Nghe đoạn').props.onClick()
  editor.button('Nhập WAV cho đoạn').props.onClick()
  editor.button('Tạo lại giọng').props.onClick()
  assert.deepEqual(actions, [['voiceGender', 'cue-0', 'female'], ['preview', 'cue-0'], ['importAudio', 'cue-0'], ['regenerate', 'cue-0']])
  editor.props.drafts['cue-0'] = 'Bản nháp mới'
  await vue.nextTick()
  assert.equal(editor.button('Lưu và tạo giọng').props.disabled, false)
  assert.equal(editor.button('Nhập WAV cho đoạn').props.disabled, true)
  assert.equal(editor.button('Nghe đoạn').props.disabled, true)
  editor.props.sourceDrafts['cue-0'].text = 'Lời gốc sửa'
  await vue.nextTick()
  assert.equal(voiceSelect().props.disabled, true)
  assert.equal(editor.button('Lưu và tạo giọng').props.disabled, true)
  editor.props.busy = true
  await vue.nextTick()
  assert.equal(editor.button('Nhập WAV cho đoạn').props.disabled, true)
})
