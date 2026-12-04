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
function loadComponent(filename) {
  const path = new URL(`../src/components/${filename}.vue`, import.meta.url)
  const { descriptor } = parse(readFileSync(path, 'utf8'))
  const compiled = ts.transpileModule(compileScript(descriptor, { id: `${filename}-test`, inlineTemplate: true }).content, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  new Function('require', 'module', 'exports', compiled)(
    (name) => name === '../workflow' ? workflow : name === './ModelSelect.vue' ? loadComponent('ModelSelect') : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports,
  )
  return module.exports.default
}
const component = loadComponent('ProjectLibrary')
const render = (props) => renderToString(vue.createSSRApp(component, { jobs: [], busy: false, ...props }))

function job(id, overrides = {}) {
  return {
    id, title: `Video ${id}`, source: `D:\\Videos\\${id}.mp4`, status: 'ready', stage: '',
    segments: [], warnings: [], options: { voice_mode: 'single' }, ...overrides,
  }
}

// Capture real render VNodes and handlers without mounting browser form directives.
function libraryState(overrides = {}) {
  const props = vue.reactive({ jobs: [], busy: false, ...overrides })
  let tree
  const captured = { ...component, setup(componentProps, context) {
    const renderLibrary = component.setup(componentProps, context)
    return (...args) => { tree = renderLibrary(...args); return null }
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
    const found = nodes().find((node) => node.type === 'button' && (node.props?.['aria-label'] === label || text(node).trim() === label))
    assert.ok(found, `Missing button: ${label}`)
    return found
  }
  return { props, nodes, text, button, rows: () => nodes().filter((node) => node.type === 'li'), unmount: () => app.unmount() }
}

test('empty library explains how to create a project and keeps external project opening available', async () => {
  const html = await render()
  assert.match(html, /Chưa có video nào/)
  assert.match(html, /Tạo dự án mới/)
  assert.match(html, /Mở thư mục dự án/)
})

test('library presents duration, advisory review count and exported versions with each project', async () => {
  const html = await render({ jobs: [job('talk', {
    title: 'Bài nói chuyện', metadata: { duration: 125 },
    segments: [
      { id: 'one', translation_error: 'Cần xem lại', translation_needs_review: true },
      { id: 'two', translation: 'Bản dịch trước', translation_stale: true },
      { id: 'three', translation: 'Sẵn sàng' },
    ], exports: [{ path: 'out-1.mp4' }, { path: 'out-2.mp4' }],
  }), job('new')] })
  for (const text of ['Bài nói chuyện', '02:05', '2 đoạn cần kiểm tra', '2 phiên bản đã xuất', 'Chưa xuất video']) assert.ok(html.includes(text), text)
})

test('project summaries use saved transcription receipts when cue bodies are not loaded', async () => {
  const html = await render({ jobs: [
    job('receipt', { stages: { transcribe: { status: 'ready', total: 2696 } } }),
    job('ready', { stages: { transcribe: { status: 'ready' } } }),
    job('stale', { stages: { transcribe: { status: 'stale', total: 0 } } }),
    job('pending', { stages: { transcribe: { status: 'pending' } } }),
    job('loaded', { segments: [{ id: 'one' }, { id: 'two' }], stages: { transcribe: { status: 'ready', total: 2696 } } }),
  ] })
  const rows = [...html.matchAll(/<li\b[^>]*>[^]*?<\/li>/g)].map((match) => match[0])
  assert.match(rows[0], /2696 đoạn thoại/)
  assert.match(rows[1], /Đã có lời gốc/)
  assert.match(rows[2], /Có lời gốc cần cập nhật/)
  assert.match(rows[3], /Chưa có lời thoại/)
  assert.match(rows[4], /2 đoạn thoại/)
  assert.doesNotMatch(html, /0 đoạn thoại/)
})

test('library uses lightweight summary counts and loaded cues override stale counts', async () => {
  const summary = job('summary', { segment_count: 2696, review_count: 4 })
  const html = await render({ jobs: [summary] })
  assert.match(html, /2696 đoạn thoại/)
  assert.match(html, /4 đoạn cần kiểm tra/)

  const loaded = await render({ jobs: [{ ...summary, segments: [{ text: 'Source', translation: 'Bản dịch' }] }] })
  assert.match(loaded, /1 đoạn thoại/)
  assert.doesNotMatch(loaded, /đoạn cần kiểm tra/)
  const empty = await render({ jobs: [{ ...summary, segment_count: 0 }] })
  assert.doesNotMatch(empty, /đoạn cần kiểm tra/)
})

test('unfinished ASR chunk counts are not presented as finalized dialogue counts', async () => {
  const html = await render({ jobs: [job('paused-asr', { status: 'paused', stages: {
    transcribe: { status: 'paused', completed: 2, total: 5, progress_unit: 'chunks' },
  } })] })
  assert.match(html, /Nhận dạng 2\/5 khối âm thanh/)
  assert.doesNotMatch(html, /5 đoạn thoại/)
})

test('saved running projects show interruption while the active project shows current progress', async () => {
  const jobs = [job('active', { status: 'running' }), job('saved', { status: 'running' })]
  const html = await render({ jobs, busy: true, currentId: 'active' })
  const rows = [...html.matchAll(/<li\b[^>]*>[^]*?<\/li>/g)].map((match) => match[0])
  assert.equal(rows.length, 2)
  assert.match(rows[0], /Đang chạy/)
  assert.match(rows[0], /Đang mở/)
  assert.match(rows[1], /Gián đoạn/)
  assert.doesNotMatch(rows[1], /Đang chạy/)
  assert.match(await render({ jobs, busy: false, currentId: 'active' }), /Gián đoạn/)
})

test('search matches Vietnamese titles and filenames without accents and can recover from no results', async (t) => {
  const library = libraryState({ jobs: [job('one', { title: 'Phỏng vấn mùa hè' }), job('recording', { title: '' })] })
  t.after(library.unmount)
  const search = library.nodes().find((node) => node.type === 'input' && node.props?.type === 'search')
  assert.ok(search, 'Project search is available')
  search.props['onUpdate:modelValue']('phong van')
  await vue.nextTick()
  assert.equal(library.rows().length, 1)
  assert.match(library.text(library.rows()[0]), /Phỏng vấn mùa hè/)
  search.props['onUpdate:modelValue']('recording.mp4')
  await vue.nextTick()
  assert.equal(library.rows().length, 1)
  assert.match(library.text(library.rows()[0]), /recording.mp4/)
  search.props['onUpdate:modelValue']('missing')
  await vue.nextTick()
  assert.equal(library.rows().length, 0)
  assert.match(library.nodes().map(library.text).join(''), /Không tìm thấy video phù hợp/)
  library.button('Xóa tìm kiếm').props.onClick()
  await vue.nextTick()
  assert.equal(library.rows().length, 2)
})

test('explicit project actions emit the intended project and processing locks mutations', async (t) => {
  const project = job('one', { title: 'Phỏng vấn' })
  const actions = []
  const library = libraryState({ jobs: [project],
    onOpen: (value) => actions.push(['open', value.id]),
    onDeleteProject: (value) => actions.push(['delete', value.id]),
    onCreate: () => actions.push(['create']), onOpenProject: () => actions.push(['openProject']), onRefresh: () => actions.push(['refresh']),
  })
  t.after(library.unmount)
  library.button('Mở dự án Phỏng vấn').props.onClick()
  library.button('Xóa dự án Phỏng vấn').props.onClick()
  library.button('Tạo dự án mới').props.onClick()
  library.button('Mở thư mục dự án').props.onClick()
  library.button('Làm mới danh sách').props.onClick()
  assert.deepEqual(actions, [['open', 'one'], ['delete', 'one'], ['create'], ['openProject'], ['refresh']])
  library.props.busy = true
  await vue.nextTick()
  for (const label of ['Mở dự án Phỏng vấn', 'Xóa dự án Phỏng vấn', 'Tạo dự án mới', 'Mở thư mục dự án', 'Làm mới danh sách']) assert.equal(library.button(label).props.disabled, true, label)
})

test('ready setup keeps hardware and inventory collapsed while failures retain visible error logs', async () => {
  const setup = loadComponent('SystemCheck')
  const props = { report: { ready: true, checks: [], hardware: { gpus: [] } }, busy: false, checking: false,
    installation: { status: 'idle', progress: 0, message: '', logs: [], error: '', logPath: '' }, whisperModel: 'large-v3-turbo', ollamaModel: 'qwen2.5:3b' }
  const ready = await renderToString(vue.createSSRApp(setup, props))
  const details = [...ready.matchAll(/<details\b([^>]*)>\s*<summary\b[^>]*>([^]*?)<\/summary>/g)]
  for (const label of ['Phần mềm và mô hình', 'Phần cứng']) {
    const disclosure = details.find((match) => match[2].includes(label))
    assert.ok(disclosure, `${label} remains available`)
    assert.doesNotMatch(disclosure[1], /\bopen\b/, `${label} starts collapsed when ready`)
  }
  const failure = await renderToString(vue.createSSRApp(setup, { ...props, report: { ...props.report, ready: false },
    installation: { ...props.installation, status: 'failed', error: 'Không tải được mô hình', logs: ['Chi tiết lỗi từ bộ cài'], logPath: 'D:\\setup.log' } }))
  assert.match(failure, /Không tải được mô hình/)
  assert.match(failure, /<details[^>]*open[^>]*>\s*<summary>Chi tiết thiết lập<\/summary>/)
  assert.match(failure, /Chi tiết lỗi từ bộ cài/)
  assert.match(failure, /D:\\setup.log/)
})

test('settings keeps existing custom choices available without exposing them in the main form', async () => {
  const html = await renderToString(vue.createSSRApp(loadComponent('SettingsForm'), {
    modelValue: { ...workflow.defaultSettings, ollama_model: 'custom:model', python_path: 'D:\\Python\\python.exe' },
    modelChoices: { whisper: ['distil-large-v3.5', 'base.en'], ollama: ['gemma3:4b'] }, busy: false, dirty: true,
  }))
  const [main, advanced] = html.split(/<details\b[^>]*>/)
  assert.match(main, /Nơi lưu video và dự án/)
  assert.match(main, /Đổi thư mục/)
  assert.match(main, /Chọn mô hình dịch/)
  assert.match(main, /Cân bằng/)
  assert.match(main, /Ưu tiên ngữ cảnh/)
  assert.match(main, /Đang dùng mô hình tùy chỉnh/)
  assert.doesNotMatch(main, /custom:model|Python|Whisper|Qwen/)
  assert.match(advanced, /Tùy chọn nâng cao/)
  assert.match(advanced, /<option[^>]*value="distil-large-v3\.5"/)
  assert.match(advanced, /<option[^>]*value="gemma3:4b"/)
  assert.match(advanced, /<option[^>]*disabled[^>]*value="custom:model"|<option[^>]*value="custom:model"[^>]*disabled/)
  assert.doesNotMatch(advanced, /<option[^>]*value="qwen2\.5:[37]b"/)
  assert.match(advanced, /value="D:\\Python\\python.exe"/)
  assert.match(html, /Lưu thay đổi/)
})

test('settings offers Hy-MT as the default and selects its installed model', async () => {
  const html = await renderToString(vue.createSSRApp(loadComponent('SettingsForm'), {
    modelValue: { ...workflow.defaultSettings }, busy: false, dirty: false,
    modelChoices: { whisper: ['large-v3-turbo'], ollama: ['hy-mt3:1.8b-q8_0', 'qwen2.5:3b'] },
  }))
  assert.match(html, /<input[^>]*type="radio"[^>]*value="hy-mt3:1\.8b-q8_0"[^>]*checked|<input[^>]*type="radio"[^>]*checked[^>]*value="hy-mt3:1\.8b-q8_0"/)
  assert.match(html, /<option[^>]*value="hy-mt3:1\.8b-q8_0">hy-mt3:1\.8b-q8_0<\/option>/)
  assert.doesNotMatch(html, /hy-mt3:1\.8b-q8_0 \(đang chọn\)/)
  assert.doesNotMatch(html, /Nếu máy thiếu mô hình đã chọn/)
  assert.doesNotMatch(html, /Đang dùng mô hình tùy chỉnh/)
})
