// Exercise the actual list_jobs payload with the production library component.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import { createSSRApp } from 'vue'
import ts from 'typescript'
import * as workflow from '../../src/workflow.ts'

const require = createRequire(import.meta.url)
const { descriptor } = parse(readFileSync(new URL('../../src/components/ProjectLibrary.vue', import.meta.url), 'utf8'))
const compiled = ts.transpileModule(compileScript(descriptor, { id: 'summary-wire', inlineTemplate: true }).content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText
const module = { exports: {} }
new Function('require', 'module', 'exports', compiled)(
  (name) => name === '../workflow' ? workflow : name.endsWith('.vue') ? { render: () => null } : require(name),
  module, module.exports,
)
const payload = JSON.parse(readFileSync(0, 'utf8'))
const html = await renderToString(createSSRApp(module.exports.default, { jobs: payload.jobs, busy: false }))
const review = payload.cases.map(({ segment, options }) => workflow.segmentReviewWarnings(segment, options).length > 0)
process.stdout.write(JSON.stringify({ html, review }))
