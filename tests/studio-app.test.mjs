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
const stepIds = ['video', 'source', 'translation', 'voice', 'result']
const stepNavigation = (element) => only(byTag(element, 'nav').filter((entry) => entry.props['aria-label'] === 'Chuyển tới công đoạn'), 'step navigation')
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
      if (action === 'create_project' && control.beforeCreate) {
        await control.beforeCreate(args)
        return structuredClone(fixture)
      }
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
      if (['repair_translations', 'propose_text_profile', 'update_project', 'confirm_manual_take', 'resolve_warnings', 'restore_warning_resolution'].includes(action)) {
        assert.equal(args.job_id, fixture.id)
        await control.beforeTextAction?.(action, args, fixture)
        if (action === 'update_project') fixture.options = { ...fixture.options, ...args.options }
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
      showModal() { this.open = true },
      close() { this.open = false },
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
        assert.ok(hasClass(this, 'cue-list-viewport'), 'Automatic following must scroll only the cue list')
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
        if (hasClass(this, 'cue-list-viewport')) return { left: 0, top: 0, bottom: 300 }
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
    async step(name) { byTag(stepNavigation(root), 'button')[stepIds.indexOf(name)].dispatch('click'); await settle(); return column(root, name) },
    async click(element) { element.dispatch('click'); await settle() },
    async input(element, value) { element.value = value; element.dispatch('input'); await settle() },
    async emit(payload) { listeners.get('engine-event')({ payload: structuredClone(payload) }); await settle() },
    async dropVideo(payload) { listeners.get('video-dropped')({ payload }); await settle() },
    async open() {
      button(root, 'Video của tôi').dispatch('click')
      await settle()
      const open = only(byTag(root, 'button').filter((entry) => entry.props['aria-label'] === 'Mở dự án Synthetic long video'), 'library project opener')
      open.dispatch('click')
      await settle()
    },
  }
}

test('video import announces subtitle detection and removal until the project opens', async (t) => {
  const fixture = syntheticJob()
  const { promise, resolve } = Promise.withResolvers()
  const app = await mountStudio(t, fixture, { beforeCreate: () => promise })
  const status = () => findAll(app.root, (entry) => entry.props['data-operation'] === 'inspect-video')
  await app.dropVideo(fixture.source)
  assert.ok(app.calls.some((call) => call.action === 'create_project' && call.prepare_subtitles))
  for (const message of ['Đang dò phụ đề trên video gốc…', 'Đang xóa phụ đề gốc…']) {
    await app.emit({ type: 'progress', stage: 'source_subtitles', progress: 0, message })
    const feedback = only(status(), 'video import status')
    assert.equal(feedback.props.role, 'status')
    assert.equal(content(feedback).trim(), message)
    const viewportStatus = only(findAll(column(app.root, 'video'), (entry) => hasClass(entry, 'source-loading')), 'source viewport status')
    assert.match(content(viewportStatus), new RegExp(message))
    assert.match(content(viewportStatus), /Thời gian chờ/)
  }
  resolve()
  await settle()
  assert.equal(status().length, 0)
})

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

test('the horizontal navigation opens exactly one of five available workflow steps', async (t) => {
  const app = await mountStudio(t)
  assert.equal(byTag(app.root, 'aside').length, 0)
  const navigation = only(byTag(app.root, 'nav').filter((entry) => entry.props['aria-label'] === 'Khu vực làm việc'), 'top navigation')
  assert.deepEqual(byTag(navigation, 'button').map(content), ['Bàn làm việc', 'Video của tôi', 'Thiết lập', 'Cài đặt'])
  assert.equal(disabled(button(app.root, 'Chạy tự động')), true)
  assert.equal(byTag(app.root, 'textarea').length, 0)
  assert.equal(content(byTag(column(app.root, 'video'), 'h2')[0]), 'Video gốc')
  for (const [index, name] of stepIds.entries()) {
    const active = await app.step(name)
    assert.equal(content(byTag(active, 'h2')[0]), expectedHeadings[index])
    assert.deepEqual(findAll(app.root, (entry) => entry.props['data-column']), [active])
    assert.equal(byTag(stepNavigation(app.root), 'button')[index].props['aria-current'], 'step')
  }
  assert.deepEqual(app.scrolls, [], 'Selecting a step must not scroll a horizontal board')
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs'])
})

