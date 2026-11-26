import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { compileScript, compileTemplate, parse } from '@vue/compiler-sfc'
import { createRenderer, nextTick } from 'vue'
import ts from 'typescript'
import * as workflow from '../src/workflow.ts'
import * as timing from '../src/timing.ts'
import * as presentation from '../src/presentation.ts'
import * as studio from '../src/studio.ts'
import * as review from '../src/review.ts'

// Mount the real App and every child SFC. Only WebView/OS boundaries are fake;
// there is no project-directory access, native engine, or substituted UI component.
const require = createRequire(import.meta.url)
const sourceDirectory = fileURLToPath(new URL('../src/', import.meta.url))
const expectedHeadings = ['Video gốc', 'Lời gốc', 'Bản dịch', 'Giọng đọc', 'Kết quả']

function syntheticJob() {
  return {
    id: 'synthetic-2696', title: 'Synthetic long video', source: 'fixture://source.mp4',
    directory: 'fixture://project', source_available: true, status: 'paused', stage: 'translate', mode: 'auto',
    options: { source_language: 'en', target_language: 'vi', voice: 'preset', voice_mode: 'single', speed: 1, style: '', glossary: '' },
    settings: { ...workflow.defaultSettings }, warnings: [], logs: [],
    metadata: { duration: 6000, width: 1920, height: 1080, fps: 30, codec: 'h264', size: 1048576,
      audio_tracks: [{ index: 0, codec: 'aac', channels: 2, language: 'en' }] },
    stages: {
      probe: { status: 'ready' }, extract: { status: 'ready' }, transcribe: { status: 'ready' },
      translate: { status: 'paused' }, synthesize: { status: 'pending' }, align: { status: 'ready' }, mux: { status: 'ready' },
    },
    artifacts: { source_audio: 'fixture://source.wav', dubbed: 'fixture://aligned.wav' },
    output: 'fixture://export-2.mp4',
    exports: [
      { path: 'fixture://export-1.mp4', created: 1, revision: 1 },
      { path: 'fixture://export-2.mp4', created: 2, revision: 2 },
    ],
    segments: Array.from({ length: 2696 }, (_, index) => ({
      id: `cue-${index + 1}`, start: index * 2, end: index * 2 + 1.5, text: `Source sentence ${index + 1}`,
      // The engine distinguishes a saved empty model result from a missing
      // result. Preserve one empty output; an absent value is still pending.
      translation: index < 36 ? index === 4 ? '' : index === 0 ? '  Bản dịch 1 \n' : `Bản dịch ${index + 1}` : undefined,
      audio_path: index < 8 && index !== 4 ? `fixture://cue-${index + 1}.wav` : null,
      ...(index === 1 ? { translation_needs_review: true } : {}),
      ...(index === 2 ? { translation_stale: true } : {}),
      ...(index === 3 ? { translation_error: 'Review the untranslated name' } : {}),
      ...(index === 4 ? { translation_error: 'Model returned empty output', translation_needs_review: true } : {}),
    })),
  }
}

const descendants = (element) => [element, ...element.children.flatMap(descendants)]
const content = (element) => element.text + element.children.map(content).join('')
const findAll = (element, predicate) => descendants(element).filter(predicate)
const byTag = (element, tag) => findAll(element, (entry) => entry.tag === tag)
const hasClass = (element, name) => String(element.props.class || '').split(/\s+/).includes(name)
const disabled = (element) => {
  for (let current = element; current; current = current.parent) {
    if ((current === element || current.tag === 'fieldset') && current.props.disabled) return true
  }
  return false
}
function only(values, description) {
  assert.equal(values.length, 1, `Expected one ${description}, found ${values.length}`)
  return values[0]
}
const button = (element, label) => only(byTag(element, 'button').filter((entry) => content(entry).trim() === label), `button ${label}`)
const column = (element, name) => only(findAll(element, (entry) => entry.props['data-column'] === name), `column ${name}`)
const rows = (element) => findAll(element, (entry) => hasClass(entry, 'cue-row'))
const cueIds = (element) => findAll(element, (entry) => entry.props['data-cue-id']).map((entry) => entry.props['data-cue-id'])
const selectedIds = (element) => findAll(element, (entry) => entry.props['data-cue-id'] && entry.props['aria-pressed'] === true).map((entry) => entry.props['data-cue-id'])
const search = (element) => only(byTag(element, 'input').filter((entry) => entry.props.type === 'search'), 'cue search')
const cueTextarea = (element) => only(byTag(element, 'textarea'), 'selected cue textarea')
const savedCount = (element) => content(only(byTag(only(findAll(element, (entry) => hasClass(entry, 'column-count')), 'column summary'), 'strong'), 'saved count'))
const settle = async () => { await new Promise(setImmediate); await nextTick(); await nextTick() }

