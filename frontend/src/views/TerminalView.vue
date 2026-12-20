<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import { errorMessage } from '../api/http'
import { hostApi, terminalUrl } from '../api'

const route = useRoute()
const router = useRouter()
const hostId = Number(route.params.id)

const host = ref(null)
const container = ref(null)
// connecting：正在连接  online：已连上  closed：远端会话结束  error：连不上
const status = ref('connecting')
const notice = ref('')

// 终端和连接对象不需要界面跟着变化，所以不用 ref
let term = null
let fit = null
let socket = null
let heartbeat = null
let observer = null

const STATUS_TEXT = { connecting: '连接中', online: '在线', closed: '已结束', error: '连接失败' }
const STATUS_TYPE = { connecting: 'info', online: 'success', closed: 'warning', error: 'danger' }

const statusText = computed(() => STATUS_TEXT[status.value])
const statusType = computed(() => STATUS_TYPE[status.value])
const overlayText = computed(() => (status.value === 'connecting' ? '正在连接…' : notice.value))
// 主机密钥和记录不一致时，提示里会出现“密钥”两个字
const keyProblem = computed(() => notice.value.includes('密钥'))

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message))
}

function fitToScreen() {
  if (!term || !fit || !container.value) return
  fit.fit()
  send({ type: 'resize', cols: term.cols, rows: term.rows })
}

function closeReason(code) {
  if (code === 4401) return '登录已过期，请重新登录'
  if (code === 4403) return '请求被拒绝'
  if (code === 1006) return '连接失败。请确认后端在运行；如果一直连不上，刷新页面重试'
  return '连接已断开'
}

function disconnect() {
  clearInterval(heartbeat)
  heartbeat = null
  if (socket) {
    socket.onclose = null
    socket.onmessage = null
    socket.close()
    socket = null
  }
}

function connect() {
  disconnect()
  status.value = 'connecting'
  notice.value = ''
  socket = new WebSocket(terminalUrl(hostId, term?.rows ?? 24, term?.cols ?? 80))

  socket.onmessage = (event) => {
    let message
    try {
      message = JSON.parse(event.data)
    } catch {
      return
    }
    if (message.type === 'data') {
      term?.write(message.data)
    } else if (message.type === 'ready') {
      status.value = 'online'
      fitToScreen()
      term?.focus()
    } else if (message.type === 'closed') {
      status.value = 'closed'
      notice.value = message.message || '远程会话已结束'
    } else if (message.type === 'error') {
      status.value = 'error'
      notice.value = message.message
    }
  }

  socket.onclose = (event) => {
    // 后端已经发来明确的错误或结束消息时，以那条消息为准
    if (status.value === 'online' || status.value === 'connecting') {
      status.value = 'error'
      notice.value = closeReason(event.code)
    }
  }

  // 每隔 30 秒发一次心跳，防止长时间没有操作时连接被网络设备掐断
  heartbeat = setInterval(() => send({ type: 'ping' }), 30000)
}

function reconnect() {
  term?.reset()
  connect()
}

function manualDisconnect() {
  disconnect()
  status.value = 'closed'
  notice.value = '已手动断开'
}

async function forgetKey() {
  try {
    await ElMessageBox.confirm(
      '只有在确认这台主机是可信的时候才清除，比如它刚刚重装了系统。清除后，下一次连接会重新记录它的密钥。',
      '清除已记录的密钥',
      { confirmButtonText: '清除并重新连接', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await hostApi.forgetKey(hostId)
    reconnect()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

onMounted(async () => {
  try {
    host.value = (await hostApi.get(hostId)).data
  } catch (error) {
    ElMessage.error(errorMessage(error))
    router.replace({ name: 'hosts' })
    return
  }

  term = new Terminal({
    cursorBlink: true,
    fontSize: 13,
    fontFamily: 'Consolas, "Courier New", "Microsoft YaHei", monospace',
    scrollback: 10000,
    theme: { background: '#141512' },
  })
  fit = new FitAddon()
  term.loadAddon(fit)
  term.open(container.value)
  // 用户敲的键盘内容，原样送给后端
  term.onData((data) => send({ type: 'input', data }))

  // 窗口大小变化（包括手机横竖屏切换）时，重新计算终端的行列数
  observer = new ResizeObserver(fitToScreen)
  observer.observe(container.value)

  await nextTick()
  fitToScreen()
  connect()
  term.focus()
})

onBeforeUnmount(() => {
  observer?.disconnect()
  disconnect()
  term?.dispose()
})
</script>

<template>
  <div class="terminal">
    <header class="terminal__bar">
      <el-button text class="terminal__back" @click="router.push({ name: 'hosts' })">
        <el-icon><ArrowLeft /></el-icon>
        <span class="terminal__back-text">主机</span>
      </el-button>
      <div class="terminal__title">
        <span class="terminal__name">{{ host?.name || '终端' }}</span>
        <span v-if="host" class="terminal__address">{{ host.address }}:{{ host.port }}</span>
      </div>
      <el-tag :type="statusType" size="small" effect="dark">{{ statusText }}</el-tag>
      <el-button v-if="status === 'online'" text class="terminal__action" @click="manualDisconnect">断开</el-button>
      <el-button v-else text class="terminal__action" @click="reconnect">重连</el-button>
    </header>

    <div ref="container" class="terminal__screen" @pointerup="term?.focus()"></div>

    <div v-if="status !== 'online'" class="terminal__overlay">
      <el-icon v-if="status === 'connecting'" class="is-loading" :size="28" color="#fff"><Loading /></el-icon>
      <p class="terminal__notice">{{ overlayText }}</p>
      <div v-if="status !== 'connecting'" class="terminal__actions">
        <el-button type="primary" @click="reconnect">重新连接</el-button>
        <el-button v-if="keyProblem" @click="forgetKey">清除已记录的密钥</el-button>
        <el-button @click="router.push({ name: 'hosts' })">返回主机列表</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.terminal {
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  background: var(--tm-terminal-bg);
  color: #e9e9e3;
}

.terminal__bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 10px;
  height: 48px;
  padding: 0 10px;
  background: #1b1c1a;
  border-bottom: 1px solid #2c2d29;
}
.terminal__back {
  color: #c9c9c2;
}
.terminal__title {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  line-height: 1.3;
}
.terminal__name {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: #fff;
  font-weight: 700;
}
.terminal__address {
  color: #9a9a93;
  font-size: 12px;
}
.terminal__action {
  color: #c9c9c2;
}

.terminal__screen {
  flex: 1;
  min-height: 0;
  padding: 6px 4px 6px 8px;
}
.terminal__screen :deep(.xterm) {
  height: 100%;
}

.terminal__overlay {
  position: absolute;
  left: 0;
  right: 0;
  top: 48px;
  bottom: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  padding: 24px;
  text-align: center;
  background: rgba(20, 21, 18, 0.92);
}
.terminal__notice {
  max-width: 520px;
  margin: 0;
  line-height: 1.7;
}

@media (max-width: 991px) {
  .terminal__back-text {
    display: none;
  }
}
</style>