test('saved backend checks drive the clean counts and affected rows independently of translation drafts', async (t) => {
  const fixture = syntheticJob()
  const cue = fixture.segments[0]
  cue.speech_quality = {
    version: 1, key: 'fixture', option_key: 'fixture-options', source: cue.text, translation: cue.translation, pronunciations: '',
    source_language: 'en', target_language: 'vi', spoken_text: 'Bản lời đọc một.', status: 'blocked',
    blockers: [{ code: 'tts_dropped_text', message: 'Bộ tạo giọng đã bỏ phần lời.' }], warnings: [], normalizer_checked: true,
  }
  fixture.text_quality_summary = { processed: 36, ready: 33, blocked: 3, review: 2 }
  const app = await mountStudio(t, fixture)
  await app.open()
  let translation = column(app.root, 'translation')
  assert.match(content(translation), /33 đủ điều kiện tạo giọng/)
  assert.match(content(translation), /3 cần sửa/)
  assert.match(content(translation), /2 cần rà soát/)
  assert.match(content(translation), /Bộ tạo giọng đã bỏ phần lời/)
  assert.match(content(translation), /Bản lời đọc một\./)
  await app.input(cueTextarea(translation), 'Sửa bản dịch.')
  translation = column(app.root, 'translation')
  assert.doesNotMatch(content(translation), /Bản lời đọc một\./)
  assert.match(content(translation), /Chờ kiểm tra bản sửa/)
})

test('repair requests only chosen automatic rows and keeps drafts and choices after a failed request', async (t) => {
  const fixture = syntheticJob()
  fixture.segments[4].translation_manual = true
  let release
  const pendingRepair = new Promise((resolve) => { release = resolve })
  const app = await mountStudio(t, fixture, { async beforeTextAction(action) {
    assert.equal(action, 'repair_translations')
    await pendingRepair
    throw new Error('Model mất kết nối')
  } })
  await app.open()
  const translation = column(app.root, 'translation')
  await app.input(cueTextarea(translation), 'Giữ bản nháp đầu tiên.')
  await app.click(byTag(translation, 'button').find((entry) => content(entry).includes('Cần kiểm tra (')))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'review dialog')
  const reviewRow = (id) => only(findAll(dialog, (entry) => entry.props['data-review-id'] === id), `review row ${id}`)
  await app.click(reviewRow('cue-5'))
  assert.equal(byTag(dialog, 'button').some((entry) => content(entry).includes('Chọn đoạn để sửa')), false)
  await app.click(reviewRow('cue-3'))
  await app.click(button(dialog, 'Chọn đoạn để sửa'))
  await app.click(button(dialog, 'Sửa các đoạn đã chọn (1)'))
  assert.deepEqual(app.calls.filter((call) => call.action === 'repair_translations'), [{ action: 'repair_translations', job_id: fixture.id, segment_ids: ['cue-3'] }])
  assert.equal(button(dialog, 'Đang sửa các đoạn lỗi…').props['aria-busy'], true)
  release()
  await settle()
  assert.match(content(dialog), /Model mất kết nối/)
  assert.equal(disabled(button(dialog, 'Sửa các đoạn đã chọn (1)')), false)
  await app.click(reviewRow('cue-1'))
  assert.equal(cueTextarea(dialog).value, 'Giữ bản nháp đầu tiên.')
})

test('profile proposals require confirmation and save edited terms through project options', async (t) => {
  const fixture = syntheticJob()
  let release
  const pendingProposal = new Promise((resolve) => { release = resolve })
  const app = await mountStudio(t, fixture, { async beforeTextAction(action, _args, job) {
    if (action !== 'propose_text_profile') return
    await pendingProposal
    job.text_profile_proposal = { key: 'fixture-profile', completed: 2, total: 2, profile: { version: 1, topic: 'Chủ đề gợi ý', terms: [
      { source: 'Source', translation: 'Tên gợi ý', spoken: 'Tên gợi ý', source_ids: ['cue-1'], status: 'proposed' },
    ] } }
  } })
  await app.open()
  let video = await app.step('video')
  await app.click(button(video, 'Gợi ý hồ sơ từ lời gốc'))
  assert.equal(button(video, 'Đang tìm gợi ý từ lời gốc…').props['aria-busy'], true)
  release()
  await settle()
  assert.match(content(video), /2\/2/)
  assert.match(content(video), /Tên gợi ý/)
  assert.equal(app.calls.some((call) => call.action === 'update_project'), false)
  await app.click(button(video, 'Dùng thuật ngữ này'))
  const spoken = only(byTag(video, 'input').filter((entry) => entry.props['aria-label'] === 'Cách đọc của Source'), 'spoken term input')
  await app.input(spoken, 'Tên đã chỉnh')
  await app.step('translation')
  video = await app.step('video')
  await app.click(button(video, 'Lưu tùy chọn'))
  const saved = app.calls.find((call) => call.action === 'update_project')
  assert.ok(saved, content(app.root).slice(0, 1000))
  assert.deepEqual(saved.options.text_profile, { version: 1, topic: '', terms: [
    { source: 'Source', translation: 'Tên gợi ý', spoken: 'Tên đã chỉnh', source_ids: ['cue-1'], status: 'confirmed' },
  ] })
})