async function mountStudio(t, fixture = syntheticJob(), control = {}) {
  const errors = []
  const warnings = []
  const calls = []
  const mediaRequests = []
  const scrolls = []
  const mediaQueries = []
  const listeners = new Map()
  const pending = []
  const native = {
    async engine(_settings, action, args) {
      calls.push({ action, ...structuredClone(args) })
      if (action === 'check') {
        const ready = control.check ? await control.check() : true
        return { ready, checks: [], voices: [{ id: 'preset', label: 'Preset voice' }], hardware: { gpus: [], cuda_devices: 0 } }
      }
      if (action === 'list_jobs') return [structuredClone(fixture)]
      if (action === 'get_job') {
        assert.equal(args.job_id, fixture.id)
        return structuredClone(fixture)
      }
      if (action === 'edit_segment') {
        assert.equal(args.job_id, fixture.id)
        await control.beforeEdit?.(args)
        fixture.segments = fixture.segments.map((row) => row.id === args.segment_id
          ? { ...row, translation: args.text, translation_error: null, translation_needs_review: false, translation_stale: false, translation_generation_issue: null }
          : row)
        return structuredClone(fixture)
      }
      if (['run', 'run_stage', 'export', 'regenerate_segment'].includes(action)) {
        assert.equal(args.job_id, fixture.id)
        return new Promise((resolve) => pending.push(() => resolve(structuredClone(fixture))))
      }
      throw new Error(`Unexpected native mutation: ${action}`)
    },
    async mediaUrl(file) {
      assert.ok(file.startsWith('fixture://'), 'Media must stay within the synthetic fixture')
      mediaRequests.push(file)
      return `media:${file}`
    },
    async pauseEngine() { calls.push({ action: 'pause' }) },
    async cancelEngine() { throw new Error('No immediate cancellation is expected') },
    async pickVideo() { throw new Error('No real video selection is allowed') },
    async pickDirectory() { throw new Error('No real directory selection is allowed') },
    async pickArtifact() { throw new Error('No real artifact selection is allowed') },
  }

  const globals = new Map(['window', 'document', 'localStorage', 'Document', 'ShadowRoot'].map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]))
  const saved = new Map([
    ['dubbing.settings.v1', JSON.stringify(workflow.defaultSettings)],
    ['dubbing.settings.version', '3'], ['dubbing.seenSystemCheck', 'yes'],
  ])
  globalThis.window = {
    setInterval: () => 1, clearInterval() {},
    matchMedia(query) {
      assert.equal(query, '(prefers-reduced-motion: reduce)', 'Declare any new media-query boundary explicitly')
      mediaQueries.push(query)
      return { matches: true }
    },
  }
  globalThis.document = { activeElement: null }
  globalThis.Document = class TestDocument {}
  globalThis.ShadowRoot = class TestShadowRoot {}
  globalThis.localStorage = { getItem: (key) => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) }

  function node(tag = '', text = '') {
    const events = new Map()
    return {
      tag, tagName: tag.toUpperCase(), text, children: [], props: {}, parent: null, value: '',
      readyState: 1, duration: 6000, currentTime: 0, scrollTop: 0, clientTop: 0, clientHeight: 300, scrollHeight: 10000,
      get options() { return byTag(this, 'option') },
      getRootNode() { return globalThis.document },
      get dataset() { return { column: this.props['data-column'] } },
      get textContent() { return content(this) },
      set textContent(value) { this.text = value; this.children = [] },
      addEventListener(name, handler) { events.set(name, [...events.get(name) || [], handler]) },
      removeEventListener(name, handler) { events.set(name, (events.get(name) || []).filter((item) => item !== handler)) },
      setAttribute(name, value) { this.props[name] = value },
      removeAttribute(name) { delete this.props[name] },
      dispatch(name) {
        assert.equal(disabled(this), false, `Cannot interact with disabled ${this.tag}`)
        const event = { target: this, currentTarget: this, stopPropagation() {}, preventDefault() {} }
        for (const handler of events.get(name) || []) handler(event)
        const handler = this.props[`on${name[0].toUpperCase()}${name.slice(1)}`]
        for (const callback of Array.isArray(handler) ? handler : handler ? [handler] : []) callback(event)
      },
      querySelector(selector) {
        // These are the real navigation/selection DOM boundaries used by App and
        // TranscriptEditor. Unsupported selectors fail loudly instead of silently
        // hiding a new WebView dependency in a permissive renderer mock.
        assert.ok(/^#column-(video|source|translation|voice|result)$/.test(selector) || ['[data-selected="true"]', '[data-followed="true"]', '[aria-current="true"]'].includes(selector), `Unsupported querySelector: ${selector}`)
        if (selector === '[aria-current="true"]') return descendants(this).find((entry) => entry.props['aria-current'] === 'true') ?? null
        return descendants(this).find((entry) => selector[0] === '#'
          ? entry.props.id === selector.slice(1) : entry.props[selector === '[data-followed="true"]' ? 'data-followed' : 'data-selected'] === true) ?? null
      },
      closest(selector) {
        assert.equal(selector, '.column-body', 'Follow must target only its vertical column')
        for (let ancestor = this; ancestor; ancestor = ancestor.parent) if (hasClass(ancestor, 'column-body')) return ancestor
        return null
      },
      scrollTo(options) {
        assert.ok(hasClass(this, 'column-body'), 'Automatic following must scroll only a column body')
        assert.equal(options.left, undefined, 'Following must not move the horizontal board')
        assert.ok(Number.isFinite(options.top) && options.top > 0, 'Following must reveal the row with a real vertical scroll offset')
        this.scrollTop = options.top
        let owner = this.parent
        while (owner && !owner.props['data-column']) owner = owner.parent
        scrolls.push({ kind: 'vertical-follow', column: owner?.props['data-column'], ...options })
      },
      querySelectorAll(selector) {
        assert.equal(selector, '[data-column]', 'Declare any new querySelectorAll boundary explicitly')
        return descendants(this).filter((entry) => entry.props['data-column'])
      },
      scrollIntoView(options) {
        assert.ok(this.props['data-column'] || this.props['data-selected'] === true, 'Only workflow columns and selected cue rows should scroll')
        assert.ok(options && options.block === 'nearest')
        scrolls.push({ column: this.props['data-column'], cue: cueIds(this)[0], ...options })
      },
      getBoundingClientRect() {
        if (hasClass(this, 'column-body')) return { left: 0, top: 0, bottom: 300 }
        if (hasClass(this, 'cue-follow-controls')) return { left: 0, top: 0, bottom: 52 }
        return { left: 0, top: 400, bottom: 500 }
      },
    }
  }
  const cache = new Map()
  function loadComponent(file) {
    if (cache.has(file)) return cache.get(file)
    const { descriptor } = parse(readFileSync(file, 'utf8'), { filename: file })
    const script = compileScript(descriptor, { id: file, inlineTemplate: false })
    const transpile = (code) => ts.transpileModule(code, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText
    const module = { exports: {} }
    const imports = (name) => {
      if (name.endsWith('.vue')) return loadComponent(path.resolve(path.dirname(file), name))
      if (['./workflow', '../workflow'].includes(name)) return workflow
      if (['./timing', '../timing'].includes(name)) return timing
      if (['./presentation', '../presentation'].includes(name)) return presentation
      if (['./studio', '../studio'].includes(name)) return studio
      if (['./review', '../review'].includes(name)) return review
      if (name === './native') return native
      if (name === '@tauri-apps/api/core') return { isTauri: () => true }
      if (name === '@tauri-apps/api/event') return { listen: async (name, callback) => {
        assert.ok(['engine-event', 'video-dropped', 'video-drop-error'].includes(name))
        listeners.set(name, callback)
        return () => listeners.delete(name)
      } }
      return require(name)
    }
    new Function('require', 'module', 'exports', transpile(script.content))(imports, module, module.exports)
    const template = compileTemplate({
      id: file, filename: file, source: descriptor.template.content,
      compilerOptions: { bindingMetadata: script.bindings, expressionPlugins: ['typescript'] },
    })
    assert.deepEqual(template.errors, [])
    new Function('require', 'module', 'exports', transpile(template.code))(imports, module, module.exports)
    module.exports.default.render = module.exports.render
    cache.set(file, module.exports)
    return module.exports
  }
  const renderer = createRenderer({
    createElement: (tag) => node(tag), createText: (text) => node('', text), createComment: () => node(),
    setText: (element, value) => { element.text = value },
    setElementText: (element, value) => { element.textContent = value },
    patchProp: (element, key, _previous, value) => { element.props[key] = value; element[key] = value },
    insert(element, parent, anchor = null) {
      if (element.parent) element.parent.children.splice(element.parent.children.indexOf(element), 1)
      element.parent = parent
      const position = anchor ? parent.children.indexOf(anchor) : -1
      if (position < 0) parent.children.push(element)
      else parent.children.splice(position, 0, element)
    },
    remove(element) {
      if (element.parent) element.parent.children.splice(element.parent.children.indexOf(element), 1)
      element.parent = null
    },
    parentNode: (element) => element.parent,
    nextSibling: (element) => element.parent?.children[element.parent.children.indexOf(element) + 1] ?? null,
  })
  const root = node('root')
  const app = renderer.createApp(loadComponent(path.join(sourceDirectory, 'App.vue')).default, control.appProps)
  app.config.errorHandler = (error, _instance, info) => errors.push(`${info}: ${error.stack}`)
  app.config.warnHandler = (message) => warnings.push(message)
  t.after(async () => {
    for (const finish of pending) finish()
    await settle()
    app.unmount()
    for (const [key, descriptor] of globals) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else delete globalThis[key]
    }
    assert.deepEqual(errors, [], 'The full App must not raise render or event-handler errors')
    assert.deepEqual(warnings, [], 'The full App must not raise Vue warnings')
  })
  app.mount(root)
  await settle()
  return {
    root, calls, mediaRequests, scrolls, mediaQueries,
    async click(element) { element.dispatch('click'); await settle() },
    async input(element, value) { element.value = value; element.dispatch('input'); await settle() },
    async emit(payload) { listeners.get('engine-event')({ payload: structuredClone(payload) }); await settle() },
    async open() {
      button(root, 'Video của tôi').dispatch('click')
      await settle()
      const open = only(byTag(root, 'button').filter((entry) => entry.props['aria-label'] === 'Mở dự án Synthetic long video'), 'library project opener')
      open.dispatch('click')
      await settle()
    },
  }
}

