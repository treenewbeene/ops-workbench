<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { hostApi } from '../api'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 要编辑的主机；为空表示新增
  host: { type: Object, default: null },
  groups: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const formRef = ref()
const saving = ref(false)
const creating = computed(() => !props.host)
const form = reactive(blankForm())

function blankForm() {
  return {
    name: '',
    address: '',
    port: 22,
    username: 'root',
    group_id: 0,
    auth_type: 'password',
    password: '',
    private_key: '',
    passphrase: '',
    notes: '',
  }
}

// 每次打开抽屉时，根据是新增还是编辑来填写表单
watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return
    Object.assign(form, blankForm())
    if (props.host) {
      Object.assign(form, {
        name: props.host.name,
        address: props.host.address,
        port: props.host.port,
        username: props.host.username,
        group_id: props.host.group_id || 0,
        auth_type: props.host.auth_type,
        notes: props.host.notes || '',
      })
    }
  },
)

function checkPort(rule, value, callback) {
  const port = Number(value)
  if (!Number.isInteger(port) || port < 1 || port > 65535) callback(new Error('端口是 1 到 65535 之间的整数'))
  else callback()
}

// 新增主机时凭据必填。编辑时留空表示不改；但如果换了认证方式，新方式需要的凭据必须填
const needPassword = computed(
  () => form.auth_type === 'password' && (creating.value || props.host?.auth_type !== 'password'),
)
const needKey = computed(
  () => form.auth_type === 'key' && (creating.value || props.host?.auth_type !== 'key'),
)

const rules = {
  name: [{ required: true, message: '请输入主机名称', trigger: 'blur' }],
  address: [{ required: true, message: '请输入 IP 地址或域名', trigger: 'blur' }],
  port: [{ required: true, message: '请输入端口', trigger: 'blur' }, { validator: checkPort, trigger: 'blur' }],
  username: [{ required: true, message: '请输入登录用户名', trigger: 'blur' }],
  password: [
    {
      validator: (rule, value, callback) =>
        needPassword.value && !value ? callback(new Error('请输入这台主机的登录密码')) : callback(),
      trigger: 'blur',
    },
  ],
  private_key: [
    {
      validator: (rule, value, callback) =>
        needKey.value && !value ? callback(new Error('请粘贴私钥内容')) : callback(),
      trigger: 'blur',
    },
  ],
}

async function submit() {
  if (!(await formRef.value.validate().catch(() => false))) return
  saving.value = true
  try {
    const payload = {
      name: form.name.trim(),
      address: form.address.trim(),
      port: Number(form.port),
      username: form.username.trim(),
      group_id: Number(form.group_id) || 0,
      auth_type: form.auth_type,
      notes: form.notes,
    }
    // 凭据只在填了的时候才提交
    if (form.password) payload.password = form.password
    if (form.private_key) {
      payload.private_key = form.private_key
      if (form.passphrase) payload.passphrase = form.passphrase
    }
    if (creating.value) await hostApi.create(payload)
    else await hostApi.update(props.host.id, payload)
    ElMessage.success(creating.value ? '主机已添加' : '主机已保存')
    emit('saved')
    emit('update:modelValue', false)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="creating ? '新增主机' : `编辑主机：${host?.name}`"
    size="min(560px, 100vw)"
    :close-on-click-modal="false"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="名称" prop="name">
        <el-input v-model="form.name" placeholder="例如：测试机、官网服务器" />
      </el-form-item>
      <el-form-item label="分组" prop="group_id">
        <el-select v-model="form.group_id" style="width: 100%">
          <el-option label="未分组" :value="0" />
          <el-option v-for="group in groups" :key="group.id" :label="group.name" :value="group.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="地址" prop="address">
        <el-input v-model="form.address" placeholder="IP 地址或域名，例如 192.168.1.10" />
      </el-form-item>
      <el-form-item label="端口" prop="port">
        <el-input-number v-model="form.port" :min="1" :max="65535" :controls="false" style="width: 100%" />
      </el-form-item>
      <el-form-item label="登录用户名" prop="username">
        <el-input v-model="form.username" placeholder="例如 root" />
      </el-form-item>
      <el-form-item label="认证方式">
        <el-radio-group v-model="form.auth_type">
          <el-radio-button value="password">密码</el-radio-button>
          <el-radio-button value="key">私钥</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <el-form-item v-if="form.auth_type === 'password'" label="登录密码" prop="password">
        <el-input
          v-model="form.password"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="creating ? '请输入密码' : '留空表示不修改'"
        />
      </el-form-item>
      <template v-else>
        <el-form-item label="私钥" prop="private_key">
          <el-input
            v-model="form.private_key"
            type="textarea"
            :rows="6"
            :placeholder="creating ? '粘贴私钥文件的全部内容（以 -----BEGIN 开头）' : '留空表示不修改'"
          />
        </el-form-item>
        <el-form-item label="私钥口令（私钥没设口令就不用填）" prop="passphrase">
          <el-input v-model="form.passphrase" type="password" show-password autocomplete="new-password" />
        </el-form-item>
      </template>

      <el-form-item label="备注" prop="notes">
        <el-input v-model="form.notes" type="textarea" :rows="2" placeholder="可选" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">{{ creating ? '添加' : '保存' }}</el-button>
    </template>
  </el-drawer>
</template>
