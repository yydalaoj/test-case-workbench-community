import { Client } from '@modelcontextprotocol/client'
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { fileURLToPath } from 'node:url'

const expectedTools = [
  'approve_design_and_generate',
  'create_project',
  'create_run',
  'get_artifact',
  'get_run',
  'list_projects',
  'list_runs',
  'start_analysis',
  'workbench_health',
]

const client = new Client({ name: 'workbench-mcp-smoke', version: '0.1.0' })
const apiServer = createServer((request, response) => {
  if (request.method === 'GET' && request.url === '/api/health') {
    response.writeHead(200, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify({ ok: true, engines: ['codex', 'model-api'] }))
    return
  }
  if (request.method === 'GET' && request.url === '/api/projects') {
    response.writeHead(200, { 'Content-Type': 'application/json' })
    response.end(JSON.stringify([{ id: 'project-1', name: 'Smoke' }]))
    return
  }
  response.writeHead(404, { 'Content-Type': 'application/json' })
  response.end(JSON.stringify({ detail: 'not found' }))
})
await new Promise((resolve, reject) => {
  apiServer.once('error', reject)
  apiServer.listen(0, '127.0.0.1', resolve)
})
const address = apiServer.address()
assert.ok(address && typeof address === 'object')
const transport = new StdioClientTransport({
  command: process.execPath,
  args: ['src/index.mjs'],
  cwd: fileURLToPath(new URL('..', import.meta.url)),
  env: { ...process.env, TEST_CASE_WORKBENCH_URL: `http://127.0.0.1:${address.port}` },
  stderr: 'pipe',
})

try {
  await client.connect(transport)
  const response = await client.listTools()
  const actualTools = response.tools.map(tool => tool.name).sort()
  assert.deepEqual(actualTools, expectedTools)
  assert(response.tools.find(t=>t.name==='create_run').inputSchema.properties.engine.enum.includes('qoder'))
  const health = await client.callTool({ name: 'workbench_health', arguments: {} })
  assert.deepEqual(health.structuredContent, { ok: true, engines: ['codex', 'model-api'] })
  const projects = await client.callTool({ name: 'list_projects', arguments: {} })
  assert.deepEqual(projects.structuredContent, { items: [{ id: 'project-1', name: 'Smoke' }] })
  console.log(`MCP smoke test passed (${actualTools.length} tools and API bridge)`)
} finally {
  await client.close()
  await new Promise(resolve => apiServer.close(resolve))
}
