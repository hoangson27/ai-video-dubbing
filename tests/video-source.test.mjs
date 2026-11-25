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
const { descriptor } = parse(readFileSync(new URL('../src/components/VideoSource.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'video-source-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../workflow' ? workflow : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports,
)
const component = module.exports.default
const metadata = {
  duration: 200, width: 1920, height: 1080, fps: 30, codec: 'h264', size: 1024,
  audio_tracks: [{ index: 1, codec: 'aac', channels: 2, language: 'vi' }],
}
const defaults = {
  filename: 'source.mp4', metadata, videoUrl: 'blob:source', videoError: false,
  usingProxy: false, busy: false, probing: false, seekRequest: null,
}
const settle = async () => { await vue.nextTick(); await vue.nextTick() }

function sourceState(overrides = {}) {
  const events = []
  const props = vue.reactive({ ...defaults, ...overrides,
    onPick: () => events.push('pick'), onFailed: () => events.push('failed'), onProxy: () => events.push('proxy'),
  })
  const node = (text = '', tag = '') => {
    const target = { text, tag, children: [], parent: null, props: {}, readyState: 0, duration: NaN, seeks: [], playCalls: 0, throwOnSeek: false }
    let currentTime = 0
    Object.defineProperty(target, 'currentTime', {
      get: () => currentTime,
      set: (value) => {
        if (target.throwOnSeek) throw new Error('Media is not seekable yet')
        currentTime = value
        target.seeks.push(value)
      },
    })
    target.play = () => { target.playCalls++ }
    return target
  }
  const remove = (child) => {
    if (child.parent) child.parent.children.splice(child.parent.children.indexOf(child), 1)
    child.parent = null
  }
  const renderer = vue.createRenderer({
    createElement: (tag) => node('', tag), createText: (text) => node(text), createComment: () => node(),
    setText: (target, text) => { target.text = text },
    setElementText: (target, text) => { target.text = text; target.children = [] },
    patchProp: (target, key, _previous, value) => { target.props[key] = value }, remove,
    insert(child, parent, anchor) { remove(child); parent.children.splice(anchor ? parent.children.indexOf(anchor) : parent.children.length, 0, child); child.parent = parent },
    parentNode: (target) => target.parent,
    nextSibling: (target) => target.parent?.children[target.parent.children.indexOf(target) + 1] ?? null,
  })
  const root = node()
  const app = renderer.createApp({ render: () => vue.h(component, props) })
  app.mount(root)
  const findAll = (tag, parent = root) => [...(parent.tag === tag ? [parent] : []), ...parent.children.flatMap((child) => findAll(tag, child))]
  const text = (target = root) => target.text + target.children.map((child) => text(child)).join('')
  return {
    app, props, events, findAll, text,
    video: () => findAll('video')[0],
    update: async (values) => { Object.assign(props, values); await settle() },
    load: async (duration = metadata.duration) => {
      const video = findAll('video')[0]
      video.readyState = 1
      video.duration = duration
      assert.equal(typeof video.props.onLoadedmetadata, 'function', 'metadata applies a pending cue seek')
      video.props.onLoadedmetadata()
      await settle()
    },
  }
}

test('cue seeks wait for metadata and do not start playback', async () => {
  const state = sourceState({ seekRequest: { time: 41.25, nonce: 1 } })
  try {
    assert.deepEqual(state.video().seeks, [])
    await state.load()
    assert.equal(state.video().currentTime, 41.25)
    assert.equal(state.video().playCalls, 0)
  } finally { state.app.unmount() }
})

test('a newly requested cue seeks immediately and a repeated timestamp uses its nonce', async () => {
  const state = sourceState()
  try {
    await state.load()
    await state.update({ seekRequest: { time: 20, nonce: 1 } })
    assert.equal(state.video().currentTime, 20)
    state.video().currentTime = 7
    state.video().seeks.length = 0
    await state.update({ seekRequest: { time: 20, nonce: 2 } })
    assert.deepEqual(state.video().seeks, [20])
    assert.equal(state.video().playCalls, 0)
  } finally { state.app.unmount() }
})

test('a cue selected while its media URL is loading seeks after the new video metadata arrives', async () => {
  const state = sourceState({ videoUrl: '', seekRequest: { time: 18, nonce: 1 } })
  try {
    assert.equal(state.video(), undefined)
    await state.update({ videoUrl: 'blob:loaded-source' })
    assert.deepEqual(state.video().seeks, [])
    await state.load()
    assert.equal(state.video().currentTime, 18)
  } finally { state.app.unmount() }
})

test('proxy seeks outside the first 90 seconds explain their limit without jumping elsewhere', async () => {
  const state = sourceState({ usingProxy: true })
  try {
    await state.load(90)
    await state.update({ seekRequest: { time: 89.75, nonce: 1 } })
    assert.equal(state.video().currentTime, 89.75)
    state.video().seeks.length = 0
    for (const [nonce, time] of [[2, 90], [3, 142]]) {
      await state.update({ seekRequest: { time, nonce } })
      assert.deepEqual(state.video().seeks, [])
      assert.match(state.text(), /Bản xem trước chỉ có 90 giây đầu/)
    }
    assert.deepEqual(state.events, [])
  } finally { state.app.unmount() }
})

test('invalid or out-of-range cue times do not become an unrelated seek', async () => {
  const state = sourceState()
  try {
    await state.load()
    for (const [nonce, time] of [[1, -5], [2, NaN], [3, Infinity], [4, 201]]) {
      await state.update({ seekRequest: { time, nonce } })
      assert.deepEqual(state.video().seeks, [])
    }
    assert.deepEqual(state.events, [])
  } finally { state.app.unmount() }
})

test('source changes and cleared requests discard a queued old cue', async () => {
  const state = sourceState({ seekRequest: { time: 42, nonce: 1 } })
  try {
    await state.update({ filename: 'another.mp4', videoUrl: 'blob:another' })
    await state.load()
    assert.deepEqual(state.video().seeks, [])
    state.video().readyState = 0
    await state.update({ seekRequest: { time: 35, nonce: 2 } })
    await state.update({ seekRequest: null })
    await state.load()
    assert.deepEqual(state.video().seeks, [])
  } finally { state.app.unmount() }
})

test('a media seek exception stays local while actual media errors retain the failed event', async () => {
  const state = sourceState()
  try {
    await state.load()
    state.video().throwOnSeek = true
    await state.update({ seekRequest: { time: 15, nonce: 1 } })
    assert.deepEqual(state.events, [])
    assert.match(state.text(), /chưa thể|chưa chuyển/i)
    state.video().props.onError()
    assert.deepEqual(state.events, ['failed'])
  } finally { state.app.unmount() }
})

test('compact video metadata keeps duration and resolution visible and puts codec and tracks in details', async () => {
  const html = await renderToString(vue.createSSRApp(component, { ...defaults, compact: true }))
  const details = html.match(/<details\b[^>]*>[\s\S]*?<\/details>/)?.[0]
  assert.ok(details, 'technical metadata is collapsed in native details')
  assert.match(details, /<summary[^>]*>/)
  assert.match(details, /h264/)
  assert.match(details, /aac/)
  const visible = html.replace(details, '')
  assert.match(visible, /1920 × 1080/)
  assert.match(visible, /03:20/)
  assert.doesNotMatch(visible, /h264|aac|30\.00 fps/)
})

test('picking a video and requesting a compatible preview retain their existing events', async () => {
  const state = sourceState({ videoError: true, compact: true })
  try {
    const pick = state.findAll('button').find((button) => state.text(button).includes('Đổi video'))
    const proxy = state.findAll('button').find((button) => state.text(button).includes('Tạo bản xem trước'))
    pick.props.onClick()
    proxy.props.onClick()
    assert.deepEqual(state.events, ['pick', 'proxy'])
    await state.update({ busy: true })
    assert.equal(pick.props.disabled, true)
    assert.equal(proxy.props.disabled, true)
  } finally { state.app.unmount() }
})