test('startup waits for the outstanding system check before revealing the workspace', async (t) => {
  let finishCheck
  const checking = new Promise((resolve) => { finishCheck = resolve })
  const statuses = []
  const app = await mountStudio(t, syntheticJob(), {
    check: () => checking,
    appProps: { onStartupStatus: (status) => statuses.push(status) },
  })
  assert.deepEqual(app.calls.map((call) => call.action), ['check'])
  assert.deepEqual(statuses, ['checking'])
  finishCheck(true)
  await settle()
  assert.deepEqual(statuses, ['checking', 'complete'])
  assert.equal(byTag(app.root, 'main').some((element) => hasClass(element, 'board-workspace')), true)
})

test('startup reveals the setup page for missing dependencies or a failed check', async (t) => {
  for (const check of [async () => false, async () => { throw new Error('Kiểm tra không thành công') }]) {
    await t.test('show setup and its available next action', async (subtest) => {
      const statuses = []
      const app = await mountStudio(subtest, syntheticJob(), {
        check,
        appProps: { onStartupStatus: (status) => statuses.push(status) },
      })
      assert.deepEqual(statuses, ['checking', 'complete'])
      assert.equal(findAll(app.root, (element) => hasClass(element, 'setup-page')).length, 1)
      assert.equal(disabled(button(app.root, 'Kiểm tra lại')), false)
    })
  }
})

