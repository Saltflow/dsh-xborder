import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { spawnSync } from 'node:child_process'

const root = fileURLToPath(new URL('../', import.meta.url))
const packages = ['.', 'kline-board']
const names = new Set()
for (const folder of packages) {
  const directory = resolve(root, folder)
  const manifest = JSON.parse(readFileSync(resolve(directory, 'package.json'), 'utf8'))
  assert.ok(manifest.private, `${folder} must remain private`)
  assert.ok(!names.has(manifest.name), `duplicate package ${manifest.name}`)
  names.add(manifest.name)
  assert.ok(manifest.dsh?.bundle?.patch, `${folder} missing DSH patch`)
  for (const file of [manifest.dsh.bundle.patch, 'README.md', 'icon.svg', 'LICENSE']) {
    assert.ok(existsSync(resolve(directory, file)), `${folder}: missing ${file}`)
  }
  for (const file of ['index.js', 'client.js']) {
    const result = spawnSync(process.execPath, ['--check', file], { cwd: directory, stdio: 'inherit' })
    if (result.error) throw result.error
    assert.equal(result.status, 0, `${folder}/${file} syntax check failed`)
  }
  console.log(`checked ${manifest.name}@${manifest.version}`)
}
