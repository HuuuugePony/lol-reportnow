const id = 'phone-report'
let files

export function init({ fs }) {
  files = fs
}

async function readJSON(name) {
  try {
    if (files) return JSON.parse(await files.read(name))
    if (name === 'status.json') {
      const url = new URL(name, import.meta.url)
      url.searchParams.set('t', Date.now())
      const response = await fetch(url)
      return response.ok ? await response.json() : null
    }
  } catch {
    return null
  }
}

const messages = {
  disabled: '自动启动已关闭',
  waiting: '后台已就绪，等待对局',
  running: '战报正在运行',
  reconnecting: '对局数据暂时断开，等待恢复',
  replay: '复盘时段，战报暂时保留',
  bind_error: '战报无法监听，请检查端口是否已被占用及网卡地址是否可用',
  settings_error: '设置无效，请检查端口或免 PIN 启动参数',
  updating: '正在应用设置',
}

async function showStatus() {
  const status = await readJSON('status.json')
  const age = Date.now() / 1000 - status?.updated
  if (!(age >= 0 && age < 15) || !Object.hasOwn(messages, status.state)) {
    Toast.info('未收到后台状态，请运行 Windows 战报后台。')
    return
  }
  let message = messages[status.state]
  if (/^http:\/\/(?:[0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{1,5}\/$/.test(status.url)) {
    message += status.lan ? '。手机地址 ' : '。本机地址 '
    message += status.url
    if (status.lan && !status.no_pin) message += '，PIN 见电脑上的独立窗口。'
  }
  if (status.no_pin) message += ' 同一网络的任何设备均可读取战报和历史。'
  if (!files) message += ' 大厅按 F6 打开手机战报设置，也可使用 Windows 开始菜单快捷方式。'
  Toast.info(message, { duration: 12000 })
}

export async function load() {
  if (!files || !globalThis.Settings) {
    globalThis.CommandBar?.addAction({
      name: '手机战报 · 查看状态和地址',
      perform: showStatus,
    })
    return
  }
  const stored = await readJSON('settings.json')
  const state = { enabled: stored?.enabled === true,
    mode: stored?.mode ?? 'local', port: stored?.port ?? 8765 }
  let pending = Promise.resolve()
  Settings.register({
    id,
    name: '手机战报',
    state,
    schema: {
      enabled: { type: 'boolean', label: '对局开始时自动启动手机战报', default: false },
      mode: {
        type: 'select', label: '访问方式', default: 'local',
        options: [
          { value: 'local', label: '仅本机' },
          { value: 'pin', label: '可信局域网 · PIN 登录' },
          { value: 'no_pin', label: '可信局域网 · 免 PIN' },
        ],
      },
      notice: { type: 'note', text: '免 PIN 时同一网络的任何设备均可读取战报和历史。后台须明确启用免 PIN。' },
      port: { type: 'number', label: '端口', min: 1, max: 65535, step: 1, default: 8765 },
      status: { type: 'action', label: '查看服务状态和地址', perform: showStatus },
    },
    onChange({ enabled, mode, port }) {
      if (!['local', 'pin', 'no_pin'].includes(mode) ||
          !Number.isInteger(port) || port < 1 || port > 65535) {
        Toast.error('请输入 1 至 65535 的端口，并选择访问方式。')
        return
      }
      const content = JSON.stringify({ enabled: enabled === true, mode, port })
      pending = pending.then(async () => {
        if (!await files.write('settings.json', content)) {
          throw new Error('settings write failed')
        }
      }).catch(() => Toast.error('无法保存自动启动开关，请检查插件目录权限。'))
      return pending
    },
  })
  globalThis.CommandBar?.addAction({
    name: '手机战报设置',
    perform: () => Settings.open(id),
  })
}
