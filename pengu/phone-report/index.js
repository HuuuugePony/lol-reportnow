const id = 'phone-report'
let files

export function init({ fs }) {
  files = fs
}

async function readJSON(name) {
  try {
    return JSON.parse(await files.read(name))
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
  Toast.info(message, { duration: 12000 })
}

export async function load() {
  if (!files || !globalThis.Settings || !globalThis.Toast) return
  const state = { enabled: (await readJSON('settings.json'))?.enabled === true }
  let pending = Promise.resolve()
  Settings.register({
    id,
    name: '手机战报',
    state,
    schema: {
      enabled: { type: 'boolean', label: '对局开始时自动启动手机战报', default: false },
      status: { type: 'action', label: '查看服务状态和地址', perform: showStatus },
    },
    onChange({ enabled }) {
      const content = JSON.stringify({ enabled: enabled === true })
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
