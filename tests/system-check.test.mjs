import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createSSRApp } from 'vue'
import { renderToString } from '@vue/server-renderer'
import ts from 'typescript'
import * as workflow from '../src/workflow.ts'

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/components/SystemCheck.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'system-check-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../workflow' ? workflow : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports,
)

function report(status = 'missing', devices = 1) {
  return { ready: true, checks: [
    { id: 'whisper_gpu_runtime', name: 'Whisper GPU runtime', status, detail: 'Setup GPU', required: false },
    { id: 'voice_gender', name: 'Voice gender', status: 'missing', detail: 'Setup voices', required: false },
  ], voices: [], hardware: { gpus: [], cuda_devices: devices } }
}
async function render(overrides = {}) {
  return renderToString(createSSRApp(module.exports.default, {
    report: report(), busy: false, checking: false, asrDevice: 'auto',
    installation: { status: 'idle', logs: [] }, whisperModel: 'large-v3-turbo', ollamaModel: 'qwen2.5:3b', ...overrides,
  }))
}

test('ready environment offers optional GPU setup and preserves the voice model setup action', async () => {
  const html = await render()
  for (const text of ['Chuẩn bị GPU cho Whisper', 'Cài mô hình giọng nam/nữ', 'Về bàn làm việc']) assert.ok(html.includes(text), text)
})

test('CPU mode, absent NVIDIA and an installed runtime do not offer unnecessary GPU setup', async () => {
  for (const props of [{ asrDevice: 'cpu' }, { report: report('missing', 0) }, { report: report('installed') }]) {
    assert.ok(!(await render(props)).includes('Chuẩn bị GPU cho Whisper'), JSON.stringify(props))
  }
})
