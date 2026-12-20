<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { useUserStore } from '../stores/user'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const formRef = ref()
const loading = ref(false)
const form = reactive({ old_password: '', new_password: '', confirm: '' })

// true 表示还在用初始密码：不改掉就不能使用其他功能
const forced = computed(() => store.mustChangePassword)

function sameAsNewPassword(rule, value, callback) {
  if (value !== form.new_password) callback(new Error('两次输入的新密码不一致'))
  else callback()
}

const rules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 128, message: '新密码至少 8 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再输入一次新密码', trigger: 'blur' },
    { validator: sameAsNewPassword, trigger: 'blur' },
  ],
}

async function submit() {
  if (!(await formRef.value.validate().catch(() => false))) return
  loading.value = true
  try {
    await store.changePassword({
      old_password: form.old_password,
      new_password: form.new_password,
    })
    ElMessage.success('密码已修改')
    router.replace(typeof route.query.redirect === 'string' ? route.query.redirect : '/')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="page">
    <el-alert
      v-if="forced"
      type="warning"
      show-icon
      :closable="false"
      title="还在使用初始密码"
      message="为了安全，请先设置一个自己的密码（至少 8 位）。改完之后才能使用工作台的其他功能。"
      class="password__alert"
    />
    <el-card shadow="never" class="password__card">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
        <el-form-item label="原密码" prop="old_password">
          <el-input v-model="form.old_password" type="password" show-password autocomplete="current-password" />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input v-model="form.new_password" type="password" show-password autocomplete="new-password" placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="再输入一次新密码" prop="confirm">
          <el-input v-model="form.confirm" type="password" show-password autocomplete="new-password" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" :loading="loading" @click="submit">保存新密码</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.password__alert {
  margin-bottom: 14px;
}
.password__card {
  max-width: 460px;
}
</style>
