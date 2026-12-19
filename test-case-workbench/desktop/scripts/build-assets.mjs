import { existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const workbenchRoot = path.resolve(desktopRoot, '..')
const repositoryRoot = path.resolve(workbenchRoot, '..')

function run(command, args, cwd = repositoryRoot) {
  const result = spawnSync(command, args, { cwd, stdio: 'inherit', env: process.env })
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}

function findPython() {
  const candidates = [
    process.env.WORKBENCH_PYTHON,
    path.join(workbenchRoot, '.venv', 'bin', 'python'),
    path.join(workbenchRoot, '.venv', 'Scripts', 'python.exe'),
    process.platform === 'win32' ? 'python' : 'python3',
  ].filter(Boolean)
  return candidates.find(candidate => !candidate.includes(path.sep) || existsSync(candidate)) || candidates.at(-1)
}

function runNpm(args) {
  const npmCli = process.env.npm_execpath
  if (npmCli) return run(process.execPath, [npmCli, ...args])
  const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm'
  return run(npm, args)
}

runNpm(['run', 'build', '--prefix', path.join(workbenchRoot, 'frontend')])
run(findPython(), [path.join(workbenchRoot, 'scripts', 'build_desktop_backend.py')])
