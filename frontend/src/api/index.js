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

export const systemApi = {
  overview: () => http.get('/overview'),
}

/** 终端用的 WebSocket 地址 */
export function terminalUrl(id, rows, cols) {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${window.location.host}/api/terminals/${id}?rows=${rows}&cols=${cols}`
}
