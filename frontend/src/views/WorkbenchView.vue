<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { systemApi } from '../api'
import { describeDetail, formatTime } from '../utils/format'

const router = useRouter()
const loading = ref(true)
const refreshing = ref(false)
const updatedAt = ref(null)
const overview = ref({
  host_count: 0,
  group_count: 0,
  task_count: 0,
  task_attention: [],
  monitor_count: 0,
  monitors_down: [],
  hosts: [],
  logs: [],
})

// 需要关注的事情：定时任务和网络监测里出问题的
const issues = computed(() => {
  const list = []
  for (const task of overview.value.task_attention) {
    const failed = task.last_status && task.last_status !== 'success'
    list.push({
      key: `task-${task.id}`,
      kind: 'task',
      name: task.name,
      hint: failed ? '上次执行未成功' : '有未执行的记录',
      to: { name: 'tasks' },
    })
  }
  for (const monitor of overview.value.monitors_down) {
    list.push({
      key: `monitor-${monitor.id}`,
      kind: 'monitor',
      name: monitor.name,
      hint: monitor.target,
      to: { name: 'monitors' },
    })
  }
  return list
})

const updatedText = computed(() =>
  updatedAt.value ? updatedAt.value.toLocaleTimeString('zh-CN', { hour12: false }) : '',
)

