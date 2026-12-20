import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '../stores/user'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/LoginView.vue'),
    meta: { title: '登录' },
  },
  {
    // 带左侧导航的几个页面
    path: '/',
    component: () => import('../layouts/AppLayout.vue'),
    children: [
      {
        path: '',
        name: 'workbench',
        component: () => import('../views/WorkbenchView.vue'),
        meta: { title: '工作台' },
      },
      {
        path: 'hosts',
        name: 'hosts',
        component: () => import('../views/HostsView.vue'),
        meta: { title: '主机管理' },
      },
      {
        path: 'monitors',
        name: 'monitors',
        component: () => import('../views/MonitorView.vue'),
        meta: { title: '网络监测' },
      },
      {
        path: 'tasks',
        name: 'tasks',
        component: () => import('../views/TasksView.vue'),
        meta: { title: '定时任务' },
      },
      {
        path: 'logfiles',
        name: 'logfiles',
        component: () => import('../views/LogFilesView.vue'),
        meta: { title: '日志管理' },
      },
      {
        path: 'logs',
        name: 'logs',
        component: () => import('../views/LogsView.vue'),
        meta: { title: '操作记录' },
      },
      {
        path: 'password',
        name: 'password',
        component: () => import('../views/PasswordView.vue'),
        meta: { title: '修改密码' },
      },
    ],
  },
  {
    // 终端占满整个窗口，所以不放在带导航的布局里
    path: '/terminal/:id',
    name: 'terminal',
    component: () => import('../views/TerminalView.vue'),
    meta: { title: '终端' },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 每次切换页面前先确认登录状态，再决定放不放行
router.beforeEach(async (to) => {
  document.title = to.meta.title ? `${to.meta.title} · 运维工作台` : '运维工作台'

  const store = useUserStore()
  const user = await store.fetch()

  if (to.name === 'login') {
    if (!user) return true
    // 已经登录的人打开登录页：还需要改初始密码的送去改密码，其他人直接进工作台
    return user.must_change_password ? { name: 'password' } : { path: '/' }
  }
  if (!user) return { name: 'login', query: { redirect: to.fullPath } }
  // 还在用初始密码时，只允许访问改密码页
  if (user.must_change_password && to.name !== 'password') return { name: 'password' }
  return true
})

// 接口返回 401（登录过期）时，带着当前地址跳回登录页
window.addEventListener('ops:unauthorized', () => {
  const store = useUserStore()
  if (!store.loggedIn) return
  store.reset()
  ElMessage.warning('登录已过期，请重新登录')
  router.push({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
})

export default router
