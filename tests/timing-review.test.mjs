import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import ts from 'typescript'
import * as vue from 'vue'
import * as workflow from '../src/workflow.ts'
import * as review from '../src/review.ts'

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../src/components/TimingReview.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'timing-review-test', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)((name) => name === '../workflow' ? workflow : name === '../review' ? review : name.endsWith('.vue') ? { render: () => null } : require(name), module, module.exports)
const component = module.exports.default
const flush = async () => { await vue.nextTick(); await vue.nextTick() }
const finding = (severity, ids = ['cue']) => ({ code: 'audio_overflow', severity, phase: 'measured', blocks: severity === 'error' ? ['align', 'mux'] : [], segment_ids: ids, message: `${severity} finding`, action: 'Kiểm tra lời đọc.', metrics: { audio_seconds: 2.8, source_seconds: 1.3, available_seconds: 1.3, required_speed: 2.15, shortage_seconds: .85 }, key: severity })
const segment = (id = 'cue', severity = 'error') => ({ id, start: 0, end: 1.3, text: 'Original source.', translation: 'Bản dịch đầy đủ.', audio_path: 'full-cue.wav', spoken_text: 'Lời đọc hiện tại.', timing_quality: { status: 'blocked', findings: [finding(severity, [id])], metrics: {} } })

test('zero-capacity findings render when no finite required speed exists', (t) => {
  const cue = segment()
  cue.timing_quality.findings[0].metrics = { audio_seconds: 2, available_seconds: 0, required_speed: null }
  cue.timing_quality.findings[0].action = 'review_source_boundaries'
  const s = state([cue]); t.after(s.unmount)
  assert.match(s.nodes().map(s.text).join(' '), /Khung dùng được 0,00 s/)
  assert.doesNotMatch(s.nodes().map(s.text).join(' '), /NaN|Infinity|null×/)
  assert.match(s.nodes().map(s.text).join(' '), /Nghe nguồn và kiểm tra lại mốc thời gian/)
  assert.doesNotMatch(s.nodes().map(s.text).join(' '), /review_source_boundaries/)
})
function state(segments = [segment()], overrides = {}) {
  const props = vue.reactive({ job: { id: 'job', title: 'Video', options: {}, segments }, drafts: {}, busy: false, initialFilter: 'all', ...overrides })
  let tree
  const captured = { ...component, setup(p, context) { const render = component.setup(p, context); return (...args) => { tree = render(...args); return null } } }
  const renderer = vue.createRenderer({ createComment: () => ({}), createElement: () => ({}), createText: () => ({}), insert() {}, remove() {}, patchProp() {}, setText() {}, setElementText() {}, parentNode: () => null, nextSibling: () => null })
  const app = renderer.createApp({ setup: () => () => vue.h(captured, props) }); app.mount({})
  const nodes = () => {
    const result = []
    function visit(value) { if (Array.isArray(value)) return value.forEach(visit); if (!value || typeof value !== 'object') return; result.push(value); if (Array.isArray(value.children)) value.children.forEach(visit) }
    visit(tree); return result
  }
  const text = (n) => n?.type === vue.Comment ? '' : typeof n?.children === 'string' ? n.children : Array.isArray(n?.children) ? n.children.map(text).join('') : ''
  const button = (label) => { const n = nodes().find((n) => n.type === 'button' && (text(n).trim() === label || n.props?.['aria-label'] === label)); assert.ok(n, `Missing button ${label}`); return n }
  return { props, nodes, text, button, unmount: () => app.unmount(), rows: () => nodes().filter((n) => n.props?.['data-timing-id']), filter(value) { nodes().find((n) => n.props?.['data-timing-filter'] === value).props.onClick() }, edit(value) { nodes().find((n) => n.type === 'textarea').props['onUpdate:modelValue'](value) } }
}

test('timing review separates information from blockers and paginates large reports', async (t) => {
  const s = state(Array.from({ length: 120 }, (_, i) => segment(`cue-${i}`, i === 0 ? 'info' : i === 1 ? 'warning' : 'error')))
  t.after(s.unmount)
  assert.equal(s.rows().length, 50)
  s.filter('info'); await flush(); assert.deepEqual(s.rows().map((n) => n.props['data-timing-id']), ['cue-0'])
  s.filter('warning'); await flush(); assert.deepEqual(s.rows().map((n) => n.props['data-timing-id']), ['cue-1'])
  s.filter('error'); await flush(); assert.equal(s.rows().length, 50)
  s.button('Trang sau thời gian').props.onClick(); await flush(); assert.equal(s.rows()[0].props['data-timing-id'], 'cue-52')
})

test('candidate is compared with translation and current speech and waits for explicit approval', async (t) => {
  const applies = [], proposals = [], previews = [], sources = []
  const cue = { ...segment(), speech_proposal: { text: 'Lời ngắn.', base_key: 'base', status: 'proposed' } }
  cue.timing_quality.findings[0].segment_ids = ['cue', 'next']
  const s = state([cue], { onApply: (row) => applies.push(row.id), onPropose: (row) => proposals.push(row.id), onPreview: (row) => previews.push(row.id), onSource: (row) => sources.push(row.id), audioId: 'cue', audioUrl: 'media:full-cue.wav' })
  t.after(s.unmount)
  const text = s.nodes().map(s.text).join(' ')
  assert.match(text, /Bản dịch đầy đủ/); assert.match(text, /Lời đọc hiện tại/); assert.match(text, /Chờ bạn duyệt/)
  assert.match(text, /Phương án căn liền 2 đoạn/)
  assert.doesNotMatch(text, /Đã căn liền/)
  assert.deepEqual(applies, []); assert.deepEqual(proposals, [])
  assert.equal(s.nodes().find((n) => n.type === 'audio').props.src, 'media:full-cue.wav')
  s.button('Nghe đủ câu').props.onClick(); assert.deepEqual(previews, ['cue'])
  s.button('Nghe nguồn và kiểm tra mốc').props.onClick(); assert.deepEqual(sources, ['cue'])
  s.button('Áp dụng lời đọc').props.onClick(); assert.deepEqual(applies, ['cue'])
})