test('repair resume keeps the original selection after a checkpoint clears earlier blockers', async (t) => {
  const fixture = syntheticJob()
  fixture.translation_repair = { key: 'repair-checkpoint', ids: ['cue-1', 'cue-3'], completed_ids: ['cue-1'], done: false }
  const app = await mountStudio(t, fixture, { beforeTextAction(action, _args, job) {
    assert.equal(action, 'repair_translations')
    job.translation_repair.done = true
  } })
  await app.open()
  await app.click(button(column(app.root, 'translation'), 'Tiếp tục sửa các đoạn lỗi (1/2)'))
  assert.deepEqual(app.calls.filter((call) => call.action === 'repair_translations'), [{ action: 'repair_translations', job_id: fixture.id, segment_ids: ['cue-1', 'cue-3'] }])
})

test('source review exposes both saved ASR boundary texts and their absolute time ranges', async (t) => {
  const fixture = syntheticJob()
  fixture.segments = [{ ...fixture.segments[0], text: '左に進む。', start: 119.2, end: 120.6,
    asr_metadata: { boundary_alternatives: [{ chunk: 1, text: '右に進む。', start: 119.4, end: 120.8 }] } }]
  const app = await mountStudio(t, fixture)
  await app.open()
  const source = await app.step('source')
  await app.input(cueTextarea(source), 'Giữ bản nháp nguồn.')
  const evidence = only(findAll(source, (entry) => entry.props['aria-label'] === 'Đối chiếu ranh giới nhận dạng'), 'ASR boundary evidence')
  assert.match(content(evidence), /01:59\.200–02:00\.600.*左に進む。/s)
  assert.match(content(evidence), /01:59\.400–02:00\.800.*右に進む。/s)
  assert.equal(cueTextarea(source).value, 'Giữ bản nháp nguồn.')
  assert.equal(app.calls.some((call) => call.action === 'edit_source_segment'), false)
})

test('profile bulk selection preserves confirmed terms, skips conflicts and estimates the affected cues', async (t) => {
  const fixture = syntheticJob()
  fixture.segments = fixture.segments.slice(0, 5)
  fixture.segments[0].text = 'Render the title.'
  fixture.segments[1].text = 'Render the image.'
  fixture.segments[1].translation_manual = true
  fixture.segments[2].text = 'Check the rendering.'
  fixture.segments[3].text = 'Apply color.'
  fixture.segments[4].text = 'Open canvas.'
  const term = (source, translation, source_ids, status = 'proposed') => ({ source, translation, spoken: '', source_ids, status })
  fixture.options.text_profile = { version: 1, topic: '', terms: [term('color', 'màu', ['cue-4'], 'confirmed')] }
  fixture.text_profile_proposal = { key: 'profile', completed: 1, total: 1, profile: { version: 1, topic: '',
    terms: [term('Render', 'Kết xuất', ['cue-1']), term('color', 'màu sắc', ['cue-4'])],
    conflicts: [{ source: 'canvas', alternatives: [term('canvas', 'khung vẽ', ['cue-5']), term('canvas', 'vải bố', ['cue-5'])] }],
  } }
  const app = await mountStudio(t, fixture)
  await app.open()
  const video = await app.step('video')
  await app.click(button(video, 'Dùng các thuật ngữ không xung đột (1)'))
  const impact = only(findAll(video, (entry) => entry.props['aria-label'] === 'Xem trước các đoạn bị ảnh hưởng'), 'profile impact preview')
  assert.match(content(impact), /1 đoạn có thể cần cập nhật/)
  assert.match(content(impact), /Đoạn 1/)
  assert.doesNotMatch(content(impact), /Đoạn (2|3|4|5)/)
  await app.click(button(video, 'Lưu tùy chọn'))
  const saved = app.calls.find((call) => call.action === 'update_project')
  assert.deepEqual(saved.options.text_profile.terms.map(({ source, translation, status }) => [source, translation, status]), [
    ['Render', 'Kết xuất', 'confirmed'], ['color', 'màu', 'confirmed'],
  ])
})

test('profile proposal shows the request limit and blocks accepting stale draft evidence', async (t) => {
  const fixture = syntheticJob()
  fixture.text_profile_proposal = { key: 'profile', completed: 1, total: 2, profile: { version: 1, topic: 'Chủ đề cũ', terms: [
    { source: 'Source', translation: 'Lời gốc', spoken: '', source_ids: ['cue-1'], status: 'proposed' },
  ] } }
  const app = await mountStudio(t, fixture)
  await app.open()
  let video = await app.step('video')
  assert.match(content(video), /1 yêu cầu còn lại/)
  const source = await app.step('source')
  await app.input(cueTextarea(source), 'Nội dung nguồn đã thay đổi.')
  video = await app.step('video')
  assert.equal(disabled(button(video, 'Dùng thuật ngữ này')), true)
  assert.equal(disabled(button(video, 'Dùng chủ đề này')), true)
  assert.equal(disabled(button(video, 'Gợi ý hồ sơ từ lời gốc')), true)
  assert.equal(app.calls.some((call) => ['update_project', 'propose_text_profile'].includes(call.action)), false)
})

