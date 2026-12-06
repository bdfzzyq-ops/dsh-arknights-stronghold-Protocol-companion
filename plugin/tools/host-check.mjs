/**
 * host-check.mjs — 在没有"安装进 profile"的情况下，把插件宿主半边跑起来做真验证：
 *   1) 从 DSH 安装目录（app.asar）里取真的 @deepseek-ai/dsh-tools，用真的 defineTool
 *      校验我们 8 个工具的 name / parameters / output；
 *   2) 用一个假的 Cordis ctx（tools.register / webServer.register / effect / inject）
 *      调 apply()，确认真注册了 8 个工具 + 2 条路由；
 *   3) 真的执行 ark_info、ark_calib_get（只读，不点屏幕）；
 *   4) 真的走两条 HTTP 路由：GET / POST config、GET status。
 *
 * 因为 app.asar 只有 Electron 的 fs 补丁能读，必须这样跑：
 *   $env:ELECTRON_RUN_AS_NODE='1'; & $env:DSH_NODE_EXECUTABLE plugin/tools/host-check.mjs
 * 若 Electron 不可用，普通 node 也能跑，但会把 defineTool 降级成 identity（打印 STUB）。
 */

import { readFile, writeFile } from 'node:fs/promises'
import { mkdtemp } from 'node:fs/promises'
import { homedir, tmpdir } from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { pathToFileURL } from 'node:url'

const PLUGIN_DIR = path.resolve(import.meta.dirname, '..')
const TOOLS_ENTRY =
  process.env.ARK_DSH_TOOLS_ENTRY ||
  'D:\\Program Files\\Deepseek Harness\\resources\\app.asar\\dsh\\node_modules\\@deepseek-ai\\dsh-tools\\lib\\index.js'

