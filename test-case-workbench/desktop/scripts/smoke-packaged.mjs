import { Client } from '@modelcontextprotocol/client'
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio'
import assert from 'node:assert/strict'
import { mkdtemp, readdir, readFile, realpath, rm } from 'node:fs/promises'
import { execFile } from 'node:child_process'
import { createServer } from 'node:http'
import { createServer as createNetServer } from 'node:net'
import { promisify } from 'node:util'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { analysis, review, cases, caseReview } from './model-fixture.mjs'

const require = createRequire(import.meta.url)
const { externalSymlinks } = require('../scripts/runtime-symlinks.cjs')
const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const runtimeName = process.platform === 'win32' ? 'ai-test-case-workbench-tool.exe' : 'ai-test-case-workbench-tool'
const executable = process.env.WORKBENCH_PACKAGED_RUNTIME || (process.platform === 'darwin'
  ? path.join(desktopRoot, 'out', 'AI Test Case Workbench-darwin-arm64', 'AI Test Case Workbench.app', 'Contents', 'Resources', 'runtime', 'ai-test-case-workbench-tool', runtimeName)
  : process.platform === 'win32'
    ? path.join(desktopRoot, 'out', 'AI Test Case Workbench-win32-x64', 'resources', 'runtime', 'ai-test-case-workbench-tool', runtimeName)
    : path.join(desktopRoot, 'out', 'AI Test Case Workbench-linux-x64', 'resources', 'runtime', 'ai-test-case-workbench-tool', runtimeName))
const gui = process.env.WORKBENCH_GUI_EXECUTABLE || (process.platform === 'darwin'
  ? path.join(desktopRoot, 'out', 'AI Test Case Workbench-darwin-arm64', 'AI Test Case Workbench.app', 'Contents', 'MacOS', 'ai-test-case-workbench')
  : path.join(desktopRoot, 'out', `AI Test Case Workbench-${process.platform}-x64`, process.platform === 'win32' ? 'ai-test-case-workbench.exe' : 'ai-test-case-workbench'))
const userData = await realpath(await mkdtemp(path.join(os.tmpdir(), 'workbench-desktop-smoke-')))
const probe = createNetServer()
await new Promise(resolve => probe.listen(0, '127.0.0.1', resolve))
const baseUrl = `http://127.0.0.1:${probe.address().port}`
await new Promise(resolve => probe.close(resolve))
const env = { ...process.env, WORKBENCH_DATA_ROOT: path.join(userData, 'data'), TEST_CASE_WORKBENCH_URL: baseUrl }
delete env.WORKBENCH_MODEL_API_KEY
const execute = promisify(execFile)
const run = (args, overrides = {}) => execute(executable, args, { env: { ...env, ...overrides }, timeout: 60000, maxBuffer: 2 * 1024 * 1024 })
const cli = async args => JSON.parse((await run(['cli', ...args])).stdout)
const api = async (route, method = 'GET', payload) => {
  const response = await fetch(`${baseUrl}${route}`, { method,
    headers: { 'Content-Type': 'application/json' }, body: payload === undefined ? undefined : JSON.stringify(payload),
    signal: AbortSignal.timeout(15000) })
  assert.ok(response.ok, `${route}: ${response.status} ${await response.clone().text()}`)
  return response.json()
}
const replies = [analysis, review, cases, caseReview]
let modelCalls = 0
const mock = createServer(async (request, response) => {
  const chunks = []
  for await (const chunk of request) chunks.push(chunk)
  assert.equal(request.headers.authorization, 'Bearer package-smoke-key')
  const index = modelCalls++
  // Longer than the old client's five-second force-kill deadline.
  if (index === 0 || index === 2) await new Promise(resolve => setTimeout(resolve, 7000))
  response.writeHead(200, { 'Content-Type': 'application/json' })
  response.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify(replies[index]) } }] }))
})
await new Promise(resolve => mock.listen(0, '127.0.0.1', resolve))
const waitForRun = async id => {
  const deadline = Date.now() + 90000
  while (Date.now() < deadline) {
    const detail = await api(`/api/runs/${id}`)
    if (detail.status !== 'running') return detail
    await new Promise(resolve => setTimeout(resolve, 250))
  }
  throw new Error('Packaged generation timed out')
}
const client = new Client({ name: 'desktop-package-smoke', version: '0.2.0' })
const transport = new StdioClientTransport({
  command: executable,
  args: ['mcp'],
  env,
  stderr: 'inherit',
})

