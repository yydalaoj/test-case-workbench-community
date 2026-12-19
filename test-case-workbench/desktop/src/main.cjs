const { app, BrowserWindow, dialog, Menu, shell } = require('electron')
const { execFile } = require('node:child_process')
const { promisify } = require('node:util')
const fs = require('node:fs')
const path = require('node:path')

const execute = promisify(execFile)

function runtimeEnvironment() {
  const dataRoot = process.env.WORKBENCH_DATA_ROOT || path.join(app.getPath('userData'), 'data')
  return { ...process.env, WORKBENCH_DATA_ROOT: dataRoot }
}

function sourceRoot() {
  return path.resolve(__dirname, '../..')
}

function runtimeCommand(arguments_) {
  if (app.isPackaged) {
    const executable = process.platform === 'win32' ? 'ai-test-case-workbench-tool.exe' : 'ai-test-case-workbench-tool'
    return { command: path.join(process.resourcesPath, 'runtime', 'ai-test-case-workbench-tool', executable), args: arguments_ }
  }
  const root = sourceRoot()
  const python = process.platform === 'win32'
    ? path.join(root, '.venv', 'Scripts', 'python.exe')
    : path.join(root, '.venv', 'bin', 'python')
  return { command: python, args: [path.join(root, 'backend', 'runtime_entry.py'), ...arguments_] }
}

async function manageBackend(action) {
  const { command, args } = runtimeCommand([action])
  const { stdout } = await execute(command, args, { env: runtimeEnvironment(), windowsHide: true, timeout: 40000 })
  return stdout.trim()
}

async function createWindow() {
  // Use the same identity checks and detached lifecycle as CLI/MCP clients.
  const serviceUrl = await manageBackend('start')
  const window = new BrowserWindow({
    width: 1440,
    height: 940,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    title: 'AI Test Case Workbench Community',
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  })
  const visible = new Promise(resolve => {
    window.once('ready-to-show', () => { window.show(); resolve() })
  })
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) shell.openExternal(url)
    return { action: 'deny' }
  })
  window.webContents.on('will-navigate', (event, url) => {
    if (new URL(url).origin !== new URL(serviceUrl).origin) event.preventDefault()
  })
  await window.loadURL(serviceUrl)
  if (process.env.WORKBENCH_DESKTOP_SMOKE === '1') {
    let visibilityTimer
    try {
      await Promise.race([visible, new Promise((_, reject) => {
        visibilityTimer = setTimeout(() => reject(new Error('Window never became ready-to-show')), 15000)
      })])
    } finally { clearTimeout(visibilityTimer) }
    const ready = await window.webContents.executeJavaScript(`new Promise(resolve => {
      const deadline = Date.now() + 15000;
      const check = () => {
        if (document.querySelector('#root')?.textContent.trim()) {
          resolve(typeof window.require === 'undefined');
        } else if (Date.now() > deadline) { resolve(false); }
        else { setTimeout(check, 100); }
      }; check();
    })`)
    const checks = { renderedAndIsolated: ready, visible: window.isVisible(), sandbox: window.webContents.getLastWebPreferences().sandbox }
    if (!Object.values(checks).every(Boolean)) {
      throw new Error(`Packaged GUI checks failed: ${JSON.stringify(checks)}`)
    }
    console.log('DESKTOP_GUI_SMOKE_OK')
    app.quit()
  }
}

async function start() {
  // Keep model settings, browser storage and runs separate from other editions.
  const profile = process.env.WORKBENCH_DATA_ROOT
    ? path.join(path.resolve(process.env.WORKBENCH_DATA_ROOT), 'desktop-profile')
    : path.join(app.getPath('appData'), 'AI Test Case Workbench Community')
  fs.mkdirSync(profile, { recursive: true })
  app.setPath('userData', profile)
  await app.whenReady()
  // Role-based view items own Cmd/Ctrl+R, 0, + and - and would shadow the mind-map shortcuts.
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: '工作台', submenu: [
      { label: '停止后台服务并退出', click: async () => {
        try { await manageBackend('stop'); app.quit() }
        catch (error) { dialog.showErrorBox('后台服务未停止', error.stderr || error.message) }
      } },
      { role: 'quit', label: '退出窗口（后台任务继续）' },
    ] },
    { role: 'editMenu' },
    { label: '视图', submenu: [
      { label: '强制重新加载界面', accelerator: 'CmdOrCtrl+Shift+R', click: () => BrowserWindow.getFocusedWindow()?.webContents.reloadIgnoringCache() },
      { role: 'toggleDevTools' },
      { type: 'separator' },
      { role: 'togglefullscreen' },
    ] },
    { role: 'windowMenu' },
  ]))
  await createWindow()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow().catch(showFatalError)
  })
}

function showFatalError(error) {
  const message = error.stderr || error.message || String(error)
  if (process.env.WORKBENCH_DESKTOP_SMOKE === '1') console.error(message)
  else dialog.showErrorBox('AI Test Case Workbench 启动失败', message)
  app.exit(1)
}

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
process.on('SIGINT', () => app.exit(0))
process.on('SIGTERM', () => app.exit(0))

start().catch(showFatalError)
