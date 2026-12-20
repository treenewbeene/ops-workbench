<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { systemApi } from '../api'
import { describeDetail, formatTime } from '../utils/format'

const loading = ref(true)
const overview = ref({ host_count: 0, group_count: 0, hosts: [], logs: [] })

onMounted(async () => {
  try {
    overview.value = (await systemApi.overview()).data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div v-loading="loading" class="page">
    <!-- 数字卡片：手机上每行两个，宽屏上每行三个 -->
    <el-row :gutter="12" class="stats">
      <el-col :xs="12" :sm="8">
        <el-card shadow="never" class="stats__card">
          <div class="stats__label">主机</div>
          <div class="stats__value">{{ overview.host_count }}</div>
        </el-card>
      </el-col>
      <el-col :xs="12" :sm="8">
        <el-card shadow="never" class="stats__card">
          <div class="stats__label">分组</div>
          <div class="stats__value">{{ overview.group_count }}</div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="8">
        <el-card shadow="never" class="stats__card stats__card--action">
          <div class="stats__label">接入一台服务器</div>
          <el-button type="primary" @click="$router.push({ name: 'hosts' })">去添加主机</el-button>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="12">
      <el-col :xs="24" :md="14">
        <el-card shadow="never" class="panel">
          <template #header>
            <div class="panel__header">
              <span>最近操作</span>
              <el-button link type="primary" @click="$router.push({ name: 'logs' })">全部记录</el-button>
            </div>
          </template>
          <el-table :data="overview.logs" size="small" :show-header="false">
            <el-table-column min-width="140">
              <template #default="{ row }">
                <div class="muted">{{ formatTime(row.created_at) }}</div>
              </template>
            </el-table-column>
            <el-table-column min-width="200">
              <template #default="{ row }">
                <span>{{ row.label }}</span>
                <span v-if="describeDetail(row)" class="muted"> · {{ describeDetail(row) }}</span>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="overview.logs.length === 0" description="还没有操作记录" :image-size="60" />
        </el-card>
      </el-col>

      <el-col :xs="24" :md="10">
        <el-card shadow="never" class="panel">
          <template #header><span>最近添加的主机</span></template>
          <div v-for="host in overview.hosts" :key="host.id" class="host-row">
            <div class="host-row__text">
              <div class="host-row__name">{{ host.name }}</div>
              <div class="muted">{{ host.address }}:{{ host.port }}</div>
            </div>
            <el-button
              link
              type="primary"
              @click="$router.push({ name: 'terminal', params: { id: host.id } })"
            >
              连接
            </el-button>
          </div>
          <el-empty
            v-if="overview.hosts.length === 0"
            description="还没有主机。添加一台之后就能在浏览器里打开它的终端"
            :image-size="60"
          />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.stats {
  margin-bottom: 12px;
}
.stats__card {
  margin-bottom: 12px;
}
.stats__label {
  color: var(--muted);
  font-size: 13px;
}
.stats__value {
  margin-top: 6px;
  font-size: 30px;
  font-weight: 600;
  line-height: 1.2;
}
.stats__card--action {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  min-height: 84px;
}
.panel {
  margin-bottom: 12px;
}
.panel__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.host-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid #f0f2f5;
}
.host-row:last-of-type {
  border-bottom: none;
}
.host-row__name {
  font-weight: 500;
}
</style>