test('an archived manual take can be heard and reconfirmed while automatic speech remains blocked', async (t) => {
  const fixture = syntheticJob()
  const cue = fixture.segments[0]
  const archivedPath = 'fixture://manual-original.wav'
  cue.audio_path = null
  cue.manual_takes = [{ audio_path: archivedPath, audio_key: 'manual-original', translation: 'Bản dịch trước.' }]
  cue.manual_take_needs_confirmation = true
  cue.speech_quality = {
    version: 1, key: 'fixture', source: cue.text, translation: cue.translation, pronunciations: '',
    spoken_text: 'Lời tự động', status: 'blocked', blockers: [{ code: 'tts_dropped_text', message: 'Bộ tạo giọng làm mất lời.' }], warnings: [],
  }
  let release
  const confirming = new Promise((resolve) => { release = resolve })
  const app = await mountStudio(t, fixture, { async beforeTextAction(action, _args, project) {
    assert.equal(action, 'confirm_manual_take')
    await confirming
    Object.assign(project.segments[0], { audio_manual: true, audio_path: archivedPath, manual_take_needs_confirmation: false })
  } })
  await app.open()
  let voice = await app.step('voice')
  await app.click(button(voice, 'Nghe bản thu'))
  assert.ok(app.mediaRequests.includes(archivedPath))
  let translation = await app.step('translation')
  await app.input(cueTextarea(translation), 'Bản sửa đang làm.')
  voice = await app.step('voice')
  assert.equal(disabled(button(voice, 'Xác nhận lại bản thu')), true)
  translation = await app.step('translation')
  await app.input(cueTextarea(translation), cue.translation)
  voice = await app.step('voice')
  await app.click(button(voice, 'Xác nhận lại bản thu'))
  assert.deepEqual(app.calls.find((call) => call.action === 'confirm_manual_take'), { action: 'confirm_manual_take', job_id: fixture.id, segment_id: 'cue-1', audio_path: archivedPath })
  assert.equal(button(voice, 'Đang xác nhận bản thu…').props['aria-busy'], true)
  release()
  await settle()
  assert.match(content(voice), /Bản thu đã xác nhận/)
  assert.match(content(voice), /Cần sửa để tạo giọng/)
  assert.equal(disabled(button(voice, 'Tạo lại giọng')), true)
})

test('opening a 2696-cue library project shows partial saved output and keeps the selected cue across steps', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  assert.deepEqual(findAll(app.root, (entry) => entry.props['data-column']).map((entry) => content(byTag(entry, 'h2')[0])), ['Bản dịch'])
  assert.equal(byTag(app.root, 'h1')[0].text, 'Synthetic long video')
  for (const name of ['source', 'translation', 'voice']) {
    assert.equal(rows(await app.step(name)).length, 30, `${name} must paginate the long transcript`)
    assert.deepEqual(selectedIds(await app.step(name)), ['cue-1'])
  }
  assert.equal(cueTextarea(await app.step('source')).value, 'Source sentence 1')
  assert.equal(cueTextarea(await app.step('translation')).value, '  Bản dịch 1 \n', 'Opening must retain verbatim saved model output')
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), false, 'Raw output whitespace must not invent an unsaved draft')
  assert.equal(byTag(await app.step('voice'), 'textarea').length, 0)
  assert.equal(savedCount(await app.step('source')), '2696')
  assert.equal(savedCount(await app.step('voice')), '7')
  await app.input(search(await app.step('source')), 'Source sentence 2696')
  assert.deepEqual(cueIds(await app.step('source')), ['cue-2696'])
  await app.click(only(findAll(await app.step('source'), (entry) => entry.props['data-cue-id'] === 'cue-2696'), 'last cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(await app.step(name)), ['cue-2696'])
  assert.equal(cueTextarea(await app.step('translation')).value, '')
  assert.match(content(await app.step('voice')), /Chưa tạo giọng/)
  assert.equal(disabled(button(await app.step('voice'), 'Tạo lại giọng')), true)
  assert.equal(only(byTag(await app.step('video'), 'video'), 'source player').currentTime, 5390)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'], 'Opening, searching and selecting must never alter partial results')
  assert.deepEqual(app.mediaRequests, ['fixture://source.mp4'])
  assert.equal(savedCount(await app.step('translation')), '36', 'Saved empty output must remain distinct from a pending result')
})