async function load(silent = false) {
  if (silent) refreshing.value = true
  else loading.value = true
  try {
    overview.value = (await systemApi.overview()).data
    updatedAt.value = new Date()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <div v-loading="loading" class="page wb">
    <!-- 顶部：标题、整体状态、刷新 -->
    <header class="wb__head">
      <div>
        <div class="wb__eyebrow">DASHBOARD · 概览</div>
        <h2 class="wb__title">运维概览</h2>
        <p class="wb__sub">主机、定时任务、网络监测的最新状态</p>
      </div>
      <div class="wb__head-side">
        <span class="wb__status" :class="issues.length ? 'wb__status--warn' : 'wb__status--ok'">
          <span class="wb__dot" />{{ issues.length ? `${issues.length} 项需要关注` : '一切正常' }}
        </span>
        <button class="wb__refresh" type="button" :disabled="refreshing" @click="load(true)">
          <el-icon :class="{ 'wb__spin': refreshing }"><Refresh /></el-icon>
          <span>刷新</span>
        </button>
        <span v-if="updatedText" class="wb__updated">更新于 {{ updatedText }}</span>
      </div>
    </header>

    <!-- 需要关注：有问题的定时任务 / 监测项 -->
    <section v-if="issues.length" class="wb__issues" aria-label="需要关注">
      <div class="wb__issues-title">
        <el-icon><Warning /></el-icon>
        <span>需要关注</span>
      </div>
      <div class="wb__issues-list">
        <router-link v-for="issue in issues" :key="issue.key" :to="issue.to" class="wb__issue">
          <el-icon>
            <Timer v-if="issue.kind === 'task'" />
            <DataLine v-else />
          </el-icon>
          <span class="wb__issue-name">{{ issue.name }}</span>
          <span class="wb__issue-hint">{{ issue.hint }}</span>
        </router-link>
      </div>
    </section>

    <!-- 数字卡片：参考 Termix 的方格 -->
    <section class="wb-grid wb-grid--stats">
      <button type="button" class="wb-tile wb-stat" @click="router.push({ name: 'hosts' })">
        <div class="wb-tile__head">
          <el-icon class="wb-tile__icon"><Monitor /></el-icon>
          <span class="wb-tile__label">主机</span>
          <span class="wb-tile__code">HOSTS</span>
        </div>
        <div class="wb-stat__value">{{ overview.host_count }}</div>
        <div class="wb-stat__hint">{{ overview.group_count }} 个分组</div>
      </button>

      <button type="button" class="wb-tile wb-stat" @click="router.push({ name: 'tasks' })">
        <div class="wb-tile__head">
          <el-icon class="wb-tile__icon"><Timer /></el-icon>
          <span class="wb-tile__label">定时任务</span>
          <span class="wb-tile__code">TASKS</span>
        </div>
        <div class="wb-stat__value">{{ overview.task_count }}</div>
        <div v-if="overview.task_attention.length" class="wb-stat__hint wb-stat__hint--warn">
          {{ overview.task_attention.length }} 个要留意
        </div>
        <div v-else class="wb-stat__hint">{{ overview.task_count ? '全部正常' : '还没有任务' }}</div>
      </button>

      <button type="button" class="wb-tile wb-stat" @click="router.push({ name: 'monitors' })">
        <div class="wb-tile__head">
          <el-icon class="wb-tile__icon"><DataLine /></el-icon>
          <span class="wb-tile__label">网络监测</span>
          <span class="wb-tile__code">MONITORS</span>
        </div>
        <div class="wb-stat__value">{{ overview.monitor_count }}</div>
        <div v-if="overview.monitors_down.length" class="wb-stat__hint wb-stat__hint--bad">
          {{ overview.monitors_down.length }} 个不通
        </div>
        <div v-else class="wb-stat__hint">{{ overview.monitor_count ? '全部正常' : '还没有监测项' }}</div>
      </button>

      <button type="button" class="wb-tile wb-stat wb-stat--action" @click="router.push({ name: 'hosts' })">
        <div class="wb-tile__head">
          <el-icon class="wb-tile__icon wb-tile__icon--accent"><Plus /></el-icon>
          <span class="wb-tile__label">接入服务器</span>
          <span class="wb-tile__code">QUICK</span>
        </div>
        <div class="wb-stat__action-text">添加一台主机，<br />在浏览器里打开终端</div>
        <div class="wb-stat__cta">去添加主机 <span aria-hidden="true">→</span></div>
      </button>
    </section>

    <!-- 下面两块：最近操作、最近添加的主机 -->
    <section class="wb-grid wb-grid--panels">
      <article class="wb-tile wb-panel">
        <header class="wb-tile__head">
          <el-icon class="wb-tile__icon"><List /></el-icon>
          <span class="wb-tile__label">最近操作</span>
          <span class="wb-tile__code">ACTIVITY</span>
          <router-link :to="{ name: 'logs' }" class="wb-panel__more">全部记录 →</router-link>
        </header>
        <div v-if="overview.logs.length" class="wb-list">
          <div v-for="log in overview.logs" :key="log.id" class="wb-logrow">
            <span class="wb-logrow__time">{{ formatTime(log.created_at) }}</span>
            <span class="wb-logrow__body">
              <span class="wb-logrow__label">{{ log.label }}</span>
              <span v-if="describeDetail(log)" class="wb-logrow__detail">{{ describeDetail(log) }}</span>
            </span>
          </div>
        </div>
        <div v-else class="wb-empty">
          <el-icon :size="24"><List /></el-icon>
          <p>还没有操作记录</p>
        </div>
      </article>

      <article class="wb-tile wb-panel">
        <header class="wb-tile__head">
          <el-icon class="wb-tile__icon"><Monitor /></el-icon>
          <span class="wb-tile__label">最近添加的主机</span>
          <span class="wb-tile__code">HOSTS</span>
        </header>
        <div v-if="overview.hosts.length" class="wb-list">
          <div v-for="host in overview.hosts" :key="host.id" class="wb-hostrow">
            <div class="wb-hostrow__main">
              <span class="wb-hostrow__name">{{ host.name }}</span>
              <span class="wb-hostrow__addr">{{ host.address }}:{{ host.port }}</span>
            </div>
            <button
              type="button"
              class="wb-linkbtn"
              @click="router.push({ name: 'terminal', params: { id: host.id } })"
            >
              连接 <span aria-hidden="true">→</span>
            </button>
          </div>
        </div>
        <div v-else class="wb-empty">
          <el-icon :size="24"><Monitor /></el-icon>
          <p>还没有主机。添加一台之后就能在浏览器里打开它的终端</p>
          <button type="button" class="wb-linkbtn" @click="router.push({ name: 'hosts' })">
            去添加主机 <span aria-hidden="true">→</span>
          </button>
        </div>
      </article>
    </section>
  </div>
</template>

<style scoped>
.wb {
  color: var(--tm-fg);
}

/* ---------- 顶部 ---------- */
.wb__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 10px 16px;
  margin-bottom: 16px;
}
.wb__eyebrow {
  color: var(--tm-accent);
  font-family: var(--tm-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.14em;
}
.wb__title {
  margin: 4px 0 2px;
  font-size: 24px;
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.01em;
}
.wb__sub {
  margin: 0;
  color: var(--tm-muted);
  font-size: 13px;
}
.wb__head-side {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.wb__status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid;
  border-radius: 999px;
  font-family: var(--tm-mono);
  font-size: 11.5px;
  white-space: nowrap;
}
.wb__status--ok {
  border-color: #cfe6d5;
  background: #f2faf4;
  color: var(--tm-ok);
}
.wb__status--warn {
  border-color: var(--tm-warn-border);
  background: var(--tm-warn-bg);
  color: var(--tm-warn);
}
.wb__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.wb__refresh {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border: 1px solid var(--tm-border);
  border-radius: 7px;
  background: var(--tm-card);
  color: var(--tm-fg);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.wb__refresh:hover:not(:disabled) {
  border-color: var(--tm-border-strong);
  background: #fafaf8;
}
.wb__refresh:disabled {
  opacity: 0.6;
  cursor: default;
}
.wb__spin {
  animation: wb-spin 0.9s linear infinite;
}
@keyframes wb-spin {
  to {
    transform: rotate(360deg);
  }
}
.wb__updated {
  color: var(--tm-muted);
  font-family: var(--tm-mono);
  font-size: 11px;
}

/* ---------- 需要关注 ---------- */
.wb__issues {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 12px;
  padding: 9px 12px;
  border: 1px solid var(--tm-warn-border);
  border-left: 3px solid var(--tm-accent);
  border-radius: 10px;
  background: var(--tm-warn-bg);
}
.wb__issues-title {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--tm-warn);
  font-family: var(--tm-mono);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
}
.wb__issues-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.wb__issue {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border: 1px solid var(--tm-warn-border);
  border-radius: 6px;
  background: var(--tm-card);
  color: var(--tm-fg);
  font-size: 12px;
  text-decoration: none;
  transition: border-color 0.15s;
}
.wb__issue:hover {
  border-color: var(--tm-accent);
}
.wb__issue .el-icon {
  color: var(--tm-warn);
}
.wb__issue-name {
  font-weight: 600;
}
.wb__issue-hint {
  color: var(--tm-muted);
  font-family: var(--tm-mono);
  font-size: 11px;
}

/* ---------- 方格通用 ---------- */
.wb-grid {
  display: grid;
  gap: 12px;
  margin-bottom: 12px;
}
.wb-grid--stats {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.wb-grid--panels {
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  margin-bottom: 0;
}
@media (max-width: 991px) {
  .wb-grid--stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .wb-grid--panels {
    grid-template-columns: minmax(0, 1fr);
  }
}

.wb-tile {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 0;
  border: 1px solid var(--tm-border);
  border-radius: 12px;
  background: var(--tm-card);
  color: inherit;
  font: inherit;
  text-align: left;
  transition: border-color 0.15s, background 0.15s;
}
.wb-tile__head {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 38px;
  padding: 8px 13px;
  border-bottom: 1px solid var(--tm-border);
}
.wb-tile__icon {
  flex-shrink: 0;
  color: var(--tm-muted);
  font-size: 15px;
}
.wb-tile__icon--accent {
  color: var(--tm-accent);
}
.wb-tile__label {
  color: var(--tm-fg-soft);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  white-space: nowrap;
}
.wb-tile__code {
  margin-left: auto;
  color: var(--tm-faint);
  font-family: var(--tm-mono);
  font-size: 10px;
  letter-spacing: 0.12em;
  white-space: nowrap;
}

/* ---------- 数字卡片 ---------- */
.wb-stat {
  cursor: pointer;
}
.wb-stat:hover {
  border-color: var(--tm-border-strong);
  background: #fcfcfa;
}
.wb-stat:hover .wb-tile__icon:not(.wb-tile__icon--accent) {
  color: var(--tm-accent);
}
.wb-stat__value {
  padding: 14px 13px 0;
  color: var(--tm-fg);
  font-family: var(--tm-mono);
  font-size: 32px;
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.05;
}
.wb-stat__hint {
  margin-top: auto;
  padding: 6px 13px 13px;
  color: var(--tm-muted);
  font-size: 12px;
}
.wb-stat__hint--warn {
  color: var(--tm-warn);
}
.wb-stat__hint--bad {
  color: var(--tm-danger);
}
.wb-stat--action:hover {
  border-color: var(--tm-accent);
  background: #fffaf5;
}
.wb-stat__action-text {
  flex: 1;
  padding: 13px 13px 0;
  color: var(--tm-muted);
  font-size: 13px;
  line-height: 1.65;
}
.wb-stat__cta {
  padding: 8px 13px 13px;
  color: var(--tm-accent);
  font-size: 13px;
  font-weight: 600;
}

/* ---------- 面板（最近操作 / 主机） ---------- */
.wb-panel {
  overflow: hidden;
}
.wb-panel__more {
  margin-left: 10px;
  color: var(--tm-accent);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
}
.wb-panel__more:hover {
  text-decoration: underline;
}
.wb-list {
  flex: 1;
  padding: 2px 0;
}
.wb-logrow {
  display: grid;
  grid-template-columns: 142px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
  padding: 9px 13px;
  border-bottom: 1px solid #f1f1ee;
  font-size: 13px;
}
.wb-logrow:last-child,
.wb-hostrow:last-child {
  border-bottom: none;
}
.wb-logrow:hover,
.wb-hostrow:hover {
  background: #fafaf8;
}
.wb-logrow__time {
  color: var(--tm-muted);
  font-family: var(--tm-mono);
  font-size: 11.5px;
  line-height: 1.75;
  white-space: nowrap;
}
.wb-logrow__body {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  min-width: 0;
  line-height: 1.6;
}
.wb-logrow__label {
  color: var(--tm-fg);
  font-weight: 500;
}
.wb-logrow__detail {
  color: var(--tm-muted);
  font-size: 12.5px;
  word-break: break-word;
}
.wb-hostrow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 13px;
  border-bottom: 1px solid #f1f1ee;
}
.wb-hostrow__main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.wb-hostrow__name {
  color: var(--tm-fg);
  font-size: 13.5px;
  font-weight: 500;
}
.wb-hostrow__addr {
  color: var(--tm-muted);
  font-family: var(--tm-mono);
  font-size: 11.5px;
}
.wb-linkbtn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 4px 7px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--tm-accent);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition: background 0.15s;
}
.wb-linkbtn:hover {
  background: var(--tm-accent-soft);
}
.wb-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 34px 14px;
  color: var(--tm-muted);
  font-size: 13px;
  text-align: center;
}
.wb-empty .el-icon {
  color: var(--tm-faint);
}
.wb-empty p {
  margin: 0;
  line-height: 1.6;
}

@media (max-width: 600px) {
  .wb__title {
    font-size: 21px;
  }
  .wb-logrow {
    grid-template-columns: minmax(0, 1fr);
    gap: 2px;
  }
  .wb-stat__value {
    font-size: 28px;
  }
}
</style>