test('unavailable and stale helpers permit manual edits while failures keep drafts across filtering and close', async (t) => {
  const cue = { ...segment(), speech_proposal: { text: 'Gợi ý cũ.', base_key: 'old', status: 'stale', reason: 'Mốc đã đổi.' } }
  const applies = [], closes = []
  const s = state([cue], { onApply: () => applies.push(true), onClose: () => closes.push(true) })
  t.after(s.unmount)
  assert.equal(s.button('Áp dụng lời đọc').props.disabled, true)
  s.edit('Lời sửa mới.'); await flush()
  assert.equal(s.button('Áp dụng lời đọc').props.disabled, false)
  s.props.error = 'Không lưu được.'; await flush()
  assert.equal(s.props.drafts.cue, 'Lời sửa mới.')
  s.button('Đóng căn lời đọc').props.onClick(); assert.equal(s.props.drafts.cue, 'Lời sửa mới.'); assert.deepEqual(closes, [true])
  s.props.job.segments[0].speech_proposal = { text: '', base_key: 'current', status: 'unavailable', reason: 'Chưa có model gợi ý.' }; await flush()
  assert.match(s.nodes().map(s.text).join(' '), /Chưa có model gợi ý/)
  assert.equal(s.nodes().find((n) => n.type === 'textarea').props.disabled, false)
  assert.equal(s.props.drafts.cue, 'Lời sửa mới.')
})

test('selected grouped speech has a separate full-audio control and stale groups disappear', async (t) => {
  const previews = []
  const s = state([segment()], { groupAudioKey: 'group-current', groupAudioUrl: 'media:full-group.wav', onGroupPreview: (group) => previews.push(group.key) })
  t.after(s.unmount)
  s.props.job.speech_groups = [{ key: 'group-current', segment_ids: ['cue', 'next'], text: 'Toàn bộ lời nhóm.', voice: 'preset', speed: 1, start: 0, end: 3, audio_path: 'full-group.wav', selected: true }]
  await flush()
  assert.deepEqual(previews, [])
  s.button('Nghe đủ nhóm 2 đoạn').props.onClick()
  assert.deepEqual(previews, ['group-current'])
  assert.ok('controls' in s.nodes().find((n) => n.type === 'audio' && n.props.src === 'media:full-group.wav').props)
  s.props.job.speech_groups[0].selected = false; await flush()
  assert.equal(s.nodes().some((n) => n.type === 'audio' && n.props.src === 'media:full-group.wav'), false)
  assert.equal(s.nodes().some((n) => n.type === 'button' && s.text(n).includes('Nghe đủ nhóm')), false)
})

test('legacy cues never claim a measured timing pass before the new policy checks them', (t) => {
  const cue = segment(); delete cue.timing_quality; cue.warning = 'Lưu ý từ lần đồng bộ trước.'
  const s = state([cue]); t.after(s.unmount)
  assert.match(s.nodes().map(s.text).join(' '), /Chưa kiểm tra theo chính sách mới/)
  assert.doesNotMatch(s.nodes().map(s.text).join(' '), /Đủ khung thời gian/)
})

test('cleared manual selection still explains the explicit take confirmation or TTS switch', (t) => {
  const s = state([{ ...segment(), audio_manual: false, manual_take_pending: true }]); t.after(s.unmount)
  assert.match(s.nodes().map(s.text).join(' '), /xác nhận lại bản thu/)
  assert.match(s.nodes().map(s.text).join(' '), /chuyển sang tạo giọng TTS/)
})

test('previously approved stale wording has an explicit reapproval action', (t) => {
  const calls = []
  const cue = { ...segment(), speech_proposal: { text: 'Lời đã duyệt.', status: 'applied', base_key: 'old' },
    speech_override: { text: 'Lời đã duyệt.', status: 'stale' } }
  const s = state([cue], { onReapprove: (row) => calls.push(row.id) }); t.after(s.unmount)
  const action = s.button('Duyệt lại lời đọc hiện tại')
  assert.equal(action.props.disabled, false)
  action.props.onClick()
  assert.deepEqual(calls, ['cue'])
})

test('a measured fitting plan is not described as an already rendered adjustment', async (t) => {
  const cue = segment('cue', 'info'); cue.timing_quality.status = 'adjusted'
  const s = state([cue]); t.after(s.unmount)
  assert.match(s.nodes().map(s.text).join(' '), /Có phương án tự căn/)
  assert.doesNotMatch(s.nodes().map(s.text).join(' '), /Đã tự điều chỉnh/)
  s.props.job.segments[0].timing_quality.metrics.rendered_seconds = 1
  await flush()
  assert.match(s.nodes().map(s.text).join(' '), /Đã tự điều chỉnh/)
})