test('translation review opens warning details and filters TTS requirements without triggering inference', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(await app.step('translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'translation review dialog')
  const reviewIds = () => findAll(dialog, (entry) => entry.props['data-review-id']).map((entry) => entry.props['data-review-id'])
  assert.deepEqual(reviewIds(), ['cue-2', 'cue-3', 'cue-4', 'cue-5'])
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-filter'] === 'required'), 'speech filter'))
  assert.deepEqual(reviewIds(), ['cue-3', 'cue-5'])
  assert.match(content(dialog), /Ảnh hưởng đến tạo giọng/)
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-filter'] === 'all'), 'all reviews filter'))
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-2'), 'advisory cue'))
  await app.click(button(dialog, 'Đóng'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(await app.step(name)), ['cue-2'])
  assert.equal(disabled(button(await app.step('voice'), 'Tạo lại giọng')), false, 'An advisory alone cannot block speech')
  assert.equal(disabled(button(await app.step('result'), 'Xuất lại video')), false, 'Review flags cannot block an aligned export')
  assert.match(content(await app.step('result')), /Cảnh báo không chặn xuất video/)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'], 'Review filtering must not trigger automatic translation retries')
  await app.click(button(await app.step('result'), 'Xuất lại video'))
  assert.deepEqual(app.calls.at(-1), { action: 'export', job_id: 'synthetic-2696', verify_packets: false })
  assert.equal(disabled(button(app.root, 'Tạm dừng để chỉnh sửa')), false)
})

test('automatic warning handling can be chosen before voice creation without invoking a stage directly', async (t) => {
  const fixture = syntheticJob()
  fixture.options.fit_speech_to_cues = true
  fixture.segments = [{ ...fixture.segments[0], audio_path: null }]
  fixture.stages.translate.status = 'ready'
  fixture.stages.synthesize.status = 'pending'
  const app = await mountStudio(t, fixture)
  await app.open()
  const voice = await app.step('voice')
  const checkbox = only(byTag(voice, 'input').filter((entry) => entry.props['aria-describedby'] === 'warning-processing-note'), 'automatic warning choice')
  assert.equal(checkbox.props.checked, true)
  assert.ok(descendants(voice).indexOf(checkbox) < descendants(voice).indexOf(button(voice, 'Tạo giọng đọc')))
  assert.equal(disabled(button(voice, 'Tạo giọng đọc')), false)
  assert.match(content(voice), /Xử lý tự động cảnh báo/)
  checkbox.checked = false; checkbox.dispatch('change'); await settle()
  assert.equal(checkbox.props.checked, false)
  checkbox.checked = true; checkbox.dispatch('change'); await settle()
  assert.equal(checkbox.props.checked, true)
  assert.deepEqual(app.calls.filter((call) => call.action === 'update_project').map((call) => call.options), [
    { auto_resolve_warnings: false, fit_speech_to_cues: false }, { auto_resolve_warnings: true, fit_speech_to_cues: true },
  ])
  assert.equal(app.calls.filter((call) => call.action === 'resolve_warnings').length, 1)
  assert.equal(app.calls.some((call) => ['run', 'run_stage', 'regenerate_segment'].includes(call.action)), false)
  const result = await app.step('result')
  assert.equal(byTag(result, 'input').some((entry) => entry.props['aria-describedby'] === 'warning-processing-note'), false)
})

test('warning outcomes retain unresolved reasons and undo selects a recorded run without rerunning models', async (t) => {
  const fixture = syntheticJob()
  fixture.options.auto_resolve_warnings = true
  fixture.warning_resolution = { version: 'warning-resolution-v1', id: 'latest', state: 'needs_review', phase: 'complete', created: 2,
    summary: { total: 3, fixed: 1, remaining: 2, attempted: 3, blocked: 1 }, items: [
      { segment_id: 'cue-1', code: 'numbers', status: 'unresolved', reason: 'Còn khác số liệu nguồn.' },
      { segment_id: 'cue-2', code: 'foreign_language', status: 'fixed', reason: 'Đã dịch lại và kiểm tra.' },
      { segment_id: 'cue-3', code: 'source_asr', status: 'unresolved', reason: 'Nhận dạng lại vẫn chưa chắc chắn.' },
    ] }
  fixture.warning_resolution_history = [{ id: 'before', state: 'completed', created: 1 }, { id: 'latest', state: 'needs_review', created: 2 }]
  const app = await mountStudio(t, fixture, { beforeTextAction(action, args, current) {
    if (action === 'restore_warning_resolution') {
      assert.equal(args.resolution_id, 'latest')
      current.warning_resolution.state = 'restored'
      current.warning_resolution_history.at(-1).restored = true
    }
  } })
  await app.open()
  const voice = await app.step('voice')
  assert.match(content(voice), /Đã sửa: 1.*Còn lại: 2/)
  assert.match(content(voice), /Còn khác số liệu nguồn/)
  assert.doesNotMatch(content(voice), /Đã xử lý hết/)
  await app.click(button(voice, 'Hoàn tác đợt xử lý'))
  assert.deepEqual(app.calls.filter((call) => call.action === 'restore_warning_resolution'), [{ action: 'restore_warning_resolution', job_id: fixture.id, resolution_id: 'latest' }])
  assert.equal(app.calls.some((call) => ['run', 'run_stage', 'resolve_warnings'].includes(call.action)), false)
})

test('large warning reports render a bounded page and retain the remaining items on navigation', async (t) => {
  const fixture = syntheticJob()
  fixture.warning_resolution = { version: 1, id: 'large', state: 'needs_review', phase: 'complete', created: 1,
    summary: { total: 123, fixed: 0, remaining: 123, attempted: 123, blocked: 0 },
    items: Array.from({ length: 123 }, (_, index) => ({ segment_id: `cue-${index + 1}`, code: 'source_asr', status: 'unresolved', reason: `Cần kiểm tra mục ${index + 1}.` })),
  }
  const app = await mountStudio(t, fixture)
  await app.open(); await app.step('voice')
  const card = only(findAll(app.root, (entry) => entry.props['aria-label'] === 'Kết quả xử lý cảnh báo'), 'warning result card')
  assert.equal(findAll(card, (entry) => entry.props['data-warning-result']).length, 50)
  assert.match(content(card), /Cần kiểm tra mục 1\./)
  assert.doesNotMatch(content(card), /Cần kiểm tra mục 51\./)
  await app.click(button(card, 'Trang sau'))
  assert.equal(findAll(card, (entry) => entry.props['data-warning-result']).length, 50)
  assert.match(content(card), /Cần kiểm tra mục 51\./)
  await app.click(button(card, 'Trang sau'))
  assert.equal(findAll(card, (entry) => entry.props['data-warning-result']).length, 23)
  assert.match(content(card), /Cần kiểm tra mục 123\./)
  assert.equal(disabled(button(card, 'Trang sau')), true)
})

test('measured timing review opens from its compact summary and only errors block publishing', async (t) => {
  const fixture = syntheticJob()
  fixture.segments = fixture.segments.slice(0, 2).map((cue, index) => ({ ...cue, translation: 'Bản dịch đã lưu.', translation_needs_review: false,
    timing_quality: { status: index ? 'blocked' : 'adjusted', findings: [{ code: index ? 'timing_overflow' : 'timing_speed_adjusted', severity: index ? 'error' : 'info', phase: 'measured', blocks: index ? ['align', 'mux'] : [], segment_ids: [cue.id], key: cue.id, message: index ? 'Lời đọc chưa vừa khung.' : 'Đã tăng tốc vừa khung.', action: 'Nghe và đối chiếu.', metrics: {} }], metrics: {} },
    duration_warning: 'Old estimate', warning: 'Old alignment',
  }))
  fixture.timing_quality_summary = { total: 2, measured: 2, ready: 1, adjusted: 1, blocked: 1, review: 0, pending: 0 }
  fixture.status = 'paused'; fixture.pause_reason = 'timing_review_required'; fixture.error = null
  fixture.stages.synthesize = { status: 'ready' }; fixture.stages.translate = { status: 'ready' }; fixture.stages.align = { status: 'paused', reason: 'timing_review_required' }
  const app = await mountStudio(t, fixture)
  await app.open()
  const result = await app.step('result')
  assert.match(content(result), /Có phương án tự căn: 1 đoạn · Cần xử lý: 1/)
  assert.equal(disabled(button(result, 'Xuất lại video')), true)
  assert.equal(findAll(app.root, (entry) => hasClass(entry, 'notice') && hasClass(entry, 'error')).length, 0)
  await app.click(button(result, 'Xem đoạn cần xử lý'))
  let dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'timing review')
  assert.deepEqual(findAll(dialog, (entry) => entry.props['data-timing-id']).map((entry) => entry.props['data-timing-id']), ['cue-2'])
  await app.click(button(dialog, 'Nghe đủ câu'))
  assert.ok(app.mediaRequests.includes('fixture://cue-2.wav'))
  assert.equal(byTag(dialog, 'audio').at(-1).props.src, 'media:fixture://cue-2.wav')
  await app.click(button(dialog, 'Đóng'))
  assert.equal(disabled(button(await app.step('voice'), 'Tạo lại toàn bộ giọng')), false)
  await app.step('result')
  await app.click(button(column(app.root, 'result'), 'Chi tiết điều chỉnh'))
  dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'timing details')
  assert.deepEqual(findAll(dialog, (entry) => entry.props['data-timing-id']).map((entry) => entry.props['data-timing-id']), ['cue-1'])
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'])
})