async function checkAutomaticPorts() {
  const isolated = { ...env, WORKBENCH_DATA_ROOT: path.join(userData, 'auto-data') }
  delete isolated.TEST_CASE_WORKBENCH_URL
  const blockers = []
  const command = args => execute(executable, args, { env: isolated, timeout: 45000 })
  try {
    for (const port of [8765, 8766]) {
      const blocker = createNetServer(socket => socket.end())
      try {
        await new Promise((resolve, reject) => blocker.once('error', reject).listen(port, '127.0.0.1', resolve))
        blockers.push(blocker)
      } catch (error) {
        if (error.code !== 'EADDRINUSE') throw error
      }
    }
    const launched = await execute(gui, [], { env: { ...isolated, WORKBENCH_DESKTOP_SMOKE: '1' }, timeout: 60000 })
    assert.match(launched.stdout, /DESKTOP_GUI_SMOKE_OK/)
    const address = (await command(['start'])).stdout.trim()
    assert.ok(!['8765', '8766'].includes(new URL(address).port))
    const health = JSON.parse((await command(['cli', 'health'])).stdout)
    assert.equal(health.dataRoot, isolated.WORKBENCH_DATA_ROOT)
    assert.equal(health.instanceId, (await (await fetch(address + '/api/health')).json()).instanceId)
    await command(['stop'])
    const restarted = await Promise.all([command(['start']), command(['start'])])
    assert.ok(restarted.every(result => result.stdout.trim() === address))
    console.log('Packaged desktop automatically selected, reused and restored a free port')
  } finally {
    try { await command(['stop']) } finally {
      await Promise.all(blockers.map(server => new Promise(resolve => server.close(resolve))))
    }
  }
}

async function checkRelocatablePackage() {
  const assertPortable = runtime => assert.deepEqual(externalSymlinks(runtime), [], `${runtime} contains links to the build machine or outside the package`)
  assertPortable(path.join(path.resolve(path.dirname(executable), '..', '..'), 'runtime'))
  // Linux ships a .deb; other hosts may point WORKBENCH_PACKAGED_RUNTIME at an unpacked runtime.
  if (process.platform === 'linux' || process.env.WORKBENCH_PACKAGED_RUNTIME) return
  const { version } = JSON.parse(await readFile(path.join(desktopRoot, 'package.json'), 'utf8'))
  const label = `${process.platform}-${process.arch}`
  const zip = path.join(desktopRoot, 'out', 'make', 'zip', process.platform, process.arch, `AI Test Case Workbench-${label}-${version}.zip`)
  assert.ok((await readFile(zip)).length > 0, `Package archive is missing: ${zip}`)
  const extracted = await realpath(await mkdtemp(path.join(os.tmpdir(), 'workbench-desktop-zip-')))
  try {
    if (process.platform === 'darwin') await execute('ditto', ['-x', '-k', zip, extracted])
    else await execute('tar.exe', ['-xf', zip, '-C', extracted])
    const resources = process.platform === 'darwin'
      ? path.join(extracted, 'AI Test Case Workbench.app', 'Contents', 'Resources')
      : path.join(extracted, 'resources')
    assertPortable(path.join(resources, 'runtime'))
    const unzipped = path.join(resources, 'runtime', 'ai-test-case-workbench-tool', runtimeName)
    const isolated = { ...env, WORKBENCH_DATA_ROOT: path.join(userData, 'unzipped-data') }
    delete isolated.TEST_CASE_WORKBENCH_URL
    await execute(unzipped, ['start'], { env: isolated, timeout: 45000 })
    try {
      const health = JSON.parse((await execute(unzipped, ['cli', 'health'], { env: isolated, timeout: 60000 })).stdout)
      assert.equal(health.dataRoot, isolated.WORKBENCH_DATA_ROOT)
    } finally {
      await execute(unzipped, ['stop'], { env: isolated, timeout: 45000 })
    }
  } finally {
    await rm(extracted, { recursive: true, force: true })
  }
  console.log('Unzipped package starts its runtime without the build directory')
}

