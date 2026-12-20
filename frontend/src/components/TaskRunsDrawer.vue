<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { taskApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import { describeTrigger, formatDuration, formatTime, runStatus } from '../utils/format'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 要看哪个任务的执行记录
  task: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])

const narrow = useNarrow()
const loading = ref(false)
const state = reactive({ items: [], total: 0, page: 1, pageSize: 20 })
// 展开了输出的记录 id，以及已经取回来的输出（记录 id → 输出内容）
const expanded = ref([])
const outputs = reactive({})
const loadingOutput = reactive({})
let timer

// 这条记录该显示哪个时间：错过的显示原定时间，其余显示结束的时间
function runTime(run) {
  if (run.status === 'missed') return formatTime(run.scheduled_for)
  return formatTime(run.finished_at || run.started_at)
}

async function load() {
  if (!props.task) return
  loading.value = true
  try {
    const { data } = await taskApi.runs(props.task.id, {
      page: state.page,
      page_size: state.pageSize,
    })
    state.items = data.items
    state.total = data.total
    // 正展开着的那几行，输出跟着刷新
    expanded.value.forEach((id) => {
      if (state.items.some((run) => run.id === id)) fetchOutput(id)
    })
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

async function fetchOutput(id) {
  loadingOutput[id] = true
  try {
    outputs[id] = (await taskApi.runDetail(id)).data.output
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    delete loadingOutput[id]
  }
}

// 宽屏：表格展开一行时才去取这一行的输出
function onExpand(row, expandedRows) {
  expanded.value = expandedRows.map((item) => item.id)
  if (expanded.value.includes(row.id) && outputs[row.id] === undefined) fetchOutput(row.id)
}

// 窄屏：点一张卡片展开或收起
function toggleCard(run) {
  if (expanded.value.includes(run.id)) {
    expanded.value = expanded.value.filter((id) => id !== run.id)
  } else {
    expanded.value = [...expanded.value, run.id]
    if (outputs[run.id] === undefined) fetchOutput(run.id)
  }
}

function changePage() {
  expanded.value = []
  load()
}

function changePageSize() {
  state.page = 1
  changePage()
}

watch(
  () => props.modelValue,
  (visible) => {
    clearInterval(timer)
    if (!visible) return
    // 重新打开或者换了一个任务：回到第一页，收起所有输出
    state.page = 1
    expanded.value = []
    Object.keys(outputs).forEach((id) => delete outputs[id])
    load()
    // 任务可能正在执行，隔一会儿刷新一次，新的记录会自己出现
    timer = setInterval(() => {
      if (!document.hidden) load()
    }, 10000)
  },
)

onBeforeUnmount(() => clearInterval(timer))

// 让任务页面在手动执行完之后，能马上刷新这里的记录
defineExpose({ load })
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="task ? `执行记录：${task.name}` : '执行记录'"
    size="min(860px, 100vw)"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <div class="runs__toolbar">
      <span class="muted">共 {{ state.total }} 条。点开一条可以看命令输出</span>
      <div class="spacer" />
      <el-button :loading="loading" @click="load">
        <el-icon class="btn-icon"><Refresh /></el-icon>刷新
      </el-button>
    </div>

    <el-table
      v-if="!narrow"
      v-loading="loading"
      :data="state.items"
      row-key="id"
      size="small"
      :expand-row-keys="expanded"
      @expand-change="onExpand"
    >
      <el-table-column type="expand">
        <template #default="{ row }">
          <div v-loading="loadingOutput[row.id]" class="runs__output-box">
            <pre v-if="row.has_output" class="runs__output">{{ outputs[row.id] || '' }}</pre>
            <span v-else class="muted">这次执行没有输出</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="时间" min-width="150">
        <template #default="{ row }">{{ runTime(row) }}</template>
      </el-table-column>
      <el-table-column label="触发" min-width="70">
        <template #default="{ row }">
          {{ row.status === 'missed' ? '—' : describeTrigger(row.trigger) }}
        </template>
      </el-table-column>
      <el-table-column label="状态" min-width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="runStatus(row.status).type">{{ runStatus(row.status).label }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="耗时" min-width="90">
        <template #default="{ row }">{{ formatDuration(row.duration_ms) }}</template>
      </el-table-column>
      <el-table-column label="退出码" min-width="70">
        <template #default="{ row }">{{ row.exit_code ?? '' }}</template>
      </el-table-column>
      <el-table-column label="说明" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">{{ row.message }}</template>
      </el-table-column>
    </el-table>

    <div v-else v-loading="loading" class="runs__cards">
      <div v-for="run in state.items" :key="run.id" class="run-card" @click="toggleCard(run)">
        <div class="run-card__head">
          <el-tag size="small" :type="runStatus(run.status).type">{{ runStatus(run.status).label }}</el-tag>
          <span class="run-card__time">{{ runTime(run) }}</span>
        </div>
        <div class="muted run-card__meta">
          <template v-if="run.status === 'missed'">到了原定时间，但没有执行</template>
          <template v-else>
            {{ describeTrigger(run.trigger) }}执行
            <template v-if="run.duration_ms != null"> · {{ formatDuration(run.duration_ms) }}</template>
            <template v-if="run.exit_code != null"> · 退出码 {{ run.exit_code }}</template>
          </template>
        </div>
        <div v-if="run.message" class="run-card__message">{{ run.message }}</div>
        <div v-if="expanded.includes(run.id)" v-loading="loadingOutput[run.id]" class="runs__output-box">
          <pre v-if="run.has_output" class="runs__output">{{ outputs[run.id] || '' }}</pre>
          <span v-else class="muted">这次执行没有输出</span>
        </div>
      </div>
      <el-empty v-if="!loading && state.items.length === 0" description="还没有执行记录" :image-size="70" />
    </div>

    <div class="runs__pager">
      <el-pagination
        v-model:current-page="state.page"
        v-model:page-size="state.pageSize"
        :total="state.total"
        :page-sizes="[20, 50, 100]"
        :layout="narrow ? 'prev, pager, next' : 'total, prev, pager, next, sizes'"
        background
        small
        @current-change="changePage"
        @size-change="changePageSize"
      />
    </div>
  </el-drawer>
</template>

<style scoped>
.runs__toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}
.runs__toolbar .spacer {
  flex: 1;
}
.runs__output-box {
  padding: 10px 16px;
}
.runs__output {
  margin: 0;
  padding: 10px 12px;
  max-height: 360px;
  overflow: auto;
  border-radius: 4px;
  background: var(--tm-terminal-bg);
  color: #e9e9e3;
  font-family: 'Cascadia Mono', Consolas, 'Courier New', monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
}
.runs__cards {
  min-height: 80px;
}
.run-card {
  padding: 10px 12px;
  margin-bottom: 10px;
  border: 1px solid var(--tm-border);
  border-radius: 6px;
  cursor: pointer;
}
.run-card__head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.run-card__time {
  font-size: 13px;
}
.run-card__meta {
  margin-top: 6px;
  font-size: 12px;
}
.run-card__message {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
}
.run-card .runs__output-box {
  padding: 10px 0 0;
}
.runs__pager {
  display: flex;
  justify-content: center;
  margin-top: 14px;
  overflow-x: auto;
}
</style>