test('editing and saving in the warning detail updates the board and retains the resolved cue detail', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(await app.step('translation'), 'Cần kiểm tra (4)'))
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
  assert.equal(cueTextarea(await app.step('translation')).value, 'Xin chào bạn.')
  assert.ok(button(await app.step('translation'), 'Cần kiểm tra (3)'))
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job', 'edit_segment'])
})

test('the real review screen shows and clears loading for only the pending save action', async (t) => {
  let finish
  const gate = new Promise((resolve) => { finish = resolve })
  const app = await mountStudio(t, syntheticJob(), { beforeEdit: () => gate })
  await app.open()
  await app.click(button(await app.step('translation'), 'Cần kiểm tra (4)'))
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
  assert.equal(savedCount(await app.step('translation')), '36')
  await app.input(search(await app.step('source')), 'Source sentence 37')
  await app.click(only(findAll(await app.step('source'), (entry) => entry.props['data-cue-id'] === 'cue-37'), 'legacy pending cue'))
  assert.equal(cueTextarea(await app.step('translation')).value, '')
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), false)
  await app.emit({ type: 'project', data: fixture })
  assert.deepEqual(selectedIds(await app.step('translation')), ['cue-37'])
  assert.equal(cueTextarea(await app.step('translation')).value, '')
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'])
})

