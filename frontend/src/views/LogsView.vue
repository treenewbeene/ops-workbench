<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { logApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import { describeDetail, formatTime } from '../utils/format'

const narrow = useNarrow()
const loading = ref(false)
const state = reactive({ items: [], total: 0, page: 1, pageSize: 20, action: 'all' })

// 筛选项。值要和后端 audit.py 里的动作名一致
const ACTION_OPTIONS = [
  { value: 'all', label: '全部操作' },
  { value: 'login.success', label: '登录成功' },
  { value: 'login.fail', label: '登录失败' },
  { value: 'logout', label: '退出登录' },
  { value: 'password.change', label: '修改密码' },
  { value: 'host.create', label: '新增主机' },
  { value: 'host.update', label: '修改主机' },
  { value: 'host.delete', label: '删除主机' },
  { value: 'host.test', label: '测试连接' },
  { value: 'host.forget_key', label: '清除主机密钥' },
  { value: 'terminal.open', label: '打开终端' },
  { value: 'terminal.close', label: '关闭终端' },
  { value: 'group.create', label: '新增分组' },
  { value: 'group.update', label: '修改分组' },
  { value: 'group.delete', label: '删除分组' },
  { value: 'task.create', label: '新增定时任务' },
  { value: 'task.update', label: '修改定时任务' },
  { value: 'task.delete', label: '删除定时任务' },
  { value: 'task.run', label: '手动执行任务' },
  { value: 'monitor.create', label: '新增监测项' },
  { value: 'monitor.update', label: '修改监测项' },
  { value: 'monitor.delete', label: '删除监测项' },
  { value: 'monitor.check', label: '手动检测' },
  { value: 'host.log_view', label: '查看主机日志' },
]

async function load() {
  loading.value = true
  try {
    const { data } = await logApi.list({
      page: state.page,
      page_size: state.pageSize,
      action: state.action === 'all' ? undefined : state.action,
    })
    state.items = data.items
    state.total = data.total
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

// 换筛选条件或每页条数时回到第一页
function changeAction() {
  state.page = 1
  load()
}

function changePageSize() {
  state.page = 1
  load()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <div class="logs__toolbar">
        <el-select v-model="state.action" class="logs__filter" aria-label="按操作类型筛选" @change="changeAction">
          <el-option v-for="option in ACTION_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <span class="muted">共 {{ state.total }} 条</span>
      </div>

      <el-table v-loading="loading" :data="state.items" size="small">
        <el-table-column label="时间" min-width="150">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="用户" prop="username" min-width="90" />
        <el-table-column label="操作" min-width="110">
          <template #default="{ row }">{{ row.label }}</template>
        </el-table-column>
        <el-table-column label="详情" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ describeDetail(row) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="来源地址" prop="ip" min-width="120" />
      </el-table>

      <div class="logs__pager">
        <el-pagination
          v-model:current-page="state.page"
          v-model:page-size="state.pageSize"
          :total="state.total"
          :page-sizes="[20, 50, 100]"
          :layout="narrow ? 'prev, pager, next' : 'total, prev, pager, next, sizes'"
          background
          small
          @current-change="load"
          @size-change="changePageSize"
        />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.logs__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.logs__filter {
  width: 160px;
}
.logs__pager {
  display: flex;
  justify-content: center;
  margin-top: 14px;
  overflow-x: auto;
}
</style>
