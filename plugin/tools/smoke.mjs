/**
 * smoke.mjs — 不经过 DSH 宿主，直接验证插件"工具面"所依赖的那条链路：
 * 读设置 → 用设置里的 python/repoRoot/ARK_SERIAL/ARK_ADB 跑 core/cli.py → 解析 JSON。
 *
 * 用法（node 必须能解析 ESM，Node >= 18）：
 *   node plugin/tools/smoke.mjs            # info + calib
 *   node plugin/tools/smoke.mjs --shot     # 再加一次截图（会写 shots/，不会点屏幕）
 *
 * 只跑只读命令；绝不调用 tap/swipe/act。
 */

import { execFile } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import path from 'node:path'
import process from 'node:process'

const DEFAULTS = {
  serial: '127.0.0.1:5555',
  mainPlayerName: '',
  strategy: 'selfish',
  autoJoin: false,
  repoRoot: 'D:\\卫戍协议伴侣',
  pythonPath: 'D:\\Program Files\\Python\\python.exe',
  adbPath: 'D:\\Program Files\\Netease\\MuMu\\nx_device\\15.0\\shell\\adb.exe',
}

const home = process.env.DSH_HOME?.trim() || path.join(homedir(), '.dsh')
const configPath = path.join(home, 'arknights-pilot.json')

function loadConfig() {
  try {
    return { ...DEFAULTS, ...JSON.parse(readFileSync(configPath, 'utf8')) }
  } catch {
    return { ...DEFAULTS }
  }
}

function run(cfg, args, timeoutMs = 30_000) {
  return new Promise((resolve) => {
    const cli = path.join(cfg.repoRoot, 'core', 'cli.py')
    if (!existsSync(cli)) {
      resolve({ ok: false, stderr: `missing CLI: ${cli}` })
      return
    }
    const started = Date.now()
    execFile(
      cfg.pythonPath,
      [cli, ...args],
      {
        cwd: cfg.repoRoot,
        timeout: timeoutMs,
        windowsHide: true,
        maxBuffer: 32 * 1024 * 1024,
        env: { ...process.env, ARK_SERIAL: cfg.serial, ARK_ADB: cfg.adbPath, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
      },
      (error, stdout, stderr) => {
        let json
        try {
          json = JSON.parse(String(stdout).trim())
        } catch {
          json = undefined
        }
        resolve({
          ok: !error && json !== undefined,
          ms: Date.now() - started,
          json,
          stderr: String(stderr || ''),
          error: error ? String(error.message) : null,
        })
      },
    )
  })
}

const cfg = loadConfig()
console.log('config file :', configPath, existsSync(configPath) ? '(found)' : '(defaults)')
console.log('repoRoot    :', cfg.repoRoot)
console.log('python      :', cfg.pythonPath)
console.log('serial/adb  :', cfg.serial, '/', cfg.adbPath)
console.log('strategy    :', cfg.strategy, '| autoJoin:', cfg.autoJoin, '| mainPlayerName:', JSON.stringify(cfg.mainPlayerName))

const wanted = ['info', 'calib']
if (process.argv.includes('--shot')) wanted.push('shot')

let failed = 0
for (const name of wanted) {
  const args = name === 'shot' ? ['shot', '--out', path.join(cfg.repoRoot, 'shots', 'smoke.png'), '--scale', '0.6'] : [name]
  const res = await run(cfg, args)
  const tag = res.ok ? 'OK  ' : 'FAIL'
  if (!res.ok) failed += 1
  console.log(`\n[${tag}] ${name}  ${res.ms}ms`)
  if (res.json !== undefined) console.log(JSON.stringify(res.json, null, 2))
  if (!res.ok) console.log(res.stderr.trim() || res.error || '(no stderr)')
}

console.log(failed === 0 ? '\nSMOKE PASS' : `\nSMOKE FAIL (${failed})`)
process.exitCode = failed === 0 ? 0 : 1
