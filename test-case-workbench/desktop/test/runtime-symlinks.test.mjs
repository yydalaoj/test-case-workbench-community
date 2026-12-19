import assert from 'node:assert/strict'
import { cpSync, mkdirSync, mkdtempSync, readlinkSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import test from 'node:test'
import os from 'node:os'
import path from 'node:path'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const { externalSymlinks, repairRuntimeSymlinks } = require('../scripts/runtime-symlinks.cjs')

function fixture(t) {
  const root = mkdtempSync(path.join(os.tmpdir(), 'runtime-links-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const source = path.join(root, 'source', 'runtime')
  const framework = path.join(source, 'tool', '_internal', 'Python3.framework')
  mkdirSync(path.join(framework, 'Versions', '3.9'), { recursive: true })
  writeFileSync(path.join(framework, 'Versions', '3.9', 'Python3'), 'binary')
  symlinkSync('3.9', path.join(framework, 'Versions', 'Current'), 'dir')
  symlinkSync('Versions/Current/Python3', path.join(framework, 'Python3'), 'file')
  const bundle = path.join(root, 'bundle', 'runtime')
  mkdirSync(path.dirname(bundle), { recursive: true })
  cpSync(source, bundle, { recursive: true })
  return { root, bundle, framework: path.join(bundle, 'tool', '_internal', 'Python3.framework') }
}

test('packaged runtime links stay inside the bundle after repair', t => {
  const { root, bundle, framework } = fixture(t)
  assert.ok(externalSymlinks(bundle).length >= 2)
  assert.ok(repairRuntimeSymlinks(bundle, path.join(root, 'source', 'runtime')) >= 2)
  assert.deepEqual(externalSymlinks(bundle), [])
  assert.equal(readlinkSync(path.join(framework, 'Versions', 'Current')), '3.9')
  assert.equal(readlinkSync(path.join(framework, 'Python3')), path.join('Versions', '3.9', 'Python3'))
})

test('a relative link that escapes the bundle is reported', t => {
  const { root, bundle } = fixture(t)
  repairRuntimeSymlinks(bundle, path.join(root, 'source', 'runtime'))
  symlinkSync('../../../../outside', path.join(bundle, 'escape'))
  assert.deepEqual(externalSymlinks(bundle), [path.join(bundle, 'escape')])
})
