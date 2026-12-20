<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { monitorApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import { formatInterval, formatTime, monitorStatus } from '../utils/format'
import MonitorFormDrawer from '../components/MonitorFormDrawer.vue'
import MonitorHistoryDrawer from '../components/MonitorHistoryDrawer.vue'

const narrow = useNarrow()
const loading = ref(false)
const monitors = ref([])
const keyword = ref('')
// 正在手动检测的监测项（监测项 id → true）
const checking = reactive({})
const form = reactive({ visible: false, monitor: null })
const history = reactive({ visible: false, monitor: null })
const historyRef = ref()
let timer

const visibleMonitors = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  if (!text) return monitors.value
  return monitors.value.filter((monitor) =>
    `${monitor.name} ${monitor.target}`.toLowerCase().includes(text),
  )
})

// silent 为 true 时是后台的定时刷新：不转圈，失败了也不弹提示
async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    monitors.value = (await monitorApi.list()).data
  } catch (error) {
    if (!silent) ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function openCreate() {
  form.monitor = null
  form.visible = true
}

function openEdit(monitor) {
  form.monitor = { ...monitor }
  form.visible = true
}

function openHistory(monitor) {
  history.monitor = { ...monitor }
  history.visible = true
}

async function checkNow(monitor) {
  checking[monitor.id] = true
  try {
    const { data } = await monitorApi.check(monitor.id)
    if (data.ok) {
      const latency = data.latency_ms != null ? `，延迟 ${data.latency_ms} 毫秒` : ''
      ElMessage.success(`「${monitor.name}」正常${latency}`)
    } else {
      ElMessage.error({ message: `「${monitor.name}」不通：${data.message}`, duration: 6000 })
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    delete checking[monitor.id]
    await load(true)
    // 历史抽屉开着的话，让它马上显示这一条
    historyRef.value?.load()
  }
}

async function toggleEnabled(monitor, value) {
  try {
    const { data } = await monitorApi.update(monitor.id, { enabled: value })
    Object.assign(monitor, data)
    ElMessage.success(value ? `「${monitor.name}」已启用` : `「${monitor.name}」已停用`)
  } catch (error) {
    ElMessage.error(errorMessage(error))
    load(true)
  }
}

// 气泡确认框（el-popconfirm）确认之后调用
async function removeMonitor(monitor) {
  try {
    const { data } = await monitorApi.remove(monitor.id)
    ElMessage.success(data.message)
    load(true)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

onMounted(() => {
  load()
  // 后台会按各自的间隔自动检测，隔一会儿刷新一次页面上的状态和延迟
  timer = setInterval(() => {
    if (!document.hidden) load(true)
  }, 15000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <el-input v-model="keyword" class="toolbar__search" placeholder="搜索名称或地址" clearable>
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="spacer" />
      <el-button type="primary" @click="openCreate">
        <el-icon class="btn-icon"><Plus /></el-icon>新增监测
      </el-button>
    </div>

    <el-card shadow="never">
      <el-table v-loading="loading" :data="visibleMonitors" class="monitors__table" @row-click="openHistory">
        <el-table-column label="监测项" :min-width="narrow ? 140 : 190">
          <template #default="{ row }">
            <div class="monitor-name">
              <span>{{ row.name }}</span>
              <el-tag v-if="narrow" size="small" :type="monitorStatus(row).type">{{ monitorStatus(row).label }}</el-tag>
              <el-tag v-else-if="!row.enabled" size="small" type="info">已停用</el-tag>
            </div>
            <div class="muted monitor-target">{{ row.target }}</div>
            <template v-if="narrow">
              <div class="muted monitor-line">{{ formatInterval(row.interval_seconds) }}</div>
              <div class="monitor-line">
                <template v-if="row.last_checked_at">
                  <span class="muted">上次 {{ formatTime(row.last_checked_at) }}</span>
                </template>
                <span v-else class="muted">还没检测过</span>
              </div>
              <div v-if="row.last_message" class="monitor-message">{{ row.last_message }}</div>
            </template>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="状态" min-width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="monitorStatus(row).type">{{ monitorStatus(row).label }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="延迟" min-width="90">
          <template #default="{ row }">
            <span v-if="row.last_latency_ms != null">{{ row.last_latency_ms }} 毫秒</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="最近检测" min-width="170">
          <template #default="{ row }">
            <template v-if="row.last_checked_at">
              <div class="monitor-time">{{ formatTime(row.last_checked_at) }}</div>
              <div v-if="row.last_message" class="muted monitor-message">{{ row.last_message }}</div>
            </template>
            <span v-else class="muted">还没检测过</span>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="间隔" min-width="110">
          <template #default="{ row }">{{ formatInterval(row.interval_seconds) }}</template>
        </el-table-column>

        <el-table-column label="启用" :width="narrow ? 68 : 70">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" @click.stop @change="(value) => toggleEnabled(row, value)" />
          </template>
        </el-table-column>

        <!-- 宽屏用文字按钮，窄屏用图标按钮 -->
        <el-table-column v-if="!narrow" label="操作" width="184" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :loading="checking[row.id]" @click.stop="checkNow(row)">检测</el-button>
            <el-button link @click.stop="openHistory(row)">历史</el-button>
            <el-button link @click.stop="openEdit(row)">编辑</el-button>
            <el-popconfirm
              title="确定删除这个监测项吗？它的历史记录也会一起删掉。"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeMonitor(row)"
            >
              <template #reference>
                <el-button link type="danger" @click.stop>删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
        <el-table-column v-else label="操作" width="150">
          <template #default="{ row }">
            <el-button link type="primary" aria-label="立即检测" :loading="checking[row.id]" @click.stop="checkNow(row)">
              <el-icon v-if="!checking[row.id]"><Connection /></el-icon>
            </el-button>
            <el-button link aria-label="检测历史" @click.stop="openHistory(row)"><el-icon><Clock /></el-icon></el-button>
            <el-button link aria-label="编辑" @click.stop="openEdit(row)"><el-icon><Edit /></el-icon></el-button>
            <el-popconfirm
              title="确定删除这个监测项吗？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeMonitor(row)"
            >
              <template #reference>
                <el-button link type="danger" aria-label="删除" @click.stop><el-icon><Delete /></el-icon></el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && visibleMonitors.length === 0" :image-size="90">
        <template #description>
          <span class="muted">
            {{
              monitors.length === 0
                ? '还没有监测项。添加一个 IP 或域名，工作台会定期 ping 它，看通不通、延迟多少'
                : '没有符合条件的监测项'
            }}
          </span>
        </template>
        <el-button v-if="monitors.length === 0" type="primary" @click="openCreate">新增监测</el-button>
      </el-empty>
    </el-card>

    <MonitorFormDrawer v-model="form.visible" :monitor="form.monitor" @saved="load()" />
    <MonitorHistoryDrawer ref="historyRef" v-model="history.visible" :monitor="history.monitor" @checked="load(true)" />
  </div>
</template>

<style scoped>
.toolbar__search {
  width: 240px;
}
@media (max-width: 991px) {
  .toolbar__search {
    width: 100%;
  }
}
.monitors__table {
  cursor: pointer;
}
.monitor-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
}
.monitor-target,
.monitor-message {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.monitor-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 12px;
}
.monitor-time {
  white-space: nowrap;
}
/* 操作列里的四个按钮挤一挤，省出地方给别的列 */
.monitors__table .el-button + .el-button {
  margin-left: 8px;
}
/* 开关独占一行，不然单元格会在它后面多显示一个省略号 */
.monitors__table :deep(.el-switch) {
  display: flex;
}
</style>
