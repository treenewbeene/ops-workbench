/** 把一行日志按关键字拆成片段，命中关键字的片段标 hit=true。不用 v-html，避免把日志内容当成网页代码执行。 */
export function highlightParts(text, keyword, ignoreCase = true) {
  const line = String(text ?? '')
  const word = String(keyword ?? '').trim()
  if (!word) return [{ text: line, hit: false }]

  const haystack = ignoreCase ? line.toLowerCase() : line
  const needle = ignoreCase ? word.toLowerCase() : word
  const parts = []
  let start = 0
  let index = haystack.indexOf(needle, start)
  while (index !== -1) {
    if (index > start) parts.push({ text: line.slice(start, index), hit: false })
    parts.push({ text: line.slice(index, index + word.length), hit: true })
    start = index + word.length
    index = haystack.indexOf(needle, start)
  }
  if (start < line.length) parts.push({ text: line.slice(start), hit: false })
  if (!parts.length) return [{ text: line, hit: false }]
  return parts
}

/** 根据日志里写的级别给整行选个样式：ERROR 一类标红，WARNING 标黄 */
export function logLineLevel(line) {
  const text = String(line ?? '')
  if (/\b(ERROR|CRITICAL|FATAL|Traceback)\b/.test(text)) return 'error'
  if (/\bWARNING\b/.test(text)) return 'warning'
  return ''
}
