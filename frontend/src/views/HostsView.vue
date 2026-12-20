<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorMessage } from '../api/http'
import { groupApi, hostApi } from '../api'
import { useNarrow } from '../composables/useNarrow'
import HostFormDrawer from '../components/HostFormDrawer.vue'
import GroupManager from '../components/GroupManager.vue'

const router = useRouter()
const narrow = useNarrow()
const loading = ref(false)
const hosts = ref([])
const groups = ref([])
// groupId：'all' 是全部，'ungrouped' 是未分组，数字是某个分组的 id
const filter = reactive({ groupId: 'all', q: '' })
// 记录哪些主机正在测试连接（主机 id → true）
const testing = reactive({})
const drawer = reactive({ visible: false, host: null })
const groupManager = ref(false)

const visibleHosts = computed(() => {
  const keyword = filter.q.trim().toLowerCase()
  return hosts.value.filter((host) => {
    if (filter.groupId === 'ungrouped' && host.group_id != null) return false
    if (typeof filter.groupId === 'number' && host.group_id !== filter.groupId) return false
    if (keyword && !`${host.name} ${host.address} ${host.username}`.toLowerCase().includes(keyword)) {
      return false
    }
    return true
  })
})

const ungroupedCount = computed(() => hosts.value.filter((host) => host.group_id == null).length)

async function load() {
  loading.value = true
  try {
    const [hostRes, groupRes] = await Promise.all([hostApi.list(), groupApi.list()])
    hosts.value = hostRes.data
    groups.value = groupRes.data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function openTerminal(host) {
  router.push({ name: 'terminal', params: { id: host.id } })
}

function openCreate() {
  drawer.host = null
  drawer.visible = true
}

function openEdit(host) {
  drawer.host = { ...host }
  drawer.visible = true
}

async function testHost(host) {
  testing[host.id] = true
  try {
    const { data } = await hostApi.test(host.id)
    const text = `${host.name}：${data.message}（${data.seconds} 秒）`
    if (data.ok) ElMessage.success(text)
    else ElMessage.error({ message: text, duration: 6000 })
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    delete testing[host.id]
  }
}

async function removeHost(host) {
  try {
    await ElMessageBox.confirm(
      `确定删除主机“${host.name}”吗？只是从工作台里移除，不会影响服务器本身。`,
      '删除主机',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await hostApi.remove(host.id)
    ElMessage.success('主机已删除')
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page__toolbar">
      <el-select v-model="filter.groupId" class="toolbar__group" aria-label="按分组筛选">
        <el-option label="全部分组" value="all" />
        <el-option :label="`未分组（${ungroupedCount}）`" value="ungrouped" />
        <el-option
          v-for="group in groups"
          :key="group.id"
          :label="`${group.name}（${group.host_count}）`"
          :value="group.id"
        />
      </el-select>
      <el-input v-model="filter.q" class="toolbar__search" placeholder="搜索名称、地址或用户名" clearable>
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="spacer" />
      <el-button @click="groupManager = true">分组管理</el-button>
      <el-button type="primary" @click="openCreate">
        <el-icon class="btn-icon"><Plus /></el-icon>新增主机
      </el-button>
    </div>

    <el-card shadow="never">
      <el-table
        v-loading="loading"
        :data="visibleHosts"
        class="hosts__table"
        @row-click="openTerminal"
      >
        <el-table-column label="主机" min-width="190">
          <template #default="{ row }">
            <div class="host-name">{{ row.name }}</div>
            <div class="muted host-address">{{ row.address }}:{{ row.port }}</div>
          </template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="分组" min-width="120">
          <template #default="{ row }">
            <el-tag v-if="row.group_name" size="small" type="info">{{ row.group_name }}</el-tag>
            <span v-else class="muted">未分组</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="登录用户" prop="username" min-width="110" />
        <el-table-column v-if="!narrow" label="认证方式" min-width="90">
          <template #default="{ row }">{{ row.auth_type === 'key' ? '私钥' : '密码' }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="备注" prop="notes" min-width="140" show-overflow-tooltip />

        <!-- 宽屏用文字按钮，窄屏用图标按钮 -->
        <el-table-column v-if="!narrow" label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openTerminal(row)">连接</el-button>
            <el-button link :loading="testing[row.id]" @click.stop="testHost(row)">测试</el-button>
            <el-button link @click.stop="openEdit(row)">编辑</el-button>
            <el-popconfirm
              title="确定删除这台主机吗？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeHost(row)"
            >
              <template #reference>
                <el-button link type="danger" @click.stop>删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
        <el-table-column v-else label="操作" width="160">
          <template #default="{ row }">
            <el-button link type="primary" aria-label="连接" @click.stop="openTerminal(row)"><el-icon><Link /></el-icon></el-button>
            <el-button link aria-label="测试连接" :loading="testing[row.id]" @click.stop="testHost(row)"><el-icon v-if="!testing[row.id]"><Connection /></el-icon></el-button>
            <el-button link aria-label="编辑" @click.stop="openEdit(row)"><el-icon><Edit /></el-icon></el-button>
            <el-popconfirm
              title="确定删除这台主机吗？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="removeHost(row)"
            >
              <template #reference>
                <el-button link type="danger" aria-label="删除" @click.stop><el-icon><Delete /></el-icon></el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!loading && visibleHosts.length === 0" :image-size="90">
        <template #description>
          <span class="muted">{{ hosts.length === 0 ? '还没有主机。添加一台之后，就能在浏览器里打开它的终端' : '没有符合条件的主机' }}</span>
        </template>
        <el-button v-if="hosts.length === 0" type="primary" @click="openCreate">新增主机</el-button>
      </el-empty>
    </el-card>

    <HostFormDrawer
      v-model="drawer.visible"
      :host="drawer.host"
      :groups="groups"
      @saved="load"
    />
    <GroupManager v-model="groupManager" :groups="groups" @changed="load" />
  </div>
</template>

<style scoped>
.toolbar__group {
  width: 170px;
}
.toolbar__search {
  width: 240px;
}
@media (max-width: 991px) {
  .toolbar__group,
  .toolbar__search {
    width: 100%;
  }
}
.hosts__table {
  cursor: pointer;
}
.host-name {
  font-weight: 500;
}
.host-address {
  font-size: 12px;
}
</style>
