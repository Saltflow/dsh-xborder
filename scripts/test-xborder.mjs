import { existsSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { spawnSync } from 'node:child_process'

const directory = fileURLToPath(new URL('../', import.meta.url))
const localPython = resolve(directory, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = process.env.XBORDER_TEST_PYTHON || (existsSync(localPython) ? localPython : 'python')
const env = { ...process.env, XBORDER_TEST_PYTHON: python, PYTHONUTF8: '1' }
function run(command, args) {
  const result = spawnSync(command, args, { cwd: directory, stdio: 'inherit', env })
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}
mkdirSync(resolve(directory, '.tmp'), { recursive: true })
run(python, ['-X', 'utf8', '-m', 'pytest', '--basetemp=.tmp/pytest', '-o', 'addopts=', '-q'])
run(process.execPath, ['--test', 'tests/workbench.test.mjs', 'tests/kline-board.test.mjs'])
