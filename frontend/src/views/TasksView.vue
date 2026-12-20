<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { hostApi, taskApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import { describeTarget, formatMinute, formatTime, runStatus } from '../utils/format'
import TaskFormDrawer from '../components/TaskFormDrawer.vue'
import TaskRunsDrawer from '../components/TaskRunsDrawer.vue'

const narrow = useNarrow()
const loading = ref(false)
const tasks = ref([])
const hosts = ref([])
const keyword = ref('')
// 正在手动执行的任务（任务 id → true）
const running = reactive({})
const form = reactive({ visible: false, task: null })
const history = reactive({ visible: false, task: null })
const historyRef = ref()
let timer

const visibleTasks = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  if (!text) return tasks.value
  return tasks.value.filter((task) =>
    `${task.name} ${task.command} ${task.host_name || ''} ${task.schedule_text}`.toLowerCase().includes(text),
  )
})

// silent 为 true 时是后台的定时刷新：不转圈，失败了也不弹提示
async function loadTasks(silent = false) {
  if (!silent) loading.value = true
  try {
    tasks.value = (await taskApi.list()).data
  } catch (error) {
    if (!silent) ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

async function load() {
  await loadTasks()
  try {
    hosts.value = (await hostApi.list()).data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function openCreate() {
  form.task = null
  form.visible = true
}

function openEdit(task) {
  form.task = { ...task }
  form.visible = true
}

function openHistory(task) {
  history.task = task
  history.visible = true
}

async function runTask(task) {
  running[task.id] = true
  try {
    const { data } = await taskApi.run(task.id)
    if (data.status === 'success') ElMessage.success(`「${task.name}」执行成功`)
    else {
      ElMessage.error({
        message: `「${task.name}」${runStatus(data.status).label}：${data.message}`,
        duration: 6000,
      })
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    delete running[task.id]
    await loadTasks(true)
    // 执行记录抽屉开着的话，让它马上显示这一条
    historyRef.value?.load()
  }
}

async function toggleEnabled(task, value) {
  try {
    const { data } = await taskApi.update(task.id, { enabled: value })
    Object.assign(task, data)
    ElMessage.success(value ? `「${task.name}」已启用` : `「${task.name}」已停用`)
  } catch (error) {
    ElMessage.error(errorMessage(error))
    loadTasks(true)
  }
}

// 气泡确认框（el-popconfirm）确认之后调用
async function removeTask(task) {
  try {
    const { data } = await taskApi.remove(task.id)
    ElMessage.success(data.message)
    loadTasks(true)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

onMounted(() => {
  load()
  // 后台会到点自动执行。页面开着的时候隔一会儿刷新一次，“上次执行”“下次执行”才是最新的
  timer = setInterval(() => {
    if (!document.hidden) loadTasks(true)
  }, 30000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <el-input v-model="keyword" class="toolbar__search" placeholder="搜索任务名称、命令或主机" clearable>
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="spacer" />
      <el-button type="primary" @click="openCreate">
        <el-icon class="btn-icon"><Plus /></el-icon>新增任务
      </el-button>
    </div>

    <el-card shadow="never">
      <el-table v-loading="loading" :data="visibleTasks" class="tasks__table" @row-click="openHistory">
        <el-table-column label="任务" :min-width="narrow ? 140 : 190">
          <template #default="{ row }">
            <div class="task-name">
              <span>{{ row.name }}</span>
              <el-tag v-if="row.missed_count" size="small" type="warning">{{ row.missed_count }} 次未执行</el-tag>
            </div>
            <div class="muted task-command">{{ row.command }}</div>
            <div v-if="narrow" class="muted task-line">{{ describeTarget(row) }} · {{ row.schedule_text }}</div>
            <div v-if="narrow" class="task-line">
              <template v-if="row.last_run_at">
                <span class="muted">上次 {{ formatMinute(row.last_run_at) }}</span>
                <el-tag size="small" :type="runStatus(row.last_status).type">{{ runStatus(row.last_status).label }}</el-tag>
              </template>
              <span v-else class="muted">还没执行过</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="执行位置" min-width="102">
          <template #default="{ row }">
            <template v-if="row.target === 'local'">本机</template>
            <template v-else>
              <div>{{ row.host_name || '主机已删除' }}</div>
              <div v-if="row.host_address" class="muted task-sub">{{ row.host_address }}</div>
            </template>
          </template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="周期" min-width="110">
          <template #default="{ row }">{{ row.schedule_text }}</template>
        </el-table-column>

        <!-- 窄屏时“上次执行”并进了任务那一栏，这里不再单独占一列 -->
        <el-table-column v-if="!narrow" label="上次执行" min-width="160">
          <template #default="{ row }">
            <template v-if="row.last_run_at">
              <div class="task-time">{{ formatTime(row.last_run_at) }}</div>
              <div class="task-status">
                <el-tag size="small" :type="runStatus(row.last_status).type">{{ runStatus(row.last_status).label }}</el-tag>
                <span v-if="row.last_status !== 'success' && row.last_message" class="muted task-message">{{ row.last_message }}</span>
              </div>
            </template>
            <span v-else class="muted">还没执行过</span>
          </template>
        </el-table-column>

        <el-table-column v-if="!narrow" label="下次执行" min-width="146">
          <template #default="{ row }">
            <span v-if="!row.enabled" class="muted">已停用</span>
            <span v-else class="task-time">{{ row.next_run_at ? formatMinute(row.next_run_at) : '—' }}</span>
          </template>
        </el-table-column>

        <el-table-column label="启用" :width="narrow ? 68 : 70">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" @click.stop @change="(value) => toggleEnabled(row, value)" />
          </template>
        </el-table-column>

        <!-- 宽屏用文字按钮，窄屏用图标按钮 -->
        <el-table-column v-if="!narrow" label="操作" width="184" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :loading="running[row.id]" @click.stop="runTask(row)">执行</el-button>
            <el-button link @click.stop="openHistory(row)">记录</el-button>
            <el-button link @click.stop="openEdit(row)">编辑</el-button>
            <el-popconfirm
              title="确定删除这个任务吗？它的执行记录也会一起删掉。"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeTask(row)"
            >
              <template #reference>
                <el-button link type="danger" @click.stop>删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
        <el-table-column v-else label="操作" width="150">
          <template #default="{ row }">
            <el-button link type="primary" aria-label="立即执行" :loading="running[row.id]" @click.stop="runTask(row)">
              <el-icon v-if="!running[row.id]"><VideoPlay /></el-icon>
            </el-button>
            <el-button link aria-label="执行记录" @click.stop="openHistory(row)"><el-icon><Clock /></el-icon></el-button>
            <el-button link aria-label="编辑" @click.stop="openEdit(row)"><el-icon><Edit /></el-icon></el-button>
            <el-popconfirm
              title="确定删除这个任务吗？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeTask(row)"
            >
              <template #reference>
                <el-button link type="danger" aria-label="删除" @click.stop><el-icon><Delete /></el-icon></el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && visibleTasks.length === 0" :image-size="90">
        <template #description>
          <span class="muted">
            {{ tasks.length === 0 ? '还没有定时任务。添加一个，到点就会自动执行命令' : '没有符合条件的任务' }}
          </span>
        </template>
        <el-button v-if="tasks.length === 0" type="primary" @click="openCreate">新增任务</el-button>
      </el-empty>
    </el-card>

    <TaskFormDrawer v-model="form.visible" :task="form.task" :hosts="hosts" @saved="loadTasks()" />
    <TaskRunsDrawer ref="historyRef" v-model="history.visible" :task="history.task" />
  </div>
</template>

<style scoped>
.toolbar__search {
  width: 260px;
}
@media (max-width: 991px) {
  .toolbar__search {
    width: 100%;
  }
}
.tasks__table {
  cursor: pointer;
}
.task-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
}
.task-command,
.task-message {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-sub {
  font-size: 12px;
}
.task-time {
  white-space: nowrap;
}
/* 操作列里的四个按钮挤一挤，省出地方给别的列 */
.tasks__table .el-button + .el-button {
  margin-left: 8px;
}
/* 开关独占一行，不然单元格会在它后面多显示一个省略号 */
.tasks__table :deep(.el-switch) {
  display: flex;
}
.task-line,
.task-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  margin-top: 4px;
  font-size: 12px;
}
.task-line .el-tag,
.task-status .el-tag {
  height: 18px;
  padding: 0 5px;
}
</style>