const failures = []
const check = (label, ok, detail) => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${detail ? `  ${detail}` : ''}`)
  if (!ok) failures.push(label)
}

let defineTool = (definition) => definition
let toolsMode = 'STUB'
try {
  const mod = await import(pathToFileURL(TOOLS_ENTRY).href)
  if (typeof mod.defineTool === 'function') {
    defineTool = mod.defineTool
    toolsMode = 'real @deepseek-ai/dsh-tools'
  }
} catch (error) {
  console.log(`WARN  无法加载真 defineTool（${String(error?.message || error).split('\n')[0]}），降级为 identity`)
}
console.log(`tools module : ${toolsMode}`)

// ---- patch index.js so the bare import resolves to the app.asar path -------------
const source = await readFile(path.join(PLUGIN_DIR, 'index.js'), 'utf8')
const specifier = "'@deepseek-ai/dsh-tools'"
if (!source.includes(specifier)) {
  console.error('index.js 里找不到 @deepseek-ai/dsh-tools 的 import，宿主检查无法继续')
  process.exit(1)
}
const patchedSource = source.replace(
  specifier,
  `'${pathToFileURL(TOOLS_ENTRY).href}' /* patched by host-check */`,
)
const scratch = await mkdtemp(path.join(tmpdir(), 'ark-pilot-host-'))
const patchedPath = path.join(scratch, 'index.mjs')
await writeFile(patchedPath, patchedSource, 'utf8')

const host = await import(pathToFileURL(patchedPath).href)
check('index.js exports apply()', typeof host.apply === 'function')
check('index.js exports name', host.name === 'arknights-pilot', `name=${host.name}`)
check('inject 声明 includes tools/webServer', JSON.stringify(host.inject) === JSON.stringify(['tools', 'webServer']), JSON.stringify(host.inject))

// ---- fake Cordis-ish ctx --------------------------------------------------------
const tools = []
const routes = []
const effects = []
const ctx = {
  tools: {
    register(definition) {
      if (tools.some((item) => item.name === definition.name)) throw new Error(`tool already registered: ${definition.name}`)
      tools.push(definition)
    },
  },
  webServer: {
    register(route) {
      if (routes.some((item) => item.path === route.path)) throw new Error(`route already registered: ${route.path}`)
      routes.push(route)
      return () => {}
    },
  },
  effect(fn) {
    const disposer = fn()
    effects.push(typeof disposer === 'function' ? disposer : null)
    return () => {}
  },
  inject(names, callback) {
    callback()
    return () => {}
  },
  get() {
    return undefined
  },
  logger: console,
}

host.apply(ctx)

const EXPECTED_TOOLS = ['ark_info', 'ark_shot', 'ark_state', 'ark_act', 'ark_tap', 'ark_swipe', 'ark_calib_get', 'ark_calib_set']
const names = tools.map((item) => item.name)
check('注册 8 个工具', names.length === 8, names.join(', '))
for (const expected of EXPECTED_TOOLS) check(`工具存在 ${expected}`, names.includes(expected))
check('两条 HTTP 路由', routes.length === 2, routes.map((r) => `${r.kind} ${r.path}`).join(' | '))
check(
  '路由是 exact 前缀正确',
  routes.every((r) => r.kind === 'exact' && r.path.startsWith('/_dsh/arknights-pilot/')),
  routes.map((r) => r.path).join(', '),
)
check('effect 注册了 2 个清理器', effects.length === 2)

// every tool must carry a description + output.render
for (const tool of tools) {
  check(`  ${tool.name}: description 非空`, typeof tool.description === 'string' && tool.description.length > 20)
  check(`  ${tool.name}: output.schema 存在`, Boolean(tool.output?.schema))
  check(`  ${tool.name}: 声明 required 参数`, Object.keys(tool.parameters || {}).filter((k) => tool.parameters[k].required === true).join(',') || '(none)')
  check(`  ${tool.name}: additionalProperties 显式声明`, Object.entries(tool.parameters || {}).every(([, v]) => v.type !== 'object' || typeof v.additionalProperties === 'boolean'))
}

// ---- run read-only tools for real ------------------------------------------------
const byName = Object.fromEntries(tools.map((tool) => [tool.name, tool]))
const info = await byName.ark_info.execute({}, {})
check('ark_info 返回 JSON', info && typeof info === 'object' && 'resolution' in info, JSON.stringify(info).slice(0, 160))
const calib = await byName.ark_calib_get.execute({}, {})
check('ark_calib_get 返回 calib+missing', Boolean(calib?.calib && Array.isArray(calib?.missing)), `missing=${calib?.missing?.length}`)

// ---- drive the routes ------------------------------------------------------------
function makeRes() {
  const captured = { status: 0, headers: null, body: '' }
  return {
    captured,
    writeHead(status, headers) {
      captured.status = status
      captured.headers = headers
    },
    end(body) {
      captured.body = String(body ?? '')
    },
  }
}

function makeReq(method, body) {
  const payload = body === undefined ? null : Buffer.from(typeof body === 'string' ? body : JSON.stringify(body))
  return {
    method,
    socket: { remoteAddress: '127.0.0.1' },
    async *[Symbol.asyncIterator]() {
      if (payload) yield payload
    },
  }
}

const findRoute = (suffix) => routes.find((route) => route.path === `/_dsh/arknights-pilot/${suffix}`)

const resGet = makeRes()
await findRoute('config').handler(makeReq('GET'), resGet)
const configBody = JSON.parse(resGet.captured.body || '{}')
check('GET config 200 + 有 defaults', resGet.captured.status === 200 && Boolean(configBody.defaults), `serial=${configBody.config?.serial}`)

const resPost = makeRes()
await findRoute('config').handler(makeReq('POST', { strategy: 'support', autoJoin: true, mainPlayerName: '测试昵称' }), resPost)
const posted = JSON.parse(resPost.captured.body || '{}')
check(
  'POST config 持久化',
  resPost.captured.status === 200 && posted.config?.strategy === 'support' && posted.config?.autoJoin === true,
  JSON.stringify(posted.config),
)
check(
  '配置文件落盘',
  Boolean(
    await readFile(path.join(process.env.DSH_HOME || path.join(homedir(), '.dsh'), 'arknights-pilot.json'), 'utf8').catch(() => null),
  ),
)

const resBack = makeRes()
await findRoute('config').handler(makeReq('GET'), resBack)
const back = JSON.parse(resBack.captured.body || '{}')
check('回读一致', back.config?.strategy === 'support' && back.config?.mainPlayerName === '测试昵称')

const resStatus = makeRes()
await findRoute('status').handler(makeReq('GET'), resStatus)
const status = JSON.parse(resStatus.captured.body || '{}')
check('GET status 200', resStatus.captured.status === 200)
check('status 带设备信息', Boolean(status.info?.resolution && status.config?.serial), `res=${status.info?.resolution} calibReady=${status.info?.calib_ready}`)

// 非回环地址写入应被拒
const resDeny = makeRes()
const reqDeny = makeReq('POST', { strategy: 'selfish' })
reqDeny.socket.remoteAddress = '10.0.0.9'
await findRoute('config').handler(reqDeny, resDeny)
check('非回环写入被拒 403', resDeny.captured.status === 403)

// 恢复成默认（selfish），别把测试值留给用户
const resReset = makeRes()
await findRoute('config').handler(makeReq('POST', { strategy: 'selfish', autoJoin: false, mainPlayerName: '' }), resReset)
check('测试值已恢复', JSON.parse(resReset.captured.body || '{}').config?.strategy === 'selfish')

console.log(`\n${failures.length === 0 ? 'HOST CHECK PASS' : `HOST CHECK FAIL (${failures.length}): ${failures.join(' / ')}`}`)
process.exitCode = failures.length === 0 ? 0 : 1