test('a new workspace exposes the five workflow columns in order and navigates without a side rail', async (t) => {
  const app = await mountStudio(t)
  assert.deepEqual(findAll(app.root, (entry) => entry.props['data-column']).map((entry) => content(byTag(entry, 'h2')[0])), expectedHeadings)
  assert.equal(byTag(app.root, 'aside').length, 0)
  const navigation = only(byTag(app.root, 'nav').filter((entry) => entry.props['aria-label'] === 'Khu vực làm việc'), 'top navigation')
  assert.deepEqual(byTag(navigation, 'button').map(content), ['Bàn làm việc', 'Video của tôi', 'Thiết lập', 'Cài đặt'])
  assert.equal(disabled(button(app.root, 'Chạy tự động')), true)
  assert.equal(byTag(app.root, 'textarea').length, 0)
  const columnNavigation = only(byTag(app.root, 'nav').filter((entry) => entry.props['aria-label'] === 'Chuyển tới công đoạn'), 'column navigator')
  await app.click(byTag(columnNavigation, 'button')[4])
  assert.equal(byTag(columnNavigation, 'button')[4].props['aria-current'], 'step')
  assert.deepEqual(app.scrolls, [{ column: 'result', cue: undefined, behavior: 'auto', block: 'nearest', inline: 'start' }])
  assert.equal(app.mediaQueries.length, 1)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs'])
})

