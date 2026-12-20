<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useNarrow } from '../composables/useNarrow'
import { useUserStore } from '../stores/user'
import MissedTasksDialog from '../components/MissedTasksDialog.vue'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const narrow = useNarrow()
const folded = ref(false)

const menus = [
  { path: '/', title: '工作台', icon: 'Odometer' },
  { path: '/hosts', title: '主机管理', icon: 'Monitor' },
  { path: '/tasks', title: '定时任务', icon: 'Timer' },
  { path: '/logs', title: '操作记录', icon: 'List' },
]

// 当前页面在菜单里对应哪一项。改密码页不在菜单里，所以不高亮任何一项
const active = computed(() =>
  menus.some((item) => item.path === route.path) ? route.path : '',
)

function onCommand(command) {
  if (command === 'password') router.push({ name: 'password' })
  if (command === 'logout') logout()
}

async function logout() {
  try {
    await ElMessageBox.confirm('确定要退出登录吗？', '提示', {
      confirmButtonText: '退出登录',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  await store.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="shell" :class="{ 'shell--narrow': narrow }">
    <!-- 宽屏：左侧导航栏 -->
    <aside v-if="!narrow" class="sidebar" :class="{ 'sidebar--folded': folded }">
      <div class="brand">
        <el-icon :size="22"><Cpu /></el-icon>
        <span v-if="!folded">运维工作台</span>
      </div>
      <el-menu
        :default-active="active"
        router
        :collapse="folded"
        :collapse-transition="false"
        class="sidebar__menu"
      >
        <el-menu-item v-for="item in menus" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <template #title>{{ item.title }}</template>
        </el-menu-item>
      </el-menu>
      <button class="sidebar__fold" type="button" @click="folded = !folded">
        <el-icon :size="18"><Expand v-if="folded" /><Fold v-else /></el-icon>
      </button>
    </aside>

    <div class="body">
      <header class="topbar">
        <span class="topbar__title">{{ route.meta.title }}</span>
        <div class="topbar__right">
          <el-button
            v-if="narrow"
            text
            aria-label="修改密码"
            @click="router.push({ name: 'password' })"
          >
            <el-icon :size="18"><Key /></el-icon>
          </el-button>
          <el-dropdown v-else @command="onCommand">
            <span class="topbar__user">
              <el-icon><User /></el-icon>
              {{ store.user?.username }}
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>
      <main class="content">
        <router-view />
      </main>
    </div>

    <!-- 窄屏：底部导航栏 -->
    <nav v-if="narrow" class="tabbar">
      <router-link
        v-for="item in menus"
        :key="item.path"
        :to="item.path"
        class="tabbar__item"
        :class="{ 'is-active': active === item.path }"
      >
        <el-icon :size="20"><component :is="item.icon" /></el-icon>
        <span>{{ item.title }}</span>
      </router-link>
      <button class="tabbar__item" type="button" @click="logout">
        <el-icon :size="20"><SwitchButton /></el-icon>
        <span>退出</span>
      </button>
    </nav>

    <!-- 有到点时没执行的定时任务，登录后弹窗提醒 -->
    <MissedTasksDialog />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
}

.sidebar {
  display: flex;
  flex-direction: column;
  flex: none;
  width: 220px;
  height: 100vh;
  position: sticky;
  top: 0;
  background: var(--sidebar-bg);
  color: var(--sidebar-text);
  transition: width 0.2s;
}
.sidebar--folded {
  width: 64px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 56px;
  padding: 0 20px;
  overflow: hidden;
  white-space: nowrap;
  color: #fff;
  font-size: 16px;
  font-weight: 600;
}

.sidebar__menu {
  flex: 1;
  border-right: none;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #c8d3e0;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.08);
  --el-menu-active-color: #ffffff;
}
.sidebar__menu :deep(.el-menu-item.is-active) {
  background: var(--el-color-primary);
}

.sidebar__fold {
  height: 48px;
  border: none;
  background: transparent;
  color: var(--sidebar-text);
  cursor: pointer;
}
.sidebar__fold:hover {
  color: #fff;
}

.body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 20px;
  background: #fff;
  border-bottom: 1px solid #ebeef5;
}
.topbar__title {
  font-size: 16px;
  font-weight: 600;
}
.topbar__user {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: #606266;
  outline: none;
}

.content {
  flex: 1;
}
.shell--narrow .content {
  padding-bottom: calc(56px + env(safe-area-inset-bottom));
}

.tabbar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 20;
  display: flex;
  height: calc(56px + env(safe-area-inset-bottom));
  padding-bottom: env(safe-area-inset-bottom);
  background: #fff;
  border-top: 1px solid #ebeef5;
}
.tabbar__item {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  border: none;
  background: none;
  color: #606266;
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
}
.tabbar__item.is-active,
.tabbar__item.router-link-exact-active {
  color: var(--el-color-primary);
}
</style>
