/** 把后端给的 UTC 时间转成本地时间显示 */
export function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString('zh-CN', { hour12: false })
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
  if (typeof detail.ok === 'boolean') parts.push(detail.ok ? '成功' : '失败')
  if (detail.message) parts.push(detail.message)
  if (typeof detail.seconds === 'number') parts.push(`时长 ${detail.seconds} 秒`)
  return parts.join('，')
}
