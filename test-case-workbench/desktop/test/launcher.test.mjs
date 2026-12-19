import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const source = readFileSync(fileURLToPath(new URL('../src/main.cjs', import.meta.url)), 'utf8')
const runtime = readFileSync(fileURLToPath(new URL('../../backend/runtime_entry.py', import.meta.url)), 'utf8')

test('desktop launcher keeps webview isolated and the console runtime exposes agent modes', () => {
  assert.match(source, /contextIsolation:\s*true/)
  assert.match(source, /nodeIntegration:\s*false/)
  assert.match(source, /sandbox:\s*true/)
  assert.match(source, /WORKBENCH_DATA_ROOT/)
  assert.match(runtime, /command == "mcp"/)
  assert.match(runtime, /command == "cli"/)
})

test('GUI and bundled CLI default to the same community profile', () => {
  assert.ok(source.includes("path.join(app.getPath('appData'), 'AI Test Case Workbench Community')"))
  assert.ok(source.includes("path.join(app.getPath('userData'), 'data')"))
  assert.ok(runtime.includes('base / "AI Test Case Workbench Community" / "data"'))
})

test('native menu leaves reload, zoom and center shortcuts to the mind-map canvas', () => {
  assert.doesNotMatch(source, /role: 'viewMenu'/)
  for (const role of ['reload', 'forceReload', 'resetZoom', 'zoomIn', 'zoomOut']) {
    assert.ok(!source.includes(`role: '${role}'`), role)
  }
  assert.match(source, /accelerator: 'CmdOrCtrl\+Shift\+R'/)
  assert.match(source, /role: 'editMenu'/)
})
