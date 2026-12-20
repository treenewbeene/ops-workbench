/** 把后端给的 UTC 时间转成本地时间显示 */
export function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString('zh-CN', { hour12: false })
}

/** 同上，但只精确到分钟。表格里空间不够时用 */
export function formatMinute(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

/** 把一条操作记录的附加信息整理成一句话 */
export function describeDetail(item) {
  const detail = item?.detail
  if (!detail) return ''
  const parts = []
  if (detail.name) {
    parts.push(detail.address ? `${detail.name}（${detail.address}）` : detail.name)
  }
  if (detail.from && detail.to) parts.push(`“${detail.from}”改为“${detail.to}”`)
  if (detail.target) parts.push(`在${detail.target}执行`)
  if (typeof detail.enabled === 'boolean') parts.push(detail.enabled ? '已启用' : '已停用')
  if (typeof detail.tasks_disabled === 'number' && detail.tasks_disabled > 0) {
    parts.push(`${detail.tasks_disabled} 个定时任务随之停用`)
  }
  if (typeof detail.ok === 'boolean') parts.push(detail.ok ? '成功' : '失败')
  if (typeof detail.latency_ms === 'number') parts.push(`延迟 ${detail.latency_ms} 毫秒`)
  if (detail.path) parts.push(detail.path)
  if (detail.keyword) parts.push(`关键字“${detail.keyword}”`)
  if (detail.message) parts.push(detail.message)
  if (typeof detail.seconds === 'number') parts.push(`时长 ${detail.seconds} 秒`)
  return parts.join('，')
}

/** 一次执行的状态：显示的文字和标签颜色 */
const RUN_STATUS = {
  running: { label: '执行中', type: 'primary' },
  success: { label: '成功', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  error: { label: '出错', type: 'danger' },
  timeout: { label: '超时', type: 'warning' },
  missed: { label: '未执行', type: 'info' },
}

/** 状态代码 → { label, type }。不认识的状态原样显示 */
export function runStatus(status) {
  return RUN_STATUS[status] || { label: status || '—', type: 'info' }
}

/** 执行是怎么触发的 */
export function describeTrigger(trigger) {
  if (trigger === 'manual') return '手动'
  if (trigger === 'schedule') return '定时'
  return trigger || '—'
}

/** 耗时：不到一秒写成“320 毫秒”，不到一分钟写成“4.5 秒”，更长的写成“1 分 20 秒” */
export function formatDuration(ms) {
  if (ms == null) return ''
  if (ms < 1000) return `${ms} 毫秒`
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds.toFixed(1)} 秒`
  return `${Math.floor(seconds / 60)} 分 ${Math.round(seconds % 60)} 秒`
}

/** 文件大小：字节 → “512 字节”“1.2 KB”“3.4 MB” */
export function formatFileSize(bytes) {
  if (bytes == null) return ''
  if (bytes < 1024) return `${bytes} 字节`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** 任务在哪里执行 */
export function describeTarget(task) {
  if (task.target === 'local') return '本机'
  return task.host_name || '主机已删除'
}

/** 监测间隔：把秒数写成“每隔 30 秒”“每隔 1 分钟”“每隔 2 小时” */
export function formatInterval(seconds) {
  if (seconds == null) return ''
  if (seconds < 60) return `每隔 ${seconds} 秒`
  if (seconds % 3600 === 0) return `每隔 ${seconds / 3600} 小时`
  const minutes = seconds / 60
  return `每隔 ${Number.isInteger(minutes) ? minutes : minutes.toFixed(1)} 分钟`
}

/** 监测项现在的状态：显示的文字和标签颜色。连续失败满 3 次才算“不通” */
export function monitorStatus(monitor) {
  if (monitor.status === 'up') return { label: '正常', type: 'success' }
  if (monitor.status === 'down') return { label: '不通', type: 'danger' }
  if (monitor.consecutive_failures > 0) {
    return { label: `失败 ${monitor.consecutive_failures}/3`, type: 'warning' }
  }
  return { label: '未检测', type: 'info' }
}