test('source and translation drafts survive review filtering and selection from all three cue columns', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.input(cueTextarea(await app.step('source')), 'Unsaved source correction')
  await app.input(cueTextarea(await app.step('translation')), 'Bản dịch chưa lưu')
  assert.match(content(app.root), /Có thay đổi chưa lưu/)
  await app.click(button(await app.step('translation'), 'Cần kiểm tra (4)'))
  const dialog = only(findAll(app.root, (entry) => entry.props.role === 'dialog'), 'translation review')
  await app.click(only(findAll(dialog, (entry) => entry.props['data-review-id'] === 'cue-2'), 'review cue'))
  await app.click(button(dialog, 'Đóng'))
  await app.click(only(findAll(await app.step('voice'), (entry) => entry.props['data-cue-id'] === 'cue-30'), 'voice cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(await app.step(name)), ['cue-30'])
  await app.click(only(findAll(await app.step('source'), (entry) => entry.props['data-cue-id'] === 'cue-1'), 'original cue'))
  for (const name of ['source', 'translation', 'voice']) assert.deepEqual(selectedIds(await app.step(name)), ['cue-1'])
  assert.equal(cueTextarea(await app.step('source')).value, 'Unsaved source correction')
  assert.equal(cueTextarea(await app.step('translation')).value, 'Bản dịch chưa lưu')
  assert.equal(disabled(button(await app.step('translation'), 'Lưu đoạn')), false)
  assert.equal(disabled(button(app.root, 'Tiếp tục tự động')), true)
  assert.equal(disabled(button(await app.step('result'), 'Xuất lại video')), true)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job'])
})

test('running processing locks editing and project forms while safe pause remains available', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(app.root, 'Tiếp tục tự động'))
  await app.emit({ type: 'project', data: { ...syntheticJob(), status: 'running', stage: 'translate' } })
  await app.emit({ type: 'progress', stage: 'translate', progress: 35, message: 'Saving a synthetic translation batch' })
  for (const name of ['source', 'translation']) {
    for (const field of findAll(await app.step(name), (entry) => entry.tag === 'textarea' || entry.tag === 'input' && entry.props.type === 'number')) {
      assert.equal(disabled(field), true, `${name} text and timing edits must lock while processing`)
    }
  }
  for (const name of ['video', 'result']) {
    for (const field of findAll(await app.step(name), (entry) => ['input', 'select', 'textarea'].includes(entry.tag))) {
      assert.equal(disabled(field), true, `${name} ${field.tag} must lock through itself or its fieldset`)
    }
  }
  const modeControls = only(findAll(app.root, (entry) => hasClass(entry, 'mode-controls')), 'processing mode controls')
  assert.equal(byTag(modeControls, 'select').length, 2)
  assert.ok(byTag(modeControls, 'select').every(disabled), 'Mode and stop-after must lock while processing')
  assert.equal(disabled(button(await app.step('voice'), 'Tạo lại giọng')), true)
  assert.equal(disabled(button(await app.step('result'), 'Xuất lại video')), true)
  const pause = button(app.root, 'Tạm dừng để chỉnh sửa')
  assert.equal(disabled(pause), false)
  await app.click(pause)
  assert.deepEqual(app.calls.at(-1), { action: 'pause' })
  assert.equal(disabled(button(app.root, 'Đang lưu để tạm dừng…')), true)
  assert.match(content(app.root), /chờ nhóm hoặc đoạn hiện tại hoàn tất và lưu/)
})

