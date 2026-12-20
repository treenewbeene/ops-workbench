<script setup>
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorMessage } from '../api/http'
import { groupApi } from '../api'

defineProps({
  modelValue: { type: Boolean, default: false },
  groups: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'changed'])

const newName = ref('')

// 每个操作成功后通知父页面重新加载数据
async function run(action, successText) {
  try {
    await action()
    if (successText) ElMessage.success(successText)
    emit('changed')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function add() {
  const name = newName.value.trim()
  if (!name) return
  run(async () => {
    await groupApi.create(name)
    newName.value = ''
  }, '分组已添加')
}

async function rename(group) {
  let value
  try {
    ({ value } = await ElMessageBox.prompt('请输入新的分组名称', '修改分组', {
      inputValue: group.name,
      confirmButtonText: '保存',
      cancelButtonText: '取消',
    }))
  } catch {
    return
  }
  if (!value?.trim() || value.trim() === group.name) return
  run(() => groupApi.rename(group.id, value.trim()))
}

async function remove(group) {
  try {
    await ElMessageBox.confirm(
      `删除分组“${group.name}”后，组里的 ${group.host_count} 台主机会变成“未分组”，主机本身不会被删除。`,
      '删除分组',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  run(() => groupApi.remove(group.id))
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    title="管理分组"
    width="min(480px, 92vw)"
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <div class="group-add">
      <el-input v-model="newName" placeholder="新分组的名称，例如：生产环境" @keyup.enter="add" />
      <el-button type="primary" @click="add">添加</el-button>
    </div>
    <div v-for="group in groups" :key="group.id" class="group-row">
      <span class="group-row__name">{{ group.name }}</span>
      <span class="muted">{{ group.host_count }} 台</span>
      <el-button link type="primary" @click="rename(group)">改名</el-button>
      <el-button link type="danger" @click="remove(group)">删除</el-button>
    </div>
    <el-empty v-if="groups.length === 0" description="还没有分组。不分组也可以正常使用主机" :image-size="60" />
  </el-dialog>
</template>

<style scoped>
.group-add {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}
.group-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--tm-border);
}
.group-row__name {
  flex: 1;
  font-weight: 700;
}
</style>
