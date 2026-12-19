// fs.cp preserves symlinks but rewrites relative links into absolute paths on
// the build machine. Re-point them at the files inside the packaged bundle.
const fs = require('node:fs')
const path = require('node:path')

const runtimeLayout = (appOutDir, platform) => platform === 'darwin'
  ? path.join(appOutDir, 'AI Test Case Workbench.app', 'Contents', 'Resources', 'runtime')
  : path.join(appOutDir, 'resources', 'runtime')

function symlinkEntries(root) {
  const links = []
  if (!fs.existsSync(root)) return links
  const walk = directory => {
    for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
      const full = path.join(directory, entry.name)
      if (entry.isSymbolicLink()) links.push(full)
      else if (entry.isDirectory()) walk(full)
    }
  }
  walk(root)
  return links
}

function externalSymlinks(root) {
  const boundary = fs.realpathSync(root) + path.sep
  return symlinkEntries(root).filter(link => {
    const target = fs.readlinkSync(link)
    if (path.isAbsolute(target)) return true
    try {
      return !fs.realpathSync(link).startsWith(boundary)
    } catch {
      return true
    }
  })
}

function repairRuntimeSymlinks(bundleRoot, sourceRoot) {
  const sourceBase = fs.realpathSync(sourceRoot)
  let repaired = 0
  for (const link of symlinkEntries(bundleRoot)) {
    const target = fs.readlinkSync(link)
    if (!path.isAbsolute(target)) continue
    const real = fs.realpathSync(path.join(sourceBase, path.relative(bundleRoot, link)))
    const relative = path.relative(sourceBase, real)
    if (relative.startsWith('..') || path.isAbsolute(relative)) {
      throw new Error(`Symlink escapes the runtime: ${link} -> ${target}`)
    }
    fs.rmSync(link, { force: true })
    fs.symlinkSync(path.relative(path.dirname(link), path.join(bundleRoot, relative)), link,
      fs.statSync(real).isDirectory() ? 'dir' : 'file')
    repaired += 1
  }
  return repaired
}

module.exports = { externalSymlinks, repairRuntimeSymlinks, runtimeLayout }