test('opening a 2696-cue library project shows partial saved output and one shared selected editor per column', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  assert.deepEqual(findAll(app.root, (entry) => entry.props['data-column']).map((entry) => content(byTag(entry, 'h2')[0])), expectedHeadings)
  assert.equal(byTag(app.root, 'h1')[0].text, 'Synthetic long video')
  for (const name of ['source', 'translation', 'voice']) {
    assert.equal(rows(column(app.root, name)).length, 30, `${name} must paginate the long transcript`)
    assert.deepEqual(selectedIds(column(app.root, name)), ['cue-1'])
  }
  assert.equal(cueTextarea(column(app.root, 'source')).value, 'Source sentence 1')
  assert.equal(cueTextarea(column(app.root, 'translation')).value, '  Bản dịch 1 \n', 'Opening must retain verbatim saved model output')
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), false, 'Raw output whitespace must not invent an unsaved draft')
  assert.equal(byTag(column(app.root, 'voice'), 'textarea').length, 0)
  assert.equal(savedCount(column(app.root, 'source')), '2696')
  assert.equal(savedCount(column(app.root, 'voice')), '7')
  await app.input(search(column(app.root, 'source')), 'Source sentence 2696')
  assert.deepEqual(cueIds(column(app.root, 'source')), ['cue-2696'])
  await app.click(only(findAll(column(app.root, 'source'), (entry) => entry.props['data-cue-id'] === 'cue-2696'), 'last cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(column(app.root, name)), ['cue-2696'])
  assert.equal(cueTextarea(column(app.root, 'translation')).value, '')
  assert.match(content(column(app.root, 'voice')), /Chưa tạo giọng/)
  assert.equal(disabled(button(column(app.root, 'voice'), 'Tạo lại giọng')), true)
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 5390)
  assert.ok(app.scrolls.some((entry) => entry.cue === 'cue-2696'))
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'], 'Opening, searching and selecting must never alter partial results')
  assert.deepEqual(app.mediaRequests, ['fixture://source.mp4'])
  assert.equal(savedCount(column(app.root, 'translation')), '36', 'Saved empty output must remain distinct from a pending result')
})

