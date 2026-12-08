/**
 * arknights-pilot-dsh — Client half (settings page).
 *
 * Plain lazy-CJS module: no JSX, no build step. Rendered into the keyed slot
 * `plugins.bundle.config`, which DSH mounts on this bundle's card in
 * 设置 → 插件. The `key` MUST be the package name.
 *
 * State lives on the Host (`$DSH_HOME/arknights-pilot.json`) and is reached
 * through two same-origin routes registered by index.js.
 */

window.__ModuleLoader__.load({
  id: 'arknights-pilot-dsh',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    const ROUTE = '/_dsh/arknights-pilot'
    const PACKAGE = 'arknights-pilot-dsh'

    const C = {
      card: {
        background: 'var(--dsw-alias-bg-layer-1)',
        border: '1px solid var(--dsw-alias-border-l1)',
        borderRadius: 10,
        padding: '14px 16px',
      },
      head: { display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 4 },
      title: { color: 'var(--dsw-alias-label-primary)', fontSize: 14, fontWeight: 600 },
      hint: { color: 'var(--dsw-alias-label-secondary)', fontSize: 12, lineHeight: 1.6 },
      label: { color: 'var(--dsw-alias-label-secondary)', fontSize: 12, marginBottom: 4, display: 'block' },
      input: {
        background: 'var(--dsw-alias-bg-base)',
        color: 'var(--dsw-alias-label-primary)',
        border: '1px solid var(--dsw-alias-border-l1)',
        borderRadius: 6,
        padding: '6px 8px',
        fontSize: 13,
        fontFamily: 'inherit',
        width: '100%',
        boxSizing: 'border-box',
      },
      row: { display: 'grid', gap: 6, marginTop: 12 },
      twoCol: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 12 },
      pick: (active) => ({
        display: 'flex',
        gap: 8,
        alignItems: 'flex-start',
        padding: '8px 10px',
        borderRadius: 8,
        cursor: 'pointer',
        border: `1px solid ${active ? 'var(--dsw-alias-brand-primary)' : 'var(--dsw-alias-border-l1)'}`,
        background: active ? 'var(--dsw-alias-bg-layer-2)' : 'transparent',
      }),
      radio: { marginTop: 2, accentColor: 'var(--dsw-alias-brand-primary)' },
      btn: (primary, disabled) => ({
        background: primary ? 'var(--dsw-alias-button-primary-fill)' : 'var(--dsw-alias-bg-layer-2)',
        color: primary ? 'var(--dsw-alias-label-primary-foreground)' : 'var(--dsw-alias-label-primary)',
        border: primary ? 'none' : '1px solid var(--dsw-alias-border-l1)',
        borderRadius: 6,
        padding: '6px 14px',
        fontSize: 13,
        fontFamily: 'inherit',
        cursor: disabled ? 'not-allowed' : 'pointer',
        opacity: disabled ? 0.55 : 1,
      }),
      footnote: { color: 'var(--dsw-alias-label-secondary)', fontSize: 12, marginTop: 10 },
      statusGrid: { display: 'grid', gridTemplateColumns: '96px 1fr', gap: '6px 12px', fontSize: 13, marginTop: 8 },
      k: { color: 'var(--dsw-alias-label-secondary)' },
      v: { color: 'var(--dsw-alias-label-primary)', wordBreak: 'break-all' },
      ok: { color: 'var(--dsw-alias-brand-primary)' },
      muted: { color: 'var(--dsw-alias-label-secondary)' },
    }

    const STRATEGY_COPY = {
      selfish: { name: '自私', desc: '优先自己通关、抢资源，队友只在不挡路的前提下照顾' },
      support: { name: '辅助', desc: '优先给队友铺路、补位和拖延，自己收益放后面' },
    }

    async function getJson(url, init) {
      const response = await fetch(url, { cache: 'no-store', ...init })
      const text = await response.text()
      let body
      try {
        body = text ? JSON.parse(text) : {}
      } catch {
        throw new Error(`返回不是 JSON（HTTP ${response.status}）：${text.slice(0, 200)}`)
      }
      if (!response.ok) throw new Error(body?.error || `HTTP ${response.status}`)
      return body
    }

    function ArkConfigPage(props) {
      const view = props && props.view
      const translate = React.useCallback(
        (key, fallback) => {
          try {
            const value = typeof props?.t === 'function' ? props.t(key) : undefined
            return typeof value === 'string' && value && value !== key ? value : fallback
          } catch {
            return fallback
          }
        },
        [props],
      )

      const [saved, setSaved] = React.useState(null)
      const [draft, setDraft] = React.useState(null)
      const [loading, setLoading] = React.useState(true)
      const [saving, setSaving] = React.useState(false)
      const [notice, setNotice] = React.useState(null)
      const [status, setStatus] = React.useState(null)
      const [statusBusy, setStatusBusy] = React.useState(false)

      const loadConfig = React.useCallback(async () => {
        setLoading(true)
        try {
          const body = await getJson(`${ROUTE}/config`)
          setSaved(body.config)
          setDraft(body.config)
          setNotice(null)
        } catch (error) {
          setNotice({ kind: 'error', text: `读取设置失败：${String(error?.message || error)}` })
        } finally {
          setLoading(false)
        }
      }, [])

      const loadStatus = React.useCallback(async () => {
        setStatusBusy(true)
        try {
          const body = await getJson(`${ROUTE}/status`)
          setStatus(body)
        } catch (error) {
          setStatus({ ok: false, error: String(error?.message || error) })
        } finally {
          setStatusBusy(false)
        }
      }, [])

      React.useEffect(() => {
        loadConfig()
        loadStatus()
      }, [loadConfig, loadStatus])

      if (view === 'summary') return null

      const dirty = Boolean(draft && saved && JSON.stringify(draft) !== JSON.stringify(saved))

      const patch = (field, value) => {
        setDraft((current) => ({ ...(current || {}), [field]: value }))
        setNotice(null)
      }

      const save = async () => {
        if (!draft || saving) return
        setSaving(true)
        try {
          const body = await getJson(`${ROUTE}/config`, {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({
              serial: draft.serial,
              mainPlayerName: draft.mainPlayerName,
              strategy: draft.strategy,
              autoJoin: draft.autoJoin,
              repoRoot: draft.repoRoot,
              pythonPath: draft.pythonPath,
              adbPath: draft.adbPath,
            }),
          })
          setSaved(body.config)
          setDraft(body.config)
          setNotice({ kind: 'ok', text: '已保存到本机插件配置' })
          loadStatus()
        } catch (error) {
          setNotice({ kind: 'error', text: `保存失败：${String(error?.message || error)}` })
        } finally {
          setSaving(false)
        }
      }

      const info = status && status.ok ? status.info : null
      const missing = info && Array.isArray(info.calib_missing) ? info.calib_missing : []
      const resolution = info && Array.isArray(info.resolution) ? `${info.resolution[0]}×${info.resolution[1]}` : null

      const field = (labelText, keyName, options) =>
        h(
          'label',
          { style: C.row },
          h('span', { style: C.label }, labelText),
          h('input', {
            style: C.input,
            type: 'text',
            value: draft?.[keyName] ?? '',
            placeholder: options?.placeholder || '',
            spellCheck: false,
            onChange: (event) => patch(keyName, event.target.value),
          }),
        )

      return h(
        'div',
        { style: { display: 'grid', gap: 12 } },

        h(
          'section',
          { style: C.card },
          h(
            'div',
            { style: C.head },
            h('span', { style: C.title }, translate('ui.section.connection', '连接与身份')),
            h('span', { style: C.hint }, loading ? '读取中…' : `${PACKAGE}`),
          ),
          h(
            'p',
            { style: C.hint },
            '只保存本机模拟器的连接方式与偏好，不保存账号、密码或验证码；插件不调用任何登录接口。',
          ),
          field('adb serial', 'serial', { placeholder: '127.0.0.1:5555' }),
          field('主账号游戏昵称', 'mainPlayerName', { placeholder: '例如 你的昵称（用于认人，可留空）' }),
          h(
            'div',
            { style: C.twoCol },
            h(
              'div',
              null,
              h('span', { style: C.label }, translate('ui.field.strategy', '策略倾向')),
              h(
                'div',
                { style: { display: 'grid', gap: 8 } },
                ['selfish', 'support'].map((value) =>
                  h(
                    'label',
                    { key: value, style: C.pick(draft?.strategy === value) },
                    h('input', {
                      type: 'radio',
                      name: 'ark-strategy',
                      style: C.radio,
                      checked: draft?.strategy === value,
                      onChange: () => patch('strategy', value),
                    }),
                    h(
                      'span',
                      null,
                      h('span', { style: { ...C.v, display: 'block', fontSize: 13 } }, `${STRATEGY_COPY[value].name}（${value}）`),
                      h('span', { style: { ...C.hint, display: 'block' } }, STRATEGY_COPY[value].desc),
                    ),
                  ),
                ),
              ),
              h('p', { style: C.footnote }, '只存值：模型据此读 skill/strategies/<strategy>.md，插件本身不解析打法。'),
            ),
            h(
              'div',
              null,
              h('span', { style: C.label }, translate('ui.field.autoJoin', '开局')),
              h(
                'label',
                { style: C.pick(Boolean(draft?.autoJoin)) },
                h('input', {
                  type: 'checkbox',
                  style: C.radio,
                  checked: Boolean(draft?.autoJoin),
                  onChange: (event) => patch('autoJoin', Boolean(event.target.checked)),
                }),
                h(
                  'span',
                  null,
                  h('span', { style: { ...C.v, display: 'block', fontSize: 13 } }, '开房后自动加入'),
                  h('span', { style: { ...C.hint, display: 'block' } }, '开启后模型会在开房流程里自动点加入；需要 calib 里加入按钮已标定。'),
                ),
              ),
            ),
          ),
          h(
            'details',
            { style: { marginTop: 12 } },
            h('summary', { style: { ...C.hint, cursor: 'pointer' } }, '高级：路径（一般不用改）'),
            field('项目根目录', 'repoRoot', { placeholder: 'D:\\卫戍协议伴侣' }),
            field('python 解释器', 'pythonPath', { placeholder: 'D:\\Program Files\\Python\\python.exe' }),
            field('adb 可执行文件', 'adbPath', { placeholder: 'D:\\Program Files\\Netease\\MuMu\\nx_device\\15.0\\shell\\adb.exe' }),
          ),
          h(
            'div',
            { style: { display: 'flex', alignItems: 'center', gap: 12, marginTop: 14, flexWrap: 'wrap' } },
            h(
              'button',
              {
                type: 'button',
                style: C.btn(true, saving || !dirty),
                disabled: saving || !dirty,
                onClick: save,
              },
              saving ? '保存中…' : '保存设置',
            ),
            h(
              'button',
              {
                type: 'button',
                style: C.btn(false, false),
                onClick: () => {
                  setDraft(saved)
                  setNotice(null)
                },
              },
              '撤销改动',
            ),
            notice
              ? h('span', { style: { ...C.hint, color: notice.kind === 'error' ? 'var(--dsw-alias-label-primary)' : 'var(--dsw-alias-brand-primary)' } }, notice.text)
              : null,
          ),
        ),

        h(
          'section',
          { style: C.card },
          h(
            'div',
            { style: C.head },
            h('span', { style: C.title }, translate('ui.section.status', '当前状态')),
            h(
              'button',
              { type: 'button', style: { ...C.btn(false, statusBusy), padding: '4px 10px' }, disabled: statusBusy, onClick: loadStatus },
              statusBusy ? '检测中…' : '刷新',
            ),
          ),
          h(
            'p',
            { style: C.hint },
            '只读面板：执行 core/cli.py info，看设备与标定是否就绪；不会点击屏幕。',
          ),
          status === null
            ? h('p', { style: C.hint }, '检测中…')
            : status.ok && info
              ? h(
                  'div',
                  { style: C.statusGrid },
                  h('span', { style: C.k }), h('span', { style: C.v }),
                  h('span', { style: C.k }, '分辨率'),
                  h('span', { style: C.v }, resolution || '未知'),
                  h('span', { style: C.k }, '连接'),
                  h('span', { style: C.v }, `${info.serial || '—'} · ${info.adb || '—'}`),
                  h('span', { style: C.k }, '游戏'),
                  h(
                    'span',
                    { style: C.v },
                    info.arknights_installed ? h('span', { style: C.ok }, '已安装') : h('span', { style: C.muted }, '未检测到'),
                    h('span', { style: C.muted }, ' · 前台：'),
                    h('span', { style: C.muted }, String(info.foreground || '未知').slice(0, 120)),
                  ),
                  h('span', { style: C.k }, 'calib'),
                  h(
                    'span',
                    { style: C.v },
                    info.calib_ready
                      ? h('span', { style: C.ok }, '标定完成')
                      : h('span', { style: C.muted }, `未完成（缺 ${missing.length} 项）`),
                    missing.length
                      ? h('span', { style: C.muted }, `：${missing.slice(0, 6).join(', ')}${missing.length > 6 ? ' …' : ''}`)
                      : null,
                  ),
                  h('span', { style: C.k }, '检测时间'),
                  h('span', { style: C.v }, String(status.checkedAt || '').replace('T', ' ').slice(0, 19)),
                )
              : h(
                  'div',
                  null,
                  h('p', { style: { ...C.hint, color: 'var(--dsw-alias-label-primary)' } }, '检测失败'),
                  h(
                    'pre',
                    { style: { ...C.hint, whiteSpace: 'pre-wrap', margin: 0 } },
                    String(status?.error?.stderr || status?.error?.message || status?.error || '未知错误').slice(0, 800),
                  ),
                ),
        ),
      )
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.slots.inject('plugins.bundle.config', () =>
          ctx.slots.register(
            {
              name: 'plugins.bundle.config',
              key: PACKAGE,
              locale: 'arknightsPilot',
            },
            ArkConfigPage,
          ),
        )
      },
    }
  },
})
