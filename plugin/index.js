/**
 * arknights-pilot-dsh — Host half.
 *
 * Every tool here is a thin wrapper over `python core/cli.py <sub>`, run with the
 * plugin's own settings injected as environment variables (ARK_SERIAL / ARK_ADB),
 * which is how core/device.py picks them up — no file under core/ is modified.
 *
 * Settings persist in `$DSH_HOME/arknights-pilot.json` and are served to the
 * client half by two same-origin routes under `/_dsh/arknights-pilot/`.
 */

import { execFile, spawn } from 'node:child_process'
import { mkdir, readFile, stat, writeFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { homedir } from 'node:os'
import path from 'node:path'
import { defineTool } from '@deepseek-ai/dsh-tools'

export const name = 'arknights-pilot'
export const inject = ['tools', 'webServer']

/** Cordis row id (see cordis.patch.yml); kept for callers that read it off the plugin object. */
export const PLUGIN_ID = 'arknights-pilot'
export const ROUTE_BASE = '/_dsh/arknights-pilot'
export const CLI_TIMEOUT_MS = 30_000

const STRATEGIES = ['selfish', 'support']

const DEFAULTS = Object.freeze({
  serial: '127.0.0.1:5555',
  mainPlayerName: '',
  strategy: 'selfish',
  autoJoin: false,
  repoRoot: 'D:\\卫戍协议伴侣',
  pythonPath: 'D:\\Program Files\\Python\\python.exe',
  adbPath: 'D:\\Program Files\\Netease\\MuMu\\nx_device\\15.0\\shell\\adb.exe',
})

function configPath() {
  const home = process.env.DSH_HOME?.trim() || path.join(homedir(), '.dsh')
  return path.join(home, 'arknights-pilot.json')
}

function str(value, fallback) {
  const v = typeof value === 'string' ? value.trim() : ''
  return v ? v : fallback
}

function normalize(raw) {
  const input = raw && typeof raw === 'object' ? raw : {}
  const strategy = STRATEGIES.includes(input.strategy) ? input.strategy : DEFAULTS.strategy
  return {
    serial: str(input.serial, DEFAULTS.serial),
    mainPlayerName: typeof input.mainPlayerName === 'string' ? input.mainPlayerName.trim().slice(0, 64) : DEFAULTS.mainPlayerName,
    strategy,
    autoJoin: typeof input.autoJoin === 'boolean' ? input.autoJoin : DEFAULTS.autoJoin,
    repoRoot: str(input.repoRoot, DEFAULTS.repoRoot),
    pythonPath: str(input.pythonPath, DEFAULTS.pythonPath),
    adbPath: str(input.adbPath, DEFAULTS.adbPath),
  }
}

async function readConfig() {
  try {
    const text = await readFile(configPath(), 'utf8')
    return normalize(JSON.parse(text))
  } catch {
    return normalize(null)
  }
}

async function writeConfig(patch) {
  const current = await readConfig()
  const next = normalize({ ...current, ...(patch && typeof patch === 'object' ? patch : {}) })
  await mkdir(path.dirname(configPath()), { recursive: true })
  await writeFile(configPath(), `${JSON.stringify({ ...next, updatedAt: new Date().toISOString() }, null, 2)}\n`, 'utf8')
  return next
}

function stamp() {
  const d = new Date()
  const p = (n, w = 2) => String(n).padStart(w, '0')
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}-${p(d.getMilliseconds(), 3)}`
}

/** Windows-safe hard kill: SIGTERM from Node does not reach a child tree otherwise. */
function killTree(pid) {
  if (!pid) return
  if (process.platform === 'win32') {
    execFile('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true }, () => {})
    return
  }
  try {
    process.kill(pid, 'SIGKILL')
  } catch {
    /* already gone */
  }
}

function parseJsonLoose(text) {
  const trimmed = String(text || '').trim()
  if (!trimmed) return undefined
  try {
    return JSON.parse(trimmed)
  } catch {
    /* cli prints one line, but python warnings may precede it */
  }
  const lines = trimmed.split(/\r?\n/).filter((line) => line.trim())
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    const line = lines[i].trim()
    if (!line.startsWith('{') && !line.startsWith('[')) continue
    try {
      return JSON.parse(line)
    } catch {
      /* keep scanning upwards */
    }
  }
  return undefined
}

/**
 * Run one CLI subcommand. Resolves (never rejects) with
 * { ok, code, timedOut, ms, json, stdout, stderr }.
 */
function runCli(cfg, args, options = {}) {
  const timeoutMs = Number.isFinite(options.timeoutMs) ? options.timeoutMs : CLI_TIMEOUT_MS
  const cliPath = path.join(cfg.repoRoot, 'core', 'cli.py')
  const python = cfg.pythonPath
  const started = Date.now()

  return new Promise((resolve) => {
    let stdout = ''
    let stderr = ''
    let timedOut = false
    let timer = null
    let child = null
    let done = false

    const finish = (code, error) => {
      if (done) return
      done = true
      if (timer) clearTimeout(timer)
      resolve({
        ok: !error && code === 0,
        code,
        timedOut,
        ms: Date.now() - started,
        json: parseJsonLoose(stdout),
        stdout,
        stderr: error ? `${stderr}${stderr ? '\n' : ''}${error}` : stderr,
      })
    }

    if (!existsSync(cliPath)) {
      finish(null, `找不到 CLI：${cliPath}（请检查设置里的项目根目录）`)
      return
    }

    try {
      child = spawn(python, [cliPath, ...args], {
        cwd: cfg.repoRoot,
        windowsHide: true,
        env: {
          ...process.env,
          ARK_SERIAL: cfg.serial,
          ARK_ADB: cfg.adbPath,
          PYTHONIOENCODING: 'utf-8',
          PYTHONUTF8: '1',
        },
      })
    } catch (error) {
      finish(null, `启动 python 失败：${error?.message || error}`)
      return
    }

    child.stdout?.setEncoding('utf8')
    child.stderr?.setEncoding('utf8')
    child.stdout?.on('data', (chunk) => {
      stdout += chunk
    })
    child.stderr?.on('data', (chunk) => {
      stderr += chunk
    })
    child.on('error', (error) => finish(null, `python 进程错误：${error?.message || error}`))
    child.on('close', (code) => finish(code, null))

    timer = setTimeout(() => {
      timedOut = true
      killTree(child?.pid)
      // Let the close handler resolve; if the tree refuses to die, force-resolve.
      setTimeout(() => finish(null, `超时 ${timeoutMs}ms 后被中止`), 1500)
    }, timeoutMs)

    if (options.stdin !== undefined) {
      child.stdin?.end(options.stdin)
    }
  })
}

function commandLabel(args) {
  return `python core/cli.py ${args.map((a) => (/\s/.test(a) ? JSON.stringify(a) : a)).join(' ')}`
}

/** Uniform failure body: the raw stderr goes back to the model verbatim. */
function failure(args, res, extra) {
  return {
    ok: false,
    command: commandLabel(args),
    exitCode: res?.code ?? null,
    timedOut: Boolean(res?.timedOut),
    elapsedMs: res?.ms ?? null,
    stderr: String(res?.stderr || '').trim(),
    stdout: String(res?.stdout || '').trim(),
    ...extra,
  }
}

async function callCli(args, options) {
  const cfg = await readConfig()
  const res = await runCli(cfg, args, options)
  const parsed = res.json
  if (res.ok && parsed !== undefined) return { cfg, res, value: parsed }
  return { cfg, res, failure: failure(args, res) }
}

const jsonOutput = {
  schema: { type: 'json' },
  render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
}

async function toolInfo() {
  const { value, failure: failed } = await callCli(['info'])
  return value ?? failed
}

async function toolShot(args) {
  const requested = Number(args?.scale)
  const scale = Number.isFinite(requested) && requested > 0 && requested <= 1 ? requested : 0.6
  const cfg = await readConfig()
  const out = path.join(cfg.repoRoot, 'shots', `plugin-${stamp()}.png`)
  await mkdir(path.dirname(out), { recursive: true }).catch(() => {})
  const res = await runCli(cfg, ['shot', '--out', out, '--scale', String(scale)])
  if (!res.ok || !res.json) return failure(['shot', '--out', out, '--scale', String(scale)], res)
  const file = await stat(out).catch(() => null)
  return {
    path: out,
    shape: res.json.shape ?? null,
    captureMs: res.json.capture_ms ?? null,
    bytes: file?.size ?? null,
    scale,
  }
}

async function toolState() {
  const { value, failure: failed } = await callCli(['state'])
  return value ?? failed
}

async function toolAct(args) {
  const plan = args?.plan
  if (!plan || typeof plan !== 'object') {
    return { ok: false, stderr: 'plan 参数缺失：需要一个形如 {"steps":[...]} 的对象' }
  }
  const cfg = await readConfig()
  const planPath = path.join(cfg.repoRoot, 'shots', `plan-${stamp()}.json`)
  await mkdir(path.dirname(planPath), { recursive: true }).catch(() => {})
  try {
    await writeFile(planPath, `${JSON.stringify(plan, null, 2)}\n`, 'utf8')
  } catch (error) {
    return { ok: false, stderr: `写入 plan 失败：${error?.message || error}` }
  }

  const cliArgs = ['act', planPath]
  if (args?.dry === true) cliArgs.push('--dry')
  if (args?.stopOnError === true) cliArgs.push('--stop-on-error')

  const res = await runCli(cfg, cliArgs)
  if (!res.ok || !res.json) return failure(cliArgs, res, { planPath })
  return { ...res.json, planPath, dry: args?.dry === true }
}

async function toolTap(args) {
  const x = Number(args?.x)
  const y = Number(args?.y)
  if (!Number.isInteger(x) || !Number.isInteger(y)) return { ok: false, stderr: 'x/y 必须是整数像素坐标' }
  const { value, failure: failed } = await callCli(['tap', String(x), String(y)])
  return value ?? failed
}

async function toolSwipe(args) {
  const nums = ['x1', 'y1', 'x2', 'y2'].map((key) => Number(args?.[key]))
  if (!nums.every((n) => Number.isInteger(n))) return { ok: false, stderr: 'x1/y1/x2/y2 必须是整数像素坐标' }
  const cliArgs = ['swipe', ...nums.map(String)]
  const ms = Number(args?.ms)
  if (Number.isFinite(ms) && ms > 0) cliArgs.push('--ms', String(Math.round(ms)))
  const { value, failure: failed } = await callCli(cliArgs)
  return value ?? failed
}

async function toolCalibGet() {
  const { value, failure: failed } = await callCli(['calib'])
  return value ?? failed
}

async function toolCalibSet(args) {
  const key = typeof args?.path === 'string' ? args.path.trim() : ''
  const value = typeof args?.value === 'string' ? args.value.trim() : ''
  if (!key) return { ok: false, stderr: 'path 参数缺失：形如 deploy.card.slot1' }
  if (!value) return { ok: false, stderr: 'value 参数缺失：数字 / "a,b" / 字符串 / null' }
  const { value: parsed, failure: failed } = await callCli(['calib', '--set', key, value])
  return parsed ?? failed
}

function toolDefinition() {
  return [
    defineTool({
      name: 'ark_info',
      description:
        '读取本机模拟器与项目现状，只读不改：adb 路径、serial、分辨率、明日方舟是否已安装、当前前台界面、core/calib.json 是否标定完成。开始任何一次接管前先跑这个。',
      parameters: {},
      output: jsonOutput,
      execute: () => toolInfo(),
    }),
    defineTool({
      name: 'ark_shot',
      description:
        '截一张当前画面并压缩到 0.6 倍，返回 PNG 绝对路径、图像 shape（高,宽,通道）和字节数。用来看清楚现在停在哪一屏；不要用它做像素测量，测量走 calib。',
      parameters: {
        scale: { type: 'number', description: '缩放系数，默认 0.6；越小越快，看图仍够用' },
      },
      output: jsonOutput,
      execute: (args) => toolShot(args),
    }),
    defineTool({
      name: 'ark_state',
      description:
        '用模板匹配判定当前界面状态（主菜单/编队/战斗/结算等），返回命中的屏幕名与置信度。比 ark_shot 更适合判断"现在能不能操作"。',
      parameters: {},
      output: jsonOutput,
      execute: () => toolState(),
    }),
    defineTool({
      name: 'ark_act',
      description:
        '执行一份操作计划：把 plan 写到 shots/plan-<时间戳>.json 后交给 core/cli.py act。plan 形如 {"steps":[{"op":"tap","target":"..."}]}，可用 op：tap/buy/card/deploy/skill/type/state/wait/shot。资源下载期间先用 dry=true 空跑，确认步骤解析正确再真跑。',
      parameters: {
        plan: {
          type: 'object',
          additionalProperties: true,
          required: true,
          description: '{"steps":[...]}；每步 op 见 skill/SKILL.md，坐标一律走 calib 里的语义名',
        },
        dry: { type: 'boolean', description: 'true = 只解析并回显，不真的点屏幕' },
        stopOnError: { type: 'boolean', description: 'true = 任一步失败立即停止，默认继续并记录失败步' },
      },
      output: jsonOutput,
      execute: (args) => toolAct(args),
    }),
    defineTool({
      name: 'ark_tap',
      description:
        '兜底用的单点点击。少用：坐标必须来自 core/calib.json 里已标定的值（或用 ark_calib_get 读出来），不要凭 ark_shot 目测数字，否则会点到错误位置。',
      parameters: {
        x: { type: 'integer', required: true, description: '1920x1080 坐标系下的 x 像素' },
        y: { type: 'integer', required: true, description: '1920x1080 坐标系下的 y 像素' },
      },
      output: jsonOutput,
      execute: (args) => toolTap(args),
    }),
    defineTool({
      name: 'ark_swipe',
      description: '兜底用的滑动。少用：起终点同样必须来自 calib 已标定坐标，不要目测。',
      parameters: {
        x1: { type: 'integer', required: true, description: '起点 x' },
        y1: { type: 'integer', required: true, description: '起点 y' },
        x2: { type: 'integer', required: true, description: '终点 x' },
        y2: { type: 'integer', required: true, description: '终点 y' },
        ms: { type: 'integer', description: '滑动时长毫秒，默认由 CLI 决定' },
      },
      output: jsonOutput,
      execute: (args) => toolSwipe(args),
    }),
    defineTool({
      name: 'ark_calib_get',
      description: '读出 core/calib.json 全表以及还缺哪些键（missing 列表）。标定前先看缺什么。',
      parameters: {},
      output: jsonOutput,
      execute: () => toolCalibGet(),
    }),
    defineTool({
      name: 'ark_calib_set',
      description:
        '写一个标定值到 core/calib.json。path 用点号路径（如 deploy.card.slot1），value 写数字、a,b 形式的坐标对、字符串或 null。只改 JSON 数据，不改任何 py 源码。',
      parameters: {
        path: { type: 'string', required: true, description: '点号路径，例如 menu.start' },
        value: { type: 'string', required: true, description: '值：整数 / "x,y" / 字符串 / null' },
      },
      output: jsonOutput,
      execute: (args) => toolCalibSet(args),
    }),
  ]
}

/**
 * Registers the tool set, retrying only while `ctx.tools` is still coming up.
 * A schema/validation error is permanent, so it is logged once and abandoned
 * instead of looping — a silent retry loop hides malformed definitions.
 */
function registerToolWhenReady(ctx, makeDefinition) {
  const warn = (message) => {
    const line = `[arknights-pilot] ${message}`
    const logger = ctx.logger ?? console
    if (typeof logger.warn === 'function') logger.warn(line)
    else if (typeof logger.error === 'function') logger.error(line)
    else console.error(line)
  }

  const install = () => {
    try {
      const defs = makeDefinition()
      for (const def of defs) ctx.tools.register(def)
      return 'ok'
    } catch (error) {
      const message = String(error?.message || error)
      if (/already registered|duplicate/i.test(message)) return 'ok'
      return message
    }
  }

  const first = install()
  if (first === 'ok') return
  ctx.inject(['tools'], () => {
    const second = install()
    if (second === 'ok') return
    warn(`工具注册失败（不再重试，除非问题是 tools 服务未就绪）：${second}`)
    let attempts = 0
    const timer = setInterval(() => {
      attempts += 1
      const result = install()
      if (result === 'ok' || attempts > 10) {
        clearInterval(timer)
        if (result !== 'ok') warn(`工具注册最终失败：${result}`)
      }
    }, 500)
    if (typeof timer?.unref === 'function') timer.unref()
  })
}

function isLoopback(req) {
  const address = req?.socket?.remoteAddress || ''
  return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1' || address === ''
}

function sendJson(res, status, body) {
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
  })
  res.end(JSON.stringify(body))
}

async function readJsonBody(req) {
  const chunks = []
  let size = 0
  for await (const chunk of req) {
    size += chunk.length
    if (size > 64 * 1024) throw new Error('请求体过大（上限 64 KiB）')
    chunks.push(chunk)
  }
  if (!chunks.length) return {}
  const text = Buffer.concat(chunks).toString('utf8').trim()
  if (!text) return {}
  return JSON.parse(text)
}

function registerRoutes(ctx) {
  const webServer = ctx.webServer ?? ctx.get?.('webServer')
  if (!webServer?.register) return

  ctx.effect(() =>
    webServer.register({
      kind: 'exact',
      path: `${ROUTE_BASE}/config`,
      handler: async (req, res) => {
        try {
          if (req.method === 'GET') {
            sendJson(res, 200, { ok: true, config: await readConfig(), defaults: DEFAULTS, strategies: STRATEGIES })
            return
          }
          if (req.method === 'POST' || req.method === 'PUT') {
            if (!isLoopback(req)) {
              sendJson(res, 403, { ok: false, error: '只接受本机回环地址写入设置' })
              return
            }
            const patch = await readJsonBody(req)
            const config = await writeConfig(patch)
            sendJson(res, 200, { ok: true, config })
            return
          }
          res.writeHead(405, { allow: 'GET, POST' })
          res.end()
        } catch (error) {
          sendJson(res, 400, { ok: false, error: String(error?.message || error) })
        }
      },
    }),
  )

  ctx.effect(() =>
    webServer.register({
      kind: 'exact',
      path: `${ROUTE_BASE}/status`,
      handler: async (req, res) => {
        if (req.method !== 'GET') {
          res.writeHead(405, { allow: 'GET' })
          res.end()
          return
        }
        try {
          const config = await readConfig()
          const res0 = await runCli(config, ['info'])
          const info = res0.ok && res0.json ? res0.json : null
          sendJson(res, 200, {
            ok: Boolean(info),
            checkedAt: new Date().toISOString(),
            configPath: configPath(),
            config,
            info,
            error: info ? null : failure(['info'], res0),
          })
        } catch (error) {
          sendJson(res, 500, { ok: false, checkedAt: new Date().toISOString(), error: String(error?.message || error) })
        }
      },
    }),
  )
}

export function apply(ctx) {
  registerToolWhenReady(ctx, toolDefinition)
  registerRoutes(ctx)
}
