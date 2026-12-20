import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发时前端跑在 5173 端口，后端跑在 8000 端口。
// 以 /api 开头的请求（包括终端用的 WebSocket）都转给后端。
// 这样在浏览器看来前后端是同一个地址，登录 Cookie 才能正常工作。
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', ws: true },
    },
  },
})
