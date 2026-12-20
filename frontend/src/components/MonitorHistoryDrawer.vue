<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { monitorApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import { formatTime, monitorStatus } from '../utils/format'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 要看哪个监测项的历史
  monitor: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'checked'])

const narrow = useNarrow()
const loading = ref(false)
const checking = ref(false)
const hours = ref(24)
const history = ref({
  hours: 24,
  total: 0,
  ok_count: 0,
  fail_count: 0,
  avg_latency_ms: null,
  max_latency_ms: null,
  items: [],
})
let timer

const RANGE_OPTIONS = [
  { value: 1, label: '最近 1 小时' },
  { value: 24, label: '最近 24 小时' },
  { value: 168, label: '最近 7 天' },
]

async function load(silent = false) {
  if (!props.monitor) return
  if (!silent) loading.value = true
  try {
    history.value = (await monitorApi.history(props.monitor.id, hours.value)).data
  } catch (error) {
    if (!silent) ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

async function checkNow() {
  if (!props.monitor) return
  checking.value = true
  try {
    const { data } = await monitorApi.check(props.monitor.id)
    if (data.ok) {
      const latency = data.latency_ms != null ? `，延迟 ${data.latency_ms} 毫秒` : ''
      ElMessage.success(`「${props.monitor.name}」正常${latency}`)
    } else {
      ElMessage.error({ message: `「${props.monitor.name}」不通：${data.message}`, duration: 6000 })
    }
    emit('checked')
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    checking.value = false
  }
}

// ---------- 统计数字 ----------

const onlineRate = computed(() => {
  const data = history.value
  if (!data.total) return null
  return Math.round((data.ok_count / data.total) * 1000) / 10
})

function formatLatency(value, suffix = ' 毫秒') {
  return value == null ? '—' : `${value}${suffix}`
}

// 最近 50 条记录，最新的在最上面
const recentItems = computed(() => history.value.items.slice(-50).reverse())
const hiddenCount = computed(() => Math.max(0, history.value.items.length - 50))

// ---------- 延迟曲线（纯 SVG，不引入图表库） ----------

function niceCeil(value) {
  if (value <= 10) return 10
  if (value <= 20) return 20
  if (value <= 50) return 50
  if (value <= 100) return 100
  if (value <= 200) return 200
  if (value <= 500) return 500
  return Math.ceil(value / 100) * 100
}

const chart = computed(() => {
  const items = history.value.items
  // 手机上抽屉窄，用更小的画布，字才不会缩得太小
  const width = narrow.value ? 360 : 760
  const height = narrow.value ? 170 : 190
  const padLeft = narrow.value ? 32 : 46
  const padRight = narrow.value ? 10 : 16
  const padTop = 14
  const padBottom = narrow.value ? 24 : 28
  const plotW = width - padLeft - padRight
  const plotH = height - padTop - padBottom

  const times = items.map((item) => new Date(item.checked_at).getTime())
  const minT = times.length ? Math.min(...times) : 0
  const maxT = times.length ? Math.max(...times) : 1
  const latencies = items.filter((item) => item.ok && item.latency_ms != null).map((item) => item.latency_ms)
  const yMax = niceCeil(Math.max(1, ...latencies))

  const xOf = (time) => (minT === maxT ? padLeft + plotW / 2 : padLeft + ((time - minT) / (maxT - minT)) * plotW)
  const yOf = (latency) => padTop + (1 - latency / yMax) * plotH

  const segments = []
  const fails = []
  let current = []
  items.forEach((item, index) => {
    const x = xOf(times[index])
    if (item.ok && item.latency_ms != null) {
      current.push([x, yOf(item.latency_ms)])
    } else {
      if (current.length) {
        segments.push(current)
        current = []
      }
      if (!item.ok) fails.push([x, height - padBottom])
    }
  })
  if (current.length) segments.push(current)

  const toPoints = (segment) => segment.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')

  return {
    width,
    height,
    padLeft,
    padRight,
    padTop,
    padBottom,
    plotW,
    plotH,
    yMax,
    gridLines: [0, 0.5, 1].map((ratio) => ({
      y: padTop + ratio * plotH,
      label: Math.round(yMax * (1 - ratio)),
    })),
    paths: segments.filter((segment) => segment.length > 1).map(toPoints),
    // 只有一次检测的孤立成功点，画成小圆点
    dots: segments.filter((segment) => segment.length === 1).map((segment) => ({ x: segment[0][0], y: segment[0][1] })),
    fails: fails.map(([x, y]) => ({ x, y })),
    startLabel: items.length ? timeLabel(items[0].checked_at) : '',
    endLabel: items.length ? timeLabel(items[items.length - 1].checked_at) : '',
  }
})

// 曲线的横轴只写到分钟，7 天的跨度也好看
function timeLabel(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

watch(
  () => props.modelValue,
  (visible) => {
    clearInterval(timer)
    if (!visible) return
    if (hours.value !== 24) {
      // 改回 24 小时会触发下面的 hours 监听去加载
      hours.value = 24
    } else {
      load()
    }
    // 监测项可能正在按间隔自动检测，隔一会儿刷新一次
    timer = setInterval(() => {
      if (!document.hidden) load(true)
    }, 10000)
  },
)

watch(hours, () => {
  if (props.modelValue) load()
})

onBeforeUnmount(() => clearInterval(timer))

defineExpose({ load })
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="monitor ? `历史：${monitor.name}（${monitor.target}）` : '检测历史'"
    size="min(800px, 100vw)"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <div class="history__toolbar">
      <el-radio-group v-model="hours" size="small">
        <el-radio-button v-for="option in RANGE_OPTIONS" :key="option.value" :value="option.value">
          {{ option.label }}
        </el-radio-button>
      </el-radio-group>
      <div class="spacer" />
      <el-button size="small" :loading="checking" @click="checkNow">
        <el-icon v-if="!checking" class="btn-icon"><Connection /></el-icon>立即检测
      </el-button>
      <el-button size="small" :loading="loading" @click="load()">
        <el-icon class="btn-icon"><Refresh /></el-icon>刷新
      </el-button>
    </div>

    <div class="history__stats">
      <div class="stat">
        <div class="stat__label">在线率</div>
        <div class="stat__value" :class="{ 'stat__value--bad': onlineRate != null && onlineRate < 100 }">
          {{ onlineRate == null ? '—' : `${onlineRate}%` }}
        </div>
      </div>
      <div class="stat">
        <div class="stat__label">平均延迟</div>
        <div class="stat__value">{{ formatLatency(history.avg_latency_ms) }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">最大延迟</div>
        <div class="stat__value">{{ formatLatency(history.max_latency_ms) }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">检测次数</div>
        <div class="stat__value">
          {{ history.total }}
          <span v-if="history.fail_count" class="stat__note">失败 {{ history.fail_count }} 次</span>
        </div>
      </div>
    </div>

    <div v-loading="loading" class="history__chart-card">
      <div class="history__chart-title">延迟变化（毫秒）：橙色是延迟，红点表示不通</div>
      <svg
        v-if="history.items.length"
        class="history__chart"
        :viewBox="`0 0 ${chart.width} ${chart.height}`"
        role="img"
        aria-label="延迟变化曲线"
      >
        <g v-for="line in chart.gridLines" :key="line.label">
          <line
            :x1="chart.padLeft"
            :x2="chart.width - chart.padRight"
            :y1="line.y"
            :y2="line.y"
            stroke="#ecece6"
            stroke-width="1"
          />
          <text :x="chart.padLeft - 8" :y="line.y + 4" text-anchor="end" font-size="11" fill="#6b6b64">
            {{ line.label }}
          </text>
        </g>
        <polyline
          v-for="(points, index) in chart.paths"
          :key="index"
          :points="points"
          fill="none"
          stroke="#f59145"
          stroke-width="1.6"
          stroke-linejoin="round"
          stroke-linecap="round"
        />
        <circle v-for="(dot, index) in chart.dots" :key="`dot-${index}`" :cx="dot.x" :cy="dot.y" r="2.6" fill="#f59145" />
        <circle v-for="(fail, index) in chart.fails" :key="`fail-${index}`" :cx="fail.x" :cy="fail.y" r="3.2" fill="#d93a3a" />
        <text :x="chart.padLeft" :y="chart.height - 8" font-size="11" fill="#6b6b64">{{ chart.startLabel }}</text>
        <text
          :x="chart.width - chart.padRight"
          :y="chart.height - 8"
          text-anchor="end"
          font-size="11"
          fill="#6b6b64"
        >
          {{ chart.endLabel }}
        </text>
      </svg>
      <el-empty v-else description="这段时间还没有检测记录" :image-size="60" />
    </div>

    <div class="history__recent-title">
      最近检测记录
      <span v-if="hiddenCount" class="muted">（只显示最近 50 条，更早的可以看上面的曲线）</span>
    </div>

    <el-table v-if="!narrow" :data="recentItems" size="small" class="history__table">
      <el-table-column label="时间" min-width="160">
        <template #default="{ row }">{{ formatTime(row.checked_at) }}</template>
      </el-table-column>
      <el-table-column label="结果" min-width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '正常' : '不通' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="延迟" min-width="90">
        <template #default="{ row }">{{ row.ok ? formatLatency(row.latency_ms) : '—' }}</template>
      </el-table-column>
      <el-table-column label="说明" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.message }}</template>
      </el-table-column>
    </el-table>

    <div v-else class="history__records">
      <div v-for="row in recentItems" :key="row.id" class="record">
        <div class="record__head">
          <el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '正常' : '不通' }}</el-tag>
          <span class="record__time">{{ formatTime(row.checked_at) }}</span>
          <span v-if="row.ok" class="muted">{{ formatLatency(row.latency_ms) }}</span>
        </div>
        <div v-if="row.message" class="record__message">{{ row.message }}</div>
      </div>
      <el-empty v-if="recentItems.length === 0" description="还没有检测记录" :image-size="60" />
    </div>
  </el-drawer>
</template>

<style scoped>
.history__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
}
.history__toolbar .spacer {
  flex: 1;
}
.history__stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  margin-bottom: 12px;
}
@media (max-width: 600px) {
  .history__stats {
    grid-template-columns: repeat(2, 1fr);
  }
}
.stat {
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
}
.stat__label {
  color: var(--muted);
  font-size: 12px;
}
.stat__value {
  margin-top: 4px;
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
}
.stat__value--bad {
  color: var(--el-color-warning);
}
.stat__note {
  margin-left: 4px;
  color: var(--el-color-danger);
  font-size: 12px;
  font-weight: 400;
}
.history__chart-card {
  padding: 12px 14px 6px;
  margin-bottom: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.history__chart-title {
  margin-bottom: 4px;
  color: var(--muted);
  font-size: 12px;
}
.history__chart {
  display: block;
  width: 100%;
  height: auto;
}
.history__recent-title {
  margin-bottom: 8px;
  font-weight: 700;
}
.history__recent-title .muted {
  font-size: 12px;
  font-weight: 400;
}
.history__records {
  max-height: 360px;
  overflow-y: auto;
}
.record {
  padding: 8px 0;
  border-bottom: 1px solid #efefea;
  font-size: 13px;
}
.record:last-child {
  border-bottom: none;
}
.record__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
}
.record__time {
  font-size: 12px;
}
.record__message {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
}
</style>
