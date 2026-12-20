<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { monitorApi } from '../api'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 要编辑的监测项；为空表示新增
  monitor: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const formRef = ref()
const saving = ref(false)
const creating = computed(() => !props.monitor)

const INTERVAL_OPTIONS = [
  { value: 30, label: '每隔 30 秒' },
  { value: 60, label: '每隔 1 分钟' },
  { value: 180, label: '每隔 3 分钟' },
  { value: 300, label: '每隔 5 分钟' },
  { value: 600, label: '每隔 10 分钟' },
  { value: 1800, label: '每隔 30 分钟' },
]

function blankForm() {
  return {
    name: '',
    target: '',
    interval_seconds: 60,
    timeout_seconds: 3,
    enabled: true,
  }
}
const form = reactive(blankForm())

const rules = {
  name: [{ required: true, message: '请输入监测项名称', trigger: 'blur' }],
  target: [
    { required: true, message: '请输入 IP 地址或域名', trigger: 'blur' },
    {
      validator: (rule, value, callback) => {
        const text = (value || '').trim()
        if (!text) return callback() // 空的话上面的 required 会提示
        if (/\s/.test(text)) return callback(new Error('地址里不能有空格'))
        if (text.startsWith('-') || !/^[0-9A-Za-z._:-]+$/.test(text)) {
          return callback(new Error('请填写 IP 地址或域名，例如 192.168.1.10'))
        }
        callback()
      },
      trigger: 'blur',
    },
  ],
  interval_seconds: [{ required: true, message: '请选择检测间隔', trigger: 'change' }],
}

// 每次打开抽屉时，根据是新增还是编辑来填写表单
watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return
    Object.assign(form, blankForm())
    if (props.monitor) {
      Object.assign(form, {
        name: props.monitor.name,
        target: props.monitor.target,
        interval_seconds: props.monitor.interval_seconds,
        timeout_seconds: props.monitor.timeout_seconds,
        enabled: props.monitor.enabled,
      })
    }
  },
)

async function submit() {
  if (!(await formRef.value.validate().catch(() => false))) return
  saving.value = true
  try {
    const payload = {
      name: form.name.trim(),
      target: form.target.trim(),
      interval_seconds: Number(form.interval_seconds),
      timeout_seconds: Number(form.timeout_seconds),
      enabled: form.enabled,
    }
    if (creating.value) await monitorApi.create(payload)
    else await monitorApi.update(props.monitor.id, payload)
    ElMessage.success(creating.value ? '监测项已添加' : '监测项已保存')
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
    :title="creating ? '新增监测项' : `编辑监测项：${monitor?.name}`"
    size="min(520px, 100vw)"
    :close-on-click-modal="false"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="名称" prop="name">
        <el-input v-model="form.name" placeholder="例如：路由器、官网服务器、NAS" />
      </el-form-item>

      <el-form-item label="监测地址" prop="target">
        <el-input v-model="form.target" placeholder="IP 地址或域名，例如 192.168.1.10" />
        <div class="form-drawer__hint">
          填 IP（如 192.168.1.10）或域名（如 baidu.com），工作台会定期 ping 它。
          有些服务器设置了不响应 ping，会显示“不通”，其实服务是好的，这种情况等以后的端口、网址检测再用。
        </div>
      </el-form-item>

      <el-form-item label="检测间隔" prop="interval_seconds">
        <el-select v-model="form.interval_seconds" style="width: 100%">
          <el-option v-for="option in INTERVAL_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </el-form-item>

      <el-form-item label="超时时间（秒）">
        <el-input-number v-model="form.timeout_seconds" :min="1" :max="30" style="width: 100%" />
        <div class="form-drawer__hint">一次 ping 最多等这么久，没回应就算这一次失败。</div>
      </el-form-item>

      <el-form-item label="启用">
        <el-switch v-model="form.enabled" />
        <span class="form-drawer__hint form-drawer__hint--inline">
          {{ form.enabled ? '按设置的时间间隔自动检测' : '只是保存，不会自动检测' }}
        </span>
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">{{ creating ? '添加' : '保存' }}</el-button>
    </template>
  </el-drawer>
</template>

<style scoped>
.form-drawer__hint {
  width: 100%;
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}
.form-drawer__hint--inline {
  width: auto;
  margin-top: 0;
  margin-left: 10px;
}
</style>