try {
  await checkRelocatablePackage()
  await checkAutomaticPorts()
  const skill = path.join(path.dirname(executable), '_internal', 'outputs', 'generate-test-cases')
  for (const script of (await readdir(path.join(skill, 'scripts'))).filter(name => name.endsWith('.py'))) {
    await run([path.join(skill, 'scripts', script), '--help'])
  }
  const casesSource = path.join(skill, 'assets', 'test-cases-v1.example.json')
  const xml = path.join(userData, 'cases.xml')
  await run([path.join(skill, 'scripts', 'convert_cases_to_xml.py'), '--input', casesSource, '--output', xml])
  await run([path.join(skill, 'scripts', 'validate_cases_xml.py'), '--xml', xml, '--json', casesSource])
  for (const kind of ['plan', 'cases']) {
    const xmind = path.join(userData, `${kind}.xmind`)
    await run([path.join(skill, 'scripts', 'export_to_xmind.py'), kind,
      ...(kind === 'plan' ? ['--design', path.join(skill, 'assets', 'test-design-v1.example.md')] : ['--input', casesSource]),
      '--output-xmind', xmind])
    await run([path.join(skill, 'scripts', 'export_to_xmind.py'), 'validate', '--input', xmind])
  }
  console.log('Packaged Skill XML/XSD and XMind export passed')
  await client.connect(transport)
  const tools = await client.listTools()
  assert.equal(tools.tools.length, 9)
  const health = await client.callTool({ name: 'workbench_health', arguments: {} })
  assert.equal(health.structuredContent?.ok, true)
  assert.equal(health.structuredContent?.skillAvailable, true)
  const project = await client.callTool({ name: 'create_project', arguments: { name: 'Packaged smoke' } })
  assert.ok(project.structuredContent?.id)
  const projects = await client.callTool({ name: 'list_projects', arguments: {} })
  assert.ok(projects.structuredContent?.items, JSON.stringify(projects))
  assert.ok(projects.structuredContent.items.some(item => item.id === project.structuredContent.id))
  await client.close()
  // Disconnecting MCP must not stop the service.
  assert.equal((await api('/api/health')).dataRoot, env.WORKBENCH_DATA_ROOT)
  const demo = '/api/runs/run-demo-login'
  const inventory = await api(demo + '/requirements')
  assert.deepEqual(inventory.warnings, [])
  assert.deepEqual(inventory.items.map(item => [item.id, item.lines, item.points[0]?.id, item.cases[0]?.id]), [
    ['REQ-001', [3], 'TP-001', 'TC-001'], ['REQ-002', [4], 'TP-002', 'TC-002'],
  ])
  for (const format of ['xml', 'plan-xmind', 'cases-xmind']) {
    const res = await fetch(baseUrl + demo + '/download/' + format)
    assert.equal(res.status, 200)
    assert.ok((await res.arrayBuffer()).byteLength > 0)
  }
  console.log('Offline demo, requirement links and three downloads passed')
  await assert.rejects(run(['cli', 'health'], { WORKBENCH_DATA_ROOT: path.join(userData, 'other') }), /数据目录不匹配/)
  const settings = await api('/api/settings/model', 'PUT', {
    baseUrl: `http://127.0.0.1:${mock.address().port}/v1`, model: 'fixture',
    requiresApiKey: true, apiKey: 'package-smoke-key',
  })
  assert.equal(settings.hasApiKey, true)
  assert.ok(!JSON.stringify(settings).includes('package-smoke-key'))
  await run(['stop'])
  // A short-lived CLI now owns startup; delayed generation must survive its exit.
  const created = await cli(['run', 'create', '--project', project.structuredContent.id,
    '--title', '打包端到端', '--requirement', '有效账号可以成功登录系统。', '--engine', 'model-api', '--start'])
  assert.equal(created.status, 'running')
  await assert.rejects(run(['stop']), /仍有生成任务运行/)
  const design = await waitForRun(created.id)
  assert.equal(design.canApprove, true, JSON.stringify(design))
  await run(['stop'])
  await cli(['run', 'approve', created.id, '--design-sha', design.designSha256])
  const completed = await waitForRun(created.id)
  assert.equal(completed.status, 'completed', JSON.stringify(completed))
  for (const format of ['xml', 'plan-xmind', 'cases-xmind']) {
    const output = path.join(userData, `download-${format}`)
    await cli(['run', 'download', created.id, format, output])
    assert.ok((await readFile(output)).length > 0)
  }
  assert.equal(modelCalls, 4)
  // Exercise the same versioned mutations used by the formal case dialog.
  const formalCases = await api(`/api/runs/${created.id}/artifacts/json`)
  const caseId = formalCases.data.testCases[0].id
  const edited = await api(`/api/runs/${created.id}/cases/${caseId}`, 'PATCH', {
    caseSha256: completed.caseSha256, changes: { title: 'Manual packaged edit' },
  })
  assert.equal(edited.manuallyEdited, true)
  assert.equal((await api(`/api/runs/${created.id}/artifacts/json`)).data.testCases[0].title, 'Manual packaged edit')
  const deleted = await api(`/api/runs/${created.id}/cases/${caseId}`, 'DELETE', { caseSha256: edited.caseSha256 })
  assert.equal(deleted.artifacts.counts.cases, formalCases.data.testCases.length - 1)
  assert.equal(deleted.artifacts.coverage.coverageComplete, false)
  const afterDelete = await api('/api/runs/' + created.id + '/requirements')
  assert.equal(afterDelete.items[0].points.length, 1)
  assert.equal(afterDelete.items[0].cases.length, 0)
  const editedXml = path.join(userData, 'manual-cases.xml')
  await cli(['run', 'download', created.id, 'xml', editedXml])
  assert.ok(!(await readFile(editedXml, 'utf8')).includes('Manual packaged edit'))
  const base = '/api/runs/' + created.id
  assert.equal(deleted.deletedCases[0].id, caseId)
  const restored = await api(base + '/cases', 'POST', {
    caseSha256: deleted.caseSha256, revision: deleted.revision, action: 'restore', target: caseId,
  })
  assert.equal((await api(base + '/requirements')).items[0].cases[0].id, caseId)
  const draft = await api(base + '/draft', 'PUT', {
    caseSha256: restored.caseSha256, revision: restored.revision, action: 'edit', target: caseId,
    changes: {title: 'Packaged draft'},
  })
  await run(['stop'])
  assert.equal((await cli(['run', 'status', created.id])).status, 'completed')
  const published = await api(base + '/draft/' + draft.draftId + '/publish', 'POST')
  assert.equal(published.artifacts.coverage.coverageComplete, true)
  const reviewed = await api(base + '/review', 'POST', {
    caseSha256: published.caseSha256, revision: published.revision,
  })
  assert.equal(reviewed.humanReview.status, 'reviewed')
  assert.equal((await api(base + '/artifacts/json')).data.testCases[0].title, 'Packaged draft')
  assert.equal((await api('/api/settings/model')).hasApiKey, true)
  const launched = await execute(gui, [], { env: { ...env, WORKBENCH_DESKTOP_SMOKE: '1' }, timeout: 60000 })
  assert.match(launched.stdout, /DESKTOP_GUI_SMOKE_OK/)
  console.log('Packaged CLI/MCP, delayed model pipeline, persistence and sandboxed GUI passed')
} finally {
  await client.close()
  mock.closeAllConnections()
  await new Promise(resolve => mock.close(resolve))
  await run(['stop'])
  console.log(`Smoke artifacts and logs: ${userData}`)
}
