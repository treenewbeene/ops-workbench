import axios from 'axios'

// 开发时走 Vite 的代理，打包后和后端在同一个地址下，所以用相对路径就行
const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
  withCredentials: true,
})

/** 把后端返回的错误整理成一句看得懂的提示 */
export function errorMessage(error) {
  const response = error?.response
  if (!response) {
    return error?.code === 'ECONNABORTED' ? '请求超时，请稍后重试' : '无法连接到服务器'
  }
  const detail = response.data?.detail
  if (typeof detail === 'string') return detail
  if (detail?.message) return detail.message
  if (Array.isArray(detail) && detail.length) return '填写的内容有误，请检查后重试'
  return `请求失败（${response.status}）`
}

// 登录过期（接口返回 401）时通知路由，让它带着当前地址跳回登录页
http.interceptors.response.use(
  (response) => response,
  (error) => {
    const isLogin = error?.config?.url?.endsWith('/auth/login')
    if (error?.response?.status === 401 && !isLogin) {
      window.dispatchEvent(new CustomEvent('ops:unauthorized'))
    }
    return Promise.reject(error)
  },
)

export default http