test('automatic processing opens one active step and follows its real cue across stages', async (t) => {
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
  const translation = column(app.root, 'translation')
  const followedCue = (step) => findAll(step, (entry) => entry.props['data-followed'] === true)[0]?.props.value
  assert.equal(cueIds(translation)[0], 'cue-61')
  assert.equal(followedCue(translation), 64)
  assert.deepEqual(selectedIds(translation), [], 'Auto follow must not change the manually selected first cue')
  assert.deepEqual(app.scrolls.filter((entry) => entry.kind === 'vertical-follow').map((entry) => entry.column), ['translation'])

  await app.emit({ type: 'progress', stage: 'translate', progress: 50, message: 'Translation complete' })
  assert.equal(followedCue(translation), 64, 'Aggregate updates retain the last actual cue')
  await app.click(button(translation, 'Theo dõi mới nhất'))
  await app.emit({ type: 'progress', stage: 'translate', progress: 51, message: 'Next batch', segment_id: 'cue-95' })
  assert.equal(cueIds(translation)[0], 'cue-61')
  await app.click(button(app.root, 'Theo dõi bước đang chạy'))
  assert.equal(cueIds(translation)[0], 'cue-91')
  assert.equal(followedCue(translation), 95)

  checkpoint.stage = 'synthesize'
  checkpoint.segments[99].audio_path = 'fixture://cached-cue-100.wav'
  await app.emit({ type: 'project', data: checkpoint })
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 54, message: 'Voice ready', segment_id: 'cue-100' })
  const voice = column(app.root, 'voice')
  assert.equal(voice, translation, 'Switching cue stages keeps the same scroll container')
  assert.deepEqual(findAll(app.root, (entry) => entry.props['data-column']), [voice])
  assert.equal(followedCue(voice), 100)
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 81, message: 'Final voice', segment_id: 'cue-2696' })
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 81, message: 'Voice complete' })
  assert.equal(cueIds(voice)[0], 'cue-2671')
  assert.equal(followedCue(voice), 2696)
  assert.equal(only(byTag(await app.step('video'), 'video'), 'source player').currentTime, 0)
  assert.deepEqual(app.calls.map((call) => call.action), ['check', 'list_jobs', 'get_job', 'run'])
})

test('browsing another step during automatic processing holds that step until the user resumes follow', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  await app.click(button(app.root, 'Tiếp tục tự động'))
  await app.emit({ type: 'progress', stage: 'translate', progress: 44, message: 'Latest batch', segment_id: 'cue-95' })
  const source = await app.step('source')
  await app.input(search(source), 'Source sentence 62')
  await app.click(only(findAll(source, (entry) => entry.props['data-cue-id'] === 'cue-62'), 'manually selected cue'))
  await app.emit({ type: 'progress', stage: 'synthesize', progress: 53, message: 'Voice progress', segment_id: 'cue-150' })
  assert.equal(column(app.root, 'source'), source)
  assert.deepEqual(selectedIds(source), ['cue-62'])
  assert.match(content(app.root), /Voice progress/)
  await app.click(button(app.root, 'Theo dõi bước đang chạy'))
  const voice = column(app.root, 'voice')
  assert.equal(cueIds(voice)[0], 'cue-121')
  assert.equal(findAll(voice, (entry) => entry.props['data-followed'] === true)[0]?.props.value, 150)
  assert.equal(only(byTag(await app.step('video'), 'video'), 'source player').currentTime, 122)
})

test('cue comparison opens saved text and allows playback or seeking the matching source', async (t) => {
  const app = await mountStudio(t)
  await app.open()
  const step = column(app.root, 'translation')
  await app.click(only(findAll(step, (entry) => entry.props['data-cue-id'] === 'cue-2'), 'second cue'))
  await app.input(cueTextarea(step), 'Bản nháp')
  await app.click(button(step, 'So sánh đoạn'))
  const dialog = only(byTag(app.root, 'dialog'), 'cue comparison')
  assert.equal(dialog.open, true)
  assert.match(content(dialog), /So sánh đoạn 2/)
  assert.match(content(dialog), /Source sentence 2/)
  assert.match(content(dialog), /Bản dịch 2/)
  assert.doesNotMatch(content(dialog), /Bản nháp/)
  await app.click(button(dialog, 'Nghe giọng đọc'))
  assert.equal(only(byTag(dialog, 'audio'), 'cue player').props.src, 'media:fixture://cue-2.wav')
  await app.click(button(dialog, 'Xem video gốc tại mốc này'))
  assert.equal(dialog.open, false)
  assert.equal(only(byTag(column(app.root, 'video'), 'video'), 'source player').currentTime, 2)
  assert.equal(cueTextarea(await app.step('translation')).value, 'Bản nháp')
})
