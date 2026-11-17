import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createSSRApp } from 'vue'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as presentation from '../src/presentation.ts'

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/components/PresentationEditor.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'presentation-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../presentation' ? presentation : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports,
)

const defaults = { audio: { original_volume: 100, dubbed_volume: 100 }, subtitles: {
  enabled: false, font_family: 'Arial', font_size: 48, color: '#FFFFFF', outline_color: '#000000',
  outline: 2, shadow: 1, bold: false, italic: false, position: 'bottom', margin_v: 48,
} }
const render = (overrides = {}) => renderToString(createSSRApp(module.exports.default, {
  modelValue: structuredClone(defaults), busy: false, dirty: false, previewBlock: '',
  start: 0, duration: 30, media: null, cancelling: false, ...overrides,
}))

test('presentation editor exposes bounded paired volume controls and persisted subtitle values', async () => {
  const html = await render({ modelValue: { ...defaults, audio: { original_volume: 80, dubbed_volume: 90 } } })
  for (const [name, value] of [['original', 80], ['dubbed', 90]]) {
    for (const kind of ['range', 'number']) {
      const input = html.match(new RegExp(`<input[^>]*id="${name}-${kind}"[^>]*>`))?.[0]
      assert.ok(input, `${name} ${kind}`)
      assert.match(input, /min="0"/)
      assert.match(input, /max="100"/)
      assert.match(input, new RegExp(`value="${value}"`))
    }
  }
  assert.match(html, /value="48"/)
  assert.match(html, /Times New Roman/)
  assert.match(html, /value="#FFFFFF"/)
})

test('preview player and unsaved changes are visible and missing aligned audio disables preview', async () => {
  const html = await render({ dirty: true, media: { url: 'media:preview.mp4' } })
  assert.match(html, /<video[^>]*src="media:preview.mp4"[^>]*controls/)
  assert.match(html, /Chưa lưu/)
  assert.doesNotMatch(html.match(/<button[^>]*data-action="save"[^>]*>/)?.[0] || '', /disabled/)
  const blocked = await render({ previewBlock: 'Cần đồng bộ giọng đọc.' })
  assert.match(blocked.match(/<button[^>]*data-action="preview"[^>]*>/)?.[0] || '', /disabled/)
})

test('subtitle positions use the renderer contract and invalid percentages cannot be saved', async () => {
  const html = await render({ modelValue: { ...defaults, subtitles: { ...defaults.subtitles, position: 'middle' } } })
  assert.match(html, /<option value="middle">/)
  assert.doesNotMatch(html, /role="alert"/)
  const invalid = await render({ dirty: true, modelValue: { ...defaults, audio: { original_volume: 101, dubbed_volume: 100 } } })
  assert.match(invalid.match(/<button[^>]*data-action="save"[^>]*>/)?.[0] || '', /disabled/)
})