test('translation review opens warning details and filters TTS requirements without triggering inference', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(column(app.root, 'translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'translation review dialog')
  const reviewIds = () => findAll(dialog, (entry) => entry.props['data-review-id']).map((entry) => entry.props['data-review-id'])
  assert.deepEqual(reviewIds(), ['cue-2', 'cue-3', 'cue-4', 'cue-5'])
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-filter'] === 'required'), 'speech filter'))
  assert.deepEqual(reviewIds(), ['cue-3', 'cue-5'])
  assert.match(content(dialog), /Ảnh hưởng đến tạo giọng/)
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-filter'] === 'all'), 'all reviews filter'))
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-2'), 'advisory cue'))
  await app.click(button(dialog, 'Đóng'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(column(app.root, name)), ['cue-2'])
  assert.equal(disabled(button(column(app.root, 'voice'), 'Tạo lại giọng')), false, 'An advisory alone cannot block speech')
  assert.equal(disabled(button(column(app.root, 'result'), 'Xuất lại video')), false, 'Review flags cannot block an aligned export')
  assert.match(content(column(app.root, 'result')), /Cảnh báo không chặn xuất video/)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'], 'Review filtering must not trigger automatic translation retries')
  await app.click(button(column(app.root, 'result'), 'Xuất lại video'))
  assert.deepEqual(app.calls.at(-1), { action: 'export', job_id: 'synthetic-2696', verify_packets: false })
  assert.equal(disabled(button(app.root, 'Tạm dừng để chỉnh sửa')), false)
})

test('editing and saving in the warning detail updates the board and retains the resolved cue detail', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(column(app.root, 'translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'translation review')
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-5'), 'empty translation cue'))
  const field = only(byTag(dialog, 'textarea'), 'review translation textarea')
  await app.input(field, 'Xin chào bạn.')
  assert.equal(disabled(button(dialog, 'Lưu đoạn')), false)
  await app.click(button(dialog, 'Lưu đoạn'))
  assert.match(content(dialog), /Đã lưu 1\/1 đoạn/)
  assert.match(content(dialog), /Không còn cảnh báo cho đoạn này/)
  assert.equal(field.value, 'Xin chào bạn.')
  await app.click(button(dialog, 'Đóng'))
  assert.equal(cueTextarea(column(app.root, 'translation')).value, 'Xin chào bạn.')
  assert.ok(button(column(app.root, 'translation'), 'Cần kiểm tra (3)'))
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job', 'edit_segment'])
})

test('the real review screen shows and clears loading for only the pending save action', async (t) => {
  let finish
  const gate = new Promise((resolve) => { finish = resolve })
  const app = await mountStudio(t, syntheticJob(), { beforeEdit: () => gate })
  await app.open()
  await app.click(button(column(app.root, 'translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'review')
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-5'), 'empty cue'))
  await app.input(only(byTag(dialog, 'textarea'), 'translation'), 'Xin chào bạn.')
  await app.click(button(dialog, 'Lưu đoạn'))
  const saving = button(dialog, 'Đang lưu bản dịch…')
  assert.equal(saving.props['aria-busy'], true)
  assert.equal(disabled(saving), true)
  assert.equal(findAll(saving, (entry) => hasClass(entry, 'loading-spinner')).length, 1)
  assert.equal(button(dialog, 'Lưu tất cả bản sửa (1)').props['aria-busy'], false)
  assert.equal(disabled(only(byTag(dialog, 'textarea'), 'translation')), true)
  assert.match(content(dialog), /Đang lưu bản dịch/)
  finish()
  await settle()
  assert.equal(button(dialog, 'Lưu đoạn').props['aria-busy'], false)
  assert.equal(disabled(only(byTag(dialog, 'textarea'), 'translation')), false)
  assert.match(content(dialog), /Đã lưu 1\/1 đoạn/)
  assert.equal(findAll(app.root, (entry) => entry.props['data-operation']).length, 0)
})

test('legacy null translation outputs remain pending on open and subsequent checkpoint updates', async (t) => {
  const fixture = syntheticJob()
  fixture.segments[36].translation = null
  const app = await mountStudio(t, fixture)
  await app.open()
  assert.equal(savedCount(column(app.root, 'translation')), '36')
  await app.input(search(column(app.root, 'source')), 'Source sentence 37')
  await app.click(only(findAll(column(app.root, 'source'), (entry) => entry.props['data-cue-id'] === 'cue-37'), 'legacy pending cue'))
  assert.equal(cueTextarea(column(app.root, 'translation')).value, '')
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), false)
  await app.emit({ type: 'project', data: fixture })
  assert.deepEqual(selectedIds(column(app.root, 'translation')), ['cue-37'])
  assert.equal(cueTextarea(column(app.root, 'translation')).value, '')
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'])
})

test('source and translation drafts survive review filtering and selection from all three cue columns', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.input(cueTextarea(column(app.root, 'source')), 'Unsaved source correction')
  await app.input(cueTextarea(column(app.root, 'translation')), 'Bản dịch chưa lưu')
  assert.match(content(app.root), /Có thay đổi chưa lưu/)
  await app.click(button(column(app.root, 'translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'translation review')
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-2'), 'review cue'))
  await app.click(button(dialog, 'Đóng'))
  await app.click(only(findAll(column(app.root, 'voice'), (entry) => entry.props['data-cue-id'] === 'cue-30'), 'voice cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(column(app.root, name)), ['cue-30'])
  await app.click(only(findAll(column(app.root, 'source'), (entry) => entry.props['data-cue-id'] === 'cue-1'), 'original cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(column(app.root, name)), ['cue-1'])
  assert.equal(cueTextarea(column(app.root, 'source')).value, 'Unsaved source correction')
  assert.equal(cueTextarea(column(app.root, 'translation')).value, 'Bản dịch chưa lưu')
  assert.equal(disabled(button(column(app.root, 'translation'), 'Lưu đoạn')), false)
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), true)
  assert.equal(disabled(button(column(app.root, 'result'), 'Xuất lại video')), true)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'])
})

test('running processing locks editing and project forms while safe pause remains available', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(app.root, 'Tiếp tục tự động'))
  await app.emit({ type: 'project', data: { ...syntheticJob(), status: 'running', stage: 'translate' } })
  await app.emit({ type: 'progress', stage: 'translate', progress: 35, message: 'Saving a synthetic translation batch' })
  for (const name of ['source', 'translation']) {
    for (const field of findAll(column(app.root, name), (entry) => entry.tag === 'textarea' || entry.tag === 'input' && entry.props.type === 'number')) {
      assert.equal(disabled(field), true, `${name} text and timing edits must lock while processing`)
    }
  }
  for (const name of ['video', 'result']) {
    for (const field of findAll(column(app.root, name), (entry) => ['input', 'select', 'textarea'].includes(entry.tag))) {
      assert.equal(disabled(field), true, `${name} ${field.tag} must lock through itself or its fieldset`)
    }
  }
  const modeControls = only(findAll(app.root, (entry) => hasClass(entry, 'mode-controls')), 'processing mode controls')
  assert.equal(byTag(modeControls, 'select').length, 2)
  assert.ok(byTag(modeControls, 'select').every(disabled), 'Mode and stop-after must lock while processing')
  assert.equal(disabled(button(column(app.root, 'voice'), 'Tạo lại giọng')), true)
  assert.equal(disabled(button(column(app.root, 'result'), 'Xuất lại video')), true)
  const pause = button(app.root, 'Tạm dừng để chỉnh sửa')
  assert.equal(disabled(pause), false)
  await app.click(pause)
  assert.deepEqual(app.calls.at(-1), { action: 'pause' })
  assert.equal(disabled(button(app.root, 'Đang lưu để tạm dừng…')), true)
  assert.match(content(app.root), /chờ nhóm hoặc đoạn hiện tại hoàn tất và lưu/)
})

test('source translation and voice columns follow the same live cue and share pause and resume without selecting or seeking', async (t) => {
  const fixture = syntheticJob()
  const app = await mountStudio(t, fixture)
  await app.open()
  await app.click(button(app.root, 'Tiếp tục tự động'))
  const checkpoint = structuredClone(fixture)
  checkpoint.status = 'running'
  checkpoint.stage = 'translate'
  checkpoint.segments[63].translation = ''
  checkpoint.segments[63].translation_error = 'Saved empty model result'
  await app.emit({ type: 'project', data: checkpoint })
  await app.emit({ type: 'progress', stage: 'translate', progress: 42, message: 'Live batch', segment_id: 'cue-64' })
  let translation = column(app.root, 'translation')
  assert.equal(cueIds(translation)[0], 'cue-61')
  assert.equal(findAll(translation, (entry) => entry.props['data-followed'] === true)[0]?.props.value, 64)
  for (const name of ['source', 'translation', 'voice']) {
    const current = column(app.root, name)
    assert.equal(cueIds(current)[0], 'cue-61')
    assert.equal(findAll(current, (entry) => entry.props['data-followed'] === true)[0]?.props.value, 64)
    assert.equal(button(current, 'Theo dõi mới nhất').props['aria-pressed'], true)
    assert.deepEqual(selectedIds(current), [], 'The originally selected first cue must remain selected off-page')
  }
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 0)
  assert.deepEqual(app.scrolls.filter((entry) => entry.kind === 'vertical-follow').map((entry) => entry.column), ['source', 'translation', 'voice'])
  await app.emit({ type: 'progress', stage: 'translate', progress: 50, message: 'Translation complete' })
  assert.equal(cueIds(column(app.root, 'translation'))[0], 'cue-61', 'The final aggregate event must not jump to cached rows')
  assert.equal(findAll(column(app.root, 'translation'), (entry) => entry.props['data-followed'] === true)[0]?.props.value, 64)
  assert.equal(app.scrolls.filter((entry) => entry.kind === 'vertical-follow').length, 3)

  await app.click(button(translation, 'Theo dõi mới nhất'))
  await app.emit({ type: 'progress', stage: 'translate', progress: 44, message: 'Next batch', segment_id: 'cue-95' })
  for (const name of ['source', 'translation', 'voice']) {
    assert.equal(cueIds(column(app.root, name))[0], 'cue-61', 'Turning off follow holds every visible page')
    assert.equal(button(column(app.root, name), 'Theo dõi mới nhất').props['aria-pressed'], false)
  }
  await app.click(button(column(app.root, 'source'), 'Theo dõi mới nhất'))
  for (const name of ['source', 'translation', 'voice']) assert.equal(cueIds(column(app.root, name))[0], 'cue-91')

  checkpoint.stage = 'synthesize'
  checkpoint.segments[99].audio_path = 'fixture://cached-cue-100.wav'
  await app.emit({ type: 'project', data: checkpoint })
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 54, message: 'Voice ready', segment_id: 'cue-100' })
  for (const name of ['source', 'translation', 'voice']) {
    assert.equal(cueIds(column(app.root, name))[0], 'cue-91')
    assert.equal(findAll(column(app.root, name), (entry) => entry.props['data-followed'] === true)[0]?.props.value, 100)
  }
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 81, message: 'Final voice', segment_id: 'cue-2696' })
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 81, message: 'Voice complete' })
  for (const name of ['source', 'translation', 'voice']) {
    assert.equal(cueIds(column(app.root, name))[0], 'cue-2671')
    assert.equal(cueIds(column(app.root, name)).at(-1), 'cue-2696')
    assert.equal(findAll(column(app.root, name), (entry) => entry.props['data-followed'] === true)[0]?.props.value, 2696)
  }
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 0)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job', 'run'])
})

