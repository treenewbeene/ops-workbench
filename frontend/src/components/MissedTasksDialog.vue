<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { taskApi } from '../api'
import { formatTime } from '../utils/format'

const router = useRouter()
const visible = ref(false)
const items = ref([])
// 正在补跑的那条记录 id。补跑期间其他按钮先不许点
const busyId = ref(null)
let timer

// 工作台没在运行时到点的任务，后端会记成“未执行”。登录后（以及之后回到工作台时）查一下，
// 有的话弹窗告诉用户，由用户决定补跑还是只标记为已看
async function check() {
  try {
    const { data } = await taskApi.missed()
    items.value = data
    visible.value = data.length > 0
  } catch (error) {
    // 没登录或者登录过期时接口会报错，这时不用弹窗
    if (error?.response?.status !== 401 && error?.response?.status !== 403) {
      ElMessage.error(errorMessage(error))
    }
  }
}

async function catchUp(item) {
  busyId.value = item.id
  try {
    const { data } = await taskApi.run(item.task_id)
    if (data.status === 'success') ElMessage.success(`「${item.task_name}」补跑成功`)
    else {
      ElMessage.error({ message: `「${item.task_name}」补跑没有成功：${data.message}`, duration: 6000 })
    }
    await check()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    busyId.value = null
  }
}

async function acknowledge(runIds) {
  try {
    await taskApi.ackMissed(runIds)
    await check()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function goToTasks() {
  visible.value = false
  router.push({ name: 'tasks' })
}

// 刚启动后端时，“未执行”的记录要过一两秒才会写好，所以过一会儿再查一次
onMounted(() => {
  check()
  timer = setTimeout(check, 3000)
})
onBeforeUnmount(() => clearTimeout(timer))

defineExpose({ check })
</script>

<template>
  <el-dialog
    v-model="visible"
    title="有定时任务没有执行"
    width="min(640px, 94vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    align-center
  >
    <p class="missed__intro">
      到下面这些时间点时，工作台没有在运行，所以任务没有执行。可以现在补跑一次，或者只标记为已看。
    </p>
    <div v-for="item in items" :key="item.id" class="missed-item">
      <div class="missed-item__head">
        <span class="missed-item__name">{{ item.task_name }}</span>
        <span class="muted">{{ item.target === 'local' ? '本机' : item.host_name || '主机已删除' }}</span>
      </div>
      <div>
        原定执行时间：<strong>{{ formatTime(item.scheduled_for) }}</strong>
      </div>
      <div class="muted missed-item__reason">{{ item.message }}</div>
      <div class="missed-item__actions">
        <el-button
          type="primary"
          size="small"
          :loading="busyId === item.id"
          :disabled="busyId !== null"
          @click="catchUp(item)"
        >
          立即补跑
        </el-button>
        <el-button size="small" :disabled="busyId !== null" @click="acknowledge([item.id])">知道了</el-button>
      </div>
    </div>

    <template #footer>
      <el-button :disabled="busyId !== null" @click="goToTasks">去定时任务页面</el-button>
      <el-button type="primary" plain :disabled="busyId !== null" @click="acknowledge([])">全部知道了</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.missed__intro {
  margin: 0 0 14px;
  color: var(--el-text-color-regular);
  line-height: 1.7;
}
.missed-item {
  padding: 12px 14px;
  margin-bottom: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
  font-size: 14px;
  line-height: 1.8;
}
.missed-item__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.missed-item__name {
  font-size: 15px;
  font-weight: 600;
}
.missed-item__reason {
  font-size: 12px;
  line-height: 1.6;
}
.missed-item__actions {
  margin-top: 8px;
}
</style>
