<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { useUserStore } from '../stores/user'

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const formRef = ref()
const loading = ref(false)
const form = reactive({ username: '', password: '' })

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

// 只放行站内路径，防止 redirect 被用来跳到别的网站
function safeRedirect(raw) {
  if (typeof raw !== 'string' || !raw.startsWith('/') || raw.startsWith('//')) return '/'
  return raw
}

// 同步的标志：回车可能同时触发表单提交和按键事件，靠它在第一次调用时立刻拦住第二次
let inFlight = false

async function submit() {
  if (inFlight) return
  inFlight = true
  try {
    const valid = await formRef.value?.validate().catch(() => false)
    if (!valid) return

    loading.value = true
    try {
      await store.login({ ...form }) // 传副本
      form.password = '' // 清掉明文
      await router.replace(safeRedirect(route.query.redirect))
    } catch (error) {
      // 接口拦截器只负责登录过期跳转，不弹提示，所以错误在这里提示
      ElMessage.error(errorMessage(error))
    } finally {
      loading.value = false
    }
  } finally {
    inFlight = false
  }
}
</script>

<template>
  <div class="login">
    <el-card shadow="always" class="login__card">
      <div class="login__brand">
        <el-icon :size="28"><Cpu /></el-icon>
        <span>运维工作台</span>
      </div>
      <p class="login__hint">
        第一次使用：账号 <b>admin</b>，密码 <b>admin123</b>。登录后需要先改一个自己的密码。
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" autocomplete="username" placeholder="请输入用户名" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入密码"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-button type="primary" class="login__submit" :loading="loading" @click="submit">
          登录
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.login {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 16px;
  background:
    radial-gradient(circle at 50% 0%, rgba(245, 145, 69, 0.09), transparent 55%),
    var(--tm-bg);
}
.login__card {
  width: 380px;
  max-width: 100%;
  border: 1px solid var(--tm-border);
  border-radius: 16px;
}
.login__card :deep(.el-card__body) {
  padding: 28px 26px 26px;
}
.login__brand {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--tm-fg);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.login__brand .el-icon {
  color: var(--tm-accent);
}
.login__hint {
  margin: 14px 0 22px;
  padding: 10px 12px;
  border: 1px solid var(--tm-border);
  border-left: 3px solid var(--tm-accent);
  border-radius: 8px;
  background: #fafaf8;
  color: var(--tm-fg-soft);
  font-size: 12.5px;
  line-height: 1.7;
}
.login__hint b {
  color: var(--tm-fg);
  font-weight: 700;
}
.login__submit {
  width: 100%;
  height: 42px;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.08em;
}
</style>