test('manual inspection pauses all synchronized columns and resuming clears sibling filters without another pause', async (t) => {
  const fixture = syntheticJob()
  const app = await mountStudio(t, fixture)
  await app.open()
  await app.click(button(app.root, 'Tiếp tục tự động'))
  await app.emit({ type: 'progress', stage: 'translate', progress: 44, message: 'Latest batch', segment_id: 'cue-95' })
  const names = ['source', 'translation', 'voice']
  await app.input(search(column(app.root, 'source')), 'Source sentence 2')
  await app.click(button(column(app.root, 'voice'), 'Cần kiểm tra (4)'))
  for (const name of names) assert.equal(button(column(app.root, name), 'Theo dõi mới nhất').props['aria-pressed'], false)
  const pages = names.map((name) => cueIds(column(app.root, name)))
  await app.emit({ type: 'project', data: { ...fixture, status: 'running' } })
  await app.emit({ type: 'progress', stage: 'translate', progress: 46, message: 'Saved next batch', segment_id: 'cue-100' })
  assert.deepEqual(names.map((name) => cueIds(column(app.root, name))), pages)

  await app.click(button(column(app.root, 'voice'), 'Theo dõi mới nhất'))
  for (const name of names) {
    const current = column(app.root, name)
    assert.equal(button(current, 'Theo dõi mới nhất').props['aria-pressed'], true)
    assert.equal(cueIds(current)[0], 'cue-91')
    assert.equal(search(current).value, '')
    assert.equal(findAll(current, (entry) => entry.props['data-followed'] === true)[0]?.props.value, 100)
  }
  assert.equal(button(column(app.root, 'voice'), 'Cần kiểm tra (4)').props['aria-pressed'], false)
  await app.click(button(column(app.root, 'source'), 'Trước'))
  for (const name of names) assert.equal(button(column(app.root, name), 'Theo dõi mới nhất').props['aria-pressed'], false)
  const selected = only(findAll(column(app.root, 'source'), (entry) => entry.props['data-cue-id'] === 'cue-62'), 'manually selected cue')
  await app.click(selected)
  for (const name of names) assert.deepEqual(selectedIds(column(app.root, name)), ['cue-62'])
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 122)
  await app.emit({ type: 'progress', stage: 'translate', progress: 48, message: 'Another batch', segment_id: 'cue-150' })
  for (const name of names) assert.equal(cueIds(column(app.root, name))[0], 'cue-61')
  await app.click(button(column(app.root, 'translation'), 'Theo dõi mới nhất'))
  for (const name of names) assert.equal(cueIds(column(app.root, name))[0], 'cue-121')
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 122, 'Automatic following must keep the manually chosen video position')
})
