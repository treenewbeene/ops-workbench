import http from './http'

// 和后端的接口一一对应。后端的接口说明可以在 /api/docs 里看到

export const authApi = {
  login: (form) => http.post('/auth/login', form),
  logout: () => http.post('/auth/logout'),
  me: () => http.get('/auth/me'),
  changePassword: (form) => http.post('/auth/password', form),
}

export const hostApi = {
  list: () => http.get('/hosts'),
  get: (id) => http.get(`/hosts/${id}`),
  create: (form) => http.post('/hosts', form),
  update: (id, form) => http.put(`/hosts/${id}`, form),
  remove: (id) => http.delete(`/hosts/${id}`),
  // 测试连接要等 SSH 握手，给它更长的时间
  test: (id) => http.post(`/hosts/${id}/test`, null, { timeout: 30000 }),
  forgetKey: (id) => http.delete(`/hosts/${id}/host-key`),
}

export const groupApi = {
  list: () => http.get('/host-groups'),
  create: (name) => http.post('/host-groups', { name }),
  rename: (id, name) => http.put(`/host-groups/${id}`, { name }),
  remove: (id) => http.delete(`/host-groups/${id}`),
}

export const logApi = {
  list: (params) => http.get('/logs', { params }),
}

export const taskApi = {
  list: () => http.get('/tasks'),
  get: (id) => http.get(`/tasks/${id}`),
  create: (form) => http.post('/tasks', form),
  update: (id, form) => http.put(`/tasks/${id}`, form),
  remove: (id) => http.delete(`/tasks/${id}`),
  // 立即执行要等命令跑完，可能比默认的 15 秒长，所以不设超时（后端自己有超时限制）
  run: (id) => http.post(`/tasks/${id}/run`, null, { timeout: 0 }),
  runs: (id, params) => http.get(`/tasks/${id}/runs`, { params }),
  // 某一条执行记录的完整内容，包括命令输出
  runDetail: (runId) => http.get(`/task-runs/${runId}`),
  missed: () => http.get('/tasks/missed'),
  ackMissed: (runIds) => http.post('/tasks/missed/ack', { run_ids: runIds || [] }),
}

export const scheduleApi = {
  // 按填写的周期，接下来几次会执行的时间
  preview: (params) => http.get('/schedule/preview', { params }),
}

export const systemApi = {
  overview: () => http.get('/overview'),
}

/** 终端用的 WebSocket 地址 */
export function terminalUrl(id, rows, cols) {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}/api/terminals/${id}?rows=${rows}&cols=${cols}`
}
