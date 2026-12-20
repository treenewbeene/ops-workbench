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
// 手机上底部导航只放常用的 4 个，其余的收进「更多」弹出菜单
const moreOpen = ref(false)

const menus = [
  { path: '/', title: '工作台', icon: 'Odometer' },
  { path: '/hosts', title: '主机管理', icon: 'Monitor' },
  { path: '/monitors', title: '网络监测', icon: 'DataLine' },
  { path: '/tasks', title: '定时任务', icon: 'Timer' },
  { path: '/logfiles', title: '日志管理', icon: 'Document' },
  { path: '/logs', title: '操作记录', icon: 'List' },
]
const primaryMenus = menus.slice(0, 4)
const moreMenus = menus.slice(4)

// 当前页面在菜单里对应哪一项。改密码页不在菜单里，所以不高亮任何一项
const active = computed(() =>
  menus.some((item) => item.path === route.path) ? route.path : '',
)
// 手机底部「更多」的高亮：当前在更多菜单里的页面，或者改密码页
const moreActive = computed(
  () => moreMenus.some((item) => item.path === route.path) || route.name === 'password',
)

function goFromMore(path) {
  moreOpen.value = false
  router.push(path)
}

function logoutFromMore() {
  moreOpen.value = false
  logout()
}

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
        <el-dropdown v-if="!narrow" @command="onCommand">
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
      </header>
      <main class="content">
        <router-view />
      </main>
    </div>

    <!-- 窄屏：底部导航栏。只放 4 个常用页面 + 更多 -->
    <nav v-if="narrow" class="tabbar" aria-label="底部导航">
      <router-link
        v-for="item in primaryMenus"
        :key="item.path"
        :to="item.path"
        class="tabbar__item"
        :class="{ 'is-active': active === item.path }"
      >
        <el-icon :size="20"><component :is="item.icon" /></el-icon>
        <span>{{ item.title }}</span>
      </router-link>
      <button
        class="tabbar__item"
        type="button"
        :class="{ 'is-active': moreActive }"
        aria-label="更多"
        @click="moreOpen = true"
      >
        <el-icon :size="20"><MoreFilled /></el-icon>
        <span>更多</span>
      </button>
    </nav>

    <!-- 手机上点「更多」弹出来的菜单：其余页面和账号操作 -->
    <el-drawer
      v-if="narrow"
      v-model="moreOpen"
      direction="btt"
      size="auto"
      :with-header="false"
      class="more-drawer"
    >
      <div class="more-sheet">
        <div class="more-sheet__handle" aria-hidden="true" />
        <button
          v-for="item in moreMenus"
          :key="item.path"
          type="button"
          class="more-sheet__item"
          :class="{ 'is-active': route.path === item.path }"
          @click="goFromMore(item.path)"
        >
          <el-icon :size="18"><component :is="item.icon" /></el-icon>
          <span>{{ item.title }}</span>
          <span class="more-sheet__arrow" aria-hidden="true">›</span>
        </button>
        <div class="more-sheet__divider" />
        <button type="button" class="more-sheet__item" @click="goFromMore('/password')">
          <el-icon :size="18"><Key /></el-icon>
          <span>修改密码</span>
          <span class="more-sheet__arrow" aria-hidden="true">›</span>
        </button>
        <button
          type="button"
          class="more-sheet__item more-sheet__item--danger"
          @click="logoutFromMore"
        >
          <el-icon :size="18"><SwitchButton /></el-icon>
          <span>退出登录</span>
          <span class="more-sheet__arrow" aria-hidden="true">›</span>
        </button>
      </div>
    </el-drawer>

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
  font-weight: 700;
  letter-spacing: 0.02em;
}
.brand .el-icon {
  color: var(--tm-accent);
}

.sidebar__menu {
  flex: 1;
  border-right: none;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #c9c9c2;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.06);
  --el-menu-active-color: #ffffff;
}
.sidebar__menu :deep(.el-menu-item) {
  font-weight: 500;
}
.sidebar__menu :deep(.el-menu-item.is-active) {
  background: rgba(245, 145, 69, 0.16);
  box-shadow: inset 3px 0 0 var(--tm-accent);
  color: #fff;
  font-weight: 700;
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
  border-bottom: 1px solid var(--tm-border);
}
.topbar__title {
  color: var(--tm-fg);
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.topbar__user {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: var(--tm-fg-soft);
  font-weight: 500;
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
  border-top: 1px solid var(--tm-border);
}
.tabbar__item {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-width: 0;
  padding: 4px 0;
  border: none;
  background: none;
  color: var(--tm-muted);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.2;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.tabbar__item.is-active,
.tabbar__item.router-link-exact-active {
  color: var(--tm-accent-ink);
  font-weight: 700;
}
.tabbar__item.is-active::before,
.tabbar__item.router-link-exact-active::before {
  content: '';
  position: absolute;
  top: 0;
  left: 50%;
  width: 22px;
  height: 2px;
  border-radius: 1px;
  background: var(--tm-accent);
  transform: translateX(-50%);
}

/* 「更多」弹出菜单 */
.more-sheet {
  padding: 6px 12px calc(10px + env(safe-area-inset-bottom));
}
.more-sheet__handle {
  width: 36px;
  height: 4px;
  margin: 2px auto 10px;
  border-radius: 2px;
  background: #cfcfc8;
}
.more-sheet__item {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 14px 8px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--tm-fg);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.more-sheet__item .el-icon {
  color: var(--tm-muted);
}
.more-sheet__item:active {
  background: #f3f3ef;
}
.more-sheet__item.is-active {
  color: var(--tm-accent-ink);
}
.more-sheet__item.is-active .el-icon {
  color: var(--tm-accent-ink);
}
.more-sheet__item--danger,
.more-sheet__item--danger .el-icon {
  color: var(--tm-danger);
}
.more-sheet__arrow {
  margin-left: auto;
  color: var(--tm-faint);
  font-size: 16px;
  font-weight: 400;
}
.more-sheet__divider {
  height: 1px;
  margin: 4px 0;
  background: var(--tm-border);
}
</style>
