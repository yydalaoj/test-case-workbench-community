import { McpServer } from '@modelcontextprotocol/server'
import { serveStdio } from '@modelcontextprotocol/server/stdio'
import * as z from 'zod/v4'

function result(value) {
  return {
    content: [{ type: 'text', text: JSON.stringify(value, null, 2) }],
    structuredContent: Array.isArray(value) ? { items: value } : value,
  }
}

export function buildServer(serviceUrl = process.env.TEST_CASE_WORKBENCH_URL || 'http://127.0.0.1:8765') {
  const baseUrl = serviceUrl.replace(/\/$/, '')
  async function api(path, options = {}) {
    const response = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
    })
    const body = await response.json().catch(() => ({ detail: `HTTP ${response.status}` }))
    if (!response.ok) throw new Error(body.detail || `HTTP ${response.status}`)
    return body
  }

  const server = new McpServer(
    { name: 'test-case-workbench', version: '0.2.0' },
    { instructions: 'Use this server to create and inspect test-case generation runs. Never approve a test design unless the user explicitly reviewed and approved that exact design SHA-256.' },
  )

  server.registerTool('workbench_health', { description: 'Check platform and generation-engine availability' }, async () => result(await api('/api/health')))
  server.registerTool('list_projects', { description: 'List workbench projects' }, async () => result(await api('/api/projects')))
  server.registerTool('create_project', {
    description: 'Create a workbench project', inputSchema: z.object({ name: z.string().min(1).max(80) }),
  }, async ({ name }) => result(await api('/api/projects', { method: 'POST', body: JSON.stringify({ name }) })))
  server.registerTool('list_runs', {
    description: 'List runs, optionally filtered by project', inputSchema: z.object({ projectId: z.string().optional() }),
  }, async ({ projectId }) => result(await api(`/api/runs${projectId ? `?projectId=${encodeURIComponent(projectId)}` : ''}`)))
  server.registerTool('create_run', {
    description: 'Create a test-case generation run. Call start_analysis separately after creation.',
    inputSchema: z.object({
      projectId: z.string(), title: z.string().min(1).max(120),
      requirement: z.string().min(10).max(200000),
      engine: z.enum(['qoder', 'codex', 'model-api']).optional(),
    }),
  }, async input => result(await api('/api/runs', { method: 'POST', body: JSON.stringify(input) })))
  server.registerTool('start_analysis', {
    description: 'Start requirement analysis and test-plan generation for a draft run',
    inputSchema: z.object({ runId: z.string() }),
  }, async ({ runId }) => result(await api(`/api/runs/${encodeURIComponent(runId)}/execute`, { method: 'POST' })))
  server.registerTool('get_run', {
    description: 'Get run status, verified artifacts, approval hash, and recent events',
    inputSchema: z.object({ runId: z.string() }),
  }, async ({ runId }) => result(await api(`/api/runs/${encodeURIComponent(runId)}`)))
  server.registerTool('get_artifact', {
    description: 'Read a verified run artifact',
    inputSchema: z.object({
      runId: z.string(),
      name: z.enum(['requirement', 'technical', 'design', 'json', 'xml', 'plan-map', 'cases-map']),
    }),
  }, async ({ runId, name }) => result(await api(`/api/runs/${encodeURIComponent(runId)}/artifacts/${name}`)))
  server.registerTool('approve_design_and_generate', {
    description: 'Approve an exact reviewed design version and start final generation. Only call after explicit user approval.',
    inputSchema: z.object({
      runId: z.string(), designSha256: z.string().regex(/^[a-f0-9]{64}$/),
      explicitUserApproval: z.literal(true), decision: z.string().min(1).max(1000),
    }),
  }, async ({ runId, designSha256, decision }) => result(await api(`/api/runs/${encodeURIComponent(runId)}/approve`, {
    method: 'POST', body: JSON.stringify({ designSha256, decision }),
  })))
  return server
}

export function serveWorkbenchMcp(serviceUrl) {
  const baseUrl = (serviceUrl || process.env.TEST_CASE_WORKBENCH_URL || 'http://127.0.0.1:8765').replace(/\/$/, '')
  serveStdio(() => buildServer(baseUrl))
  console.error(`test-case-workbench MCP server connected to ${baseUrl}`)
}
