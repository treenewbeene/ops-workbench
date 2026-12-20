<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { appLogApi, hostApi, hostLogApi } from '../api'
import { formatFileSize } from '../utils/format'
import { highlightParts, logLineLevel } from '../utils/highlight'
import HostLogDrawer from '../components/HostLogDrawer.vue'

const QUICK_PATHS = ['/var/log', '/var/log/nginx', '/var/log/apache2']

const activeTab = ref('host')

// ---------- 服务器日志 ----------

const hosts = ref([])
const hostId = ref(null)
const path = ref('/var/log')
const browsing = ref(false)
const browsed = ref(false)
const browseError = ref('')
const browseData = ref({ path: '', parent: null, entries: [], total: 0, truncated: false })
const drawer = reactive({ visible: false, host: null, path: '' })

const currentHost = computed(() => hosts.value.find((host) => host.id === hostId.value) || null)

async function loadHosts() {
  try {
    hosts.value = (await hostApi.list()).data
    if (hosts.value.length && !hostId.value) hostId.value = hosts.value[0].id
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function browse() {
  if (!hostId.value) return
  browsing.value = true
  browseError.value = ''
  try {
    const { data } = await hostLogApi.browse(hostId.value, path.value)
    browseData.value = data
    path.value = data.path
  } catch (error) {
    browseError.value = errorMessage(error)
    browseData.value = { path: path.value, parent: null, entries: [], total: 0, truncated: false }
  } finally {
    browsed.value = true
    browsing.value = false
  }
}

function openPath(target) {
  if (!target) return
  path.value = target
  browse()
}

function onHostChange() {
  // 已经浏览过的话，换主机后按原来的路径再列一次
  if (browsed.value) browse()
}

function openEntry(entry) {
  if (entry.is_dir) {
    openPath(entry.path)
    return
  }
  if (!currentHost.value) return
  drawer.host = { id: currentHost.value.id, name: currentHost.value.name }
  drawer.path = entry.path
  drawer.visible = true
}

// ---------- 工作台运行日志 ----------

const appLoading = ref(false)
const appError = ref('')
const appLines = ref(200)
const appKeyword = ref('')
// 复选框“区分大小写”：默认不勾，也就是不区分大小写
const appMatchCase = ref(false)
const appData = ref({
  lines: [],
  total_lines: 0,
  matched: 0,
  file_size: 0,
  file_truncated: false,
  keyword: '',
})
const APP_LINE_OPTIONS = [
  { value: 200, label: '最近 200 行' },
  { value: 500, label: '最近 500 行' },
  { value: 1000, label: '最近 1000 行' },
]

async function loadAppLogs() {
  appLoading.value = true
  appError.value = ''
  try {
    appData.value = (
      await appLogApi.tail({
        lines: appLines.value,
        keyword: appKeyword.value.trim(),
        ignore_case: !appMatchCase.value,
      })
    ).data
  } catch (error) {
    appError.value = errorMessage(error)
    appData.value = { ...appData.value, lines: [], total_lines: 0, matched: 0, keyword: '' }
    ElMessage.error(appError.value)
  } finally {
    appLoading.value = false
  }
}

function changeAppLines() {
  loadAppLogs()
}

function changeAppMatchCase() {
  if (appKeyword.value.trim()) loadAppLogs()
}

watch(activeTab, (tab) => {
  if (tab === 'app') loadAppLogs()
})

onMounted(loadHosts)
</script>

<template>
  <div class="page">
    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <!-- 服务器上的日志文件 -->
        <el-tab-pane label="服务器日志" name="host">
          <div class="logfiles__toolbar">
            <el-select
              v-model="hostId"
              class="logfiles__host"
              placeholder="选择主机"
              aria-label="选择主机"
              @change="onHostChange"
            >
              <el-option
                v-for="host in hosts"
                :key="host.id"
                :label="`${host.name}（${host.address}）`"
                :value="host.id"
              />
            </el-select>
            <el-input
              v-model="path"
              class="logfiles__path"
              placeholder="日志所在目录，例如 /var/log"
              clearable
              @keyup.enter="browse"
            >
              <template #prefix><el-icon><Folder /></el-icon></template>
            </el-input>
            <el-button type="primary" :loading="browsing" @click="browse">打开</el-button>
            <el-button :disabled="!browseData.parent" @click="openPath(browseData.parent)">上一级</el-button>
          </div>

          <div class="logfiles__quick">
            <span class="muted">常用目录：</span>
            <el-button v-for="item in QUICK_PATHS" :key="item" link type="primary" @click="openPath(item)">
              {{ item }}
            </el-button>
            <span class="muted logfiles__quick-tip">模拟主机就是你自己的电脑，可以填 C:/Windows/Logs 这样的路径</span>
          </div>

          <el-empty
            v-if="!hosts.length"
            description="还没有主机。去「主机管理」添加一台之后，就能查看它上面的日志"
            :image-size="80"
          >
            <el-button type="primary" @click="$router.push({ name: 'hosts' })">去添加主机</el-button>
          </el-empty>

          <template v-else>
            <el-alert
              v-if="browseError"
              :title="browseError"
              type="error"
              :closable="false"
              show-icon
              class="logfiles__error"
            />
            <div v-else-if="!browsed" class="logfiles__hint">
              选好主机，填上日志所在的目录（或者点上面的常用目录），再点「打开」。
            </div>
            <template v-else>
              <div class="logfiles__current">
                <span class="muted">当前目录：</span>
                <span class="logfiles__current-path">{{ browseData.path }}</span>
                <span v-if="browseData.truncated" class="muted">
                  （内容太多，只显示前 500 项，共 {{ browseData.total }} 项）
                </span>
              </div>
              <el-table
                v-loading="browsing"
                :data="browseData.entries"
                class="logfiles__table"
                empty-text="这个目录是空的"
                @row-click="openEntry"
              >
                <el-table-column label="名称" min-width="240">
                  <template #default="{ row }">
                    <span class="logfiles__entry">
                      <el-icon :size="16" :class="row.is_dir ? 'logfiles__icon-dir' : 'logfiles__icon-file'">
                        <Folder v-if="row.is_dir" />
                        <Document v-else />
                      </el-icon>
                      <span>{{ row.name }}</span>
                    </span>
                  </template>
                </el-table-column>
                <el-table-column label="类型" width="90">
                  <template #default="{ row }">{{ row.is_dir ? '文件夹' : '文件' }}</template>
                </el-table-column>
              </el-table>
            </template>
          </template>
        </el-tab-pane>

        <!-- 工作台自己的运行日志 -->
        <el-tab-pane label="工作台运行日志" name="app">
          <div class="logfiles__toolbar">
            <el-select v-model="appLines" class="logfiles__lines" aria-label="显示行数" @change="changeAppLines">
              <el-option v-for="option in APP_LINE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
            </el-select>
            <el-input
              v-model="appKeyword"
              class="logfiles__search"
              placeholder="只显示包含关键字的行，回车搜索"
              clearable
              @keyup.enter="loadAppLogs"
              @clear="loadAppLogs"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <el-checkbox v-model="appMatchCase" @change="changeAppMatchCase">区分大小写</el-checkbox>
            <div class="spacer" />
            <el-button :loading="appLoading" @click="loadAppLogs">
              <el-icon class="btn-icon"><Refresh /></el-icon>刷新
            </el-button>
          </div>

          <div class="log-meta">
            <span>文件大小：{{ formatFileSize(appData.file_size) }}</span>
            <span v-if="appData.file_truncated">文件较大，只读取了末尾 512KB</span>
            <span>读取范围内共 {{ appData.total_lines }} 行</span>
            <span v-if="appData.keyword">关键字命中 {{ appData.matched }} 行</span>
            <span>显示 {{ appData.lines.length }} 行</span>
          </div>

          <el-alert
            v-if="appError"
            :title="appError"
            type="error"
            :closable="false"
            show-icon
            class="logfiles__error"
          />
          <div v-else v-loading="appLoading">
            <div v-if="appData.lines.length" class="log-view">
              <div
                v-for="(line, index) in appData.lines"
                :key="index"
                class="log-line"
                :class="logLineLevel(line) ? `log-line--${logLineLevel(line)}` : ''"
              >
                <span
                  v-for="(part, partIndex) in highlightParts(line, appData.keyword, !appMatchCase)"
                  :key="partIndex"
                  :class="{ 'log-hit': part.hit }"
                >{{ part.text }}</span>
              </div>
            </div>
            <el-empty
              v-else
              :description="appKeyword.trim() ? '没有包含这个关键字的行' : '还没有运行日志'"
              :image-size="70"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <HostLogDrawer v-model="drawer.visible" :host="drawer.host" :path="drawer.path" />
  </div>
</template>

<style scoped>
.logfiles__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.logfiles__toolbar .spacer {
  flex: 1;
}
.logfiles__host {
  width: 220px;
}
.logfiles__path {
  flex: 1;
  min-width: 220px;
}
.logfiles__lines {
  width: 140px;
}
.logfiles__search {
  width: 280px;
}
.logfiles__quick {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  margin-bottom: 12px;
  font-size: 12px;
}
.logfiles__quick-tip {
  margin-left: 6px;
}
.logfiles__error {
  margin-top: 4px;
}
.logfiles__hint {
  padding: 28px 0;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}
.logfiles__current {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  margin-bottom: 8px;
  font-size: 13px;
}
.logfiles__current-path {
  font-family: 'Cascadia Mono', Consolas, monospace;
  word-break: break-all;
}
.logfiles__table {
  cursor: pointer;
}
.logfiles__entry {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.logfiles__icon-dir {
  color: var(--tm-accent);
}
.logfiles__icon-file {
  color: var(--muted);
}
@media (max-width: 991px) {
  .logfiles__host,
  .logfiles__path,
  .logfiles__lines,
  .logfiles__search {
    width: 100%;
    min-width: 0;
  }
}
</style>
