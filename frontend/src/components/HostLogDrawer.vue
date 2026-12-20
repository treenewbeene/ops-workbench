<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { hostLogApi } from '../api'
import { formatFileSize } from '../utils/format'
import { highlightParts } from '../utils/highlight'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 哪台主机
  host: { type: Object, default: null },
  // 要看哪个日志文件
  path: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const loading = ref(false)
const error = ref('')
const lines = ref(200)
const keyword = ref('')
// 复选框“区分大小写”：默认不勾，也就是不区分大小写
const matchCase = ref(false)
const data = ref({
  lines: [],
  total_lines: 0,
  matched: 0,
  file_size: 0,
  file_truncated: false,
  keyword: '',
})

const LINE_OPTIONS = [
  { value: 200, label: '最近 200 行' },
  { value: 500, label: '最近 500 行' },
  { value: 1000, label: '最近 1000 行' },
]

const emptyText = computed(() =>
  data.value.keyword ? '没有包含这个关键字的行' : '文件里没有内容',
)

async function load() {
  if (!props.host || !props.path) return
  loading.value = true
  error.value = ''
  try {
    data.value = (
      await hostLogApi.tail(props.host.id, {
        path: props.path,
        lines: lines.value,
        keyword: keyword.value.trim(),
        ignore_case: !matchCase.value,
      })
    ).data
  } catch (err) {
    error.value = errorMessage(err)
    data.value = { ...data.value, lines: [], total_lines: 0, matched: 0, keyword: '' }
    ElMessage.error(error.value)
  } finally {
    loading.value = false
  }
}

function changeLines() {
  load()
}

function changeMatchCase() {
  if (keyword.value.trim()) load()
}

// 每次打开抽屉（或者换了一个文件）都从默认设置开始
watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return
    lines.value = 200
    keyword.value = ''
    matchCase.value = false
    load()
  },
)
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="path ? `查看日志：${path}` : '查看日志'"
    size="min(960px, 100vw)"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <div class="filelog__toolbar">
      <el-select v-model="lines" class="filelog__lines" aria-label="显示行数" @change="changeLines">
        <el-option v-for="option in LINE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
      </el-select>
      <el-input
        v-model="keyword"
        class="filelog__search"
        placeholder="只显示包含关键字的行，回车搜索"
        clearable
        @keyup.enter="load"
        @clear="load"
      >
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <el-checkbox v-model="matchCase" @change="changeMatchCase">区分大小写</el-checkbox>
      <div class="spacer" />
      <el-button :loading="loading" @click="load">
        <el-icon class="btn-icon"><Refresh /></el-icon>刷新
      </el-button>
    </div>

    <div class="log-meta">
      <span>文件大小：{{ formatFileSize(data.file_size) }}</span>
      <span v-if="data.file_truncated">文件较大，只读取了末尾 512KB</span>
      <span>读取范围内共 {{ data.total_lines }} 行</span>
      <span v-if="data.keyword">关键字命中 {{ data.matched }} 行</span>
      <span>显示 {{ data.lines.length }} 行</span>
    </div>

    <div v-if="error" class="filelog__error">
      <el-alert :title="error" type="error" :closable="false" show-icon />
      <el-button class="filelog__retry" @click="load">重试</el-button>
    </div>
    <div v-else v-loading="loading">
      <div v-if="data.lines.length" class="log-view">
        <div v-for="(line, index) in data.lines" :key="index" class="log-line">
          <span v-for="(part, partIndex) in highlightParts(line, data.keyword, !matchCase)" :key="partIndex" :class="{ 'log-hit': part.hit }">{{ part.text }}</span>
        </div>
      </div>
      <el-empty v-else :description="emptyText" :image-size="70" />
    </div>
  </el-drawer>
</template>

<style scoped>
.filelog__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.filelog__toolbar .spacer {
  flex: 1;
}
.filelog__lines {
  width: 140px;
}
.filelog__search {
  width: 280px;
}
@media (max-width: 600px) {
  .filelog__lines,
  .filelog__search {
    width: 100%;
  }
}
.filelog__error {
  margin-top: 8px;
}
.filelog__retry {
  margin-top: 10px;
}
</style>
