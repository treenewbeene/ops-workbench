<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api/http'
import { scheduleApi, taskApi } from '../api'
import { formatTime } from '../utils/format'

const props = defineProps({
  // 抽屉是否打开
  modelValue: { type: Boolean, default: false },
  // 要编辑的任务；为空表示新增
  task: { type: Object, default: null },
  // 可以选的主机
  hosts: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const formRef = ref()
const saving = ref(false)
const creating = computed(() => !props.task)

const KIND_OPTIONS = [
  { value: 'interval', label: '每隔若干分钟' },
  { value: 'daily', label: '每天固定时间' },
  { value: 'weekly', label: '每周固定时间' },
  { value: 'cron', label: 'Cron 表达式' },
]
const WEEKDAY_OPTIONS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((label, index) => ({
  label,
  value: index + 1,
}))

function blankForm() {
  return {
    name: '',
    target: 'host',
    host_id: null,
    command: '',
    schedule_kind: 'daily',
    interval_minutes: 30,
    at_time: '03:30',
    weekday: 1,
    cron: '*/10 * * * *',
    timeout_seconds: 60,
    enabled: true,
  }
}
const form = reactive(blankForm())

const rules = {
  name: [{ required: true, message: '请输入任务名称', trigger: 'blur' }],
  command: [{ required: true, message: '请输入要执行的命令', trigger: 'blur' }],
  host_id: [
    {
      validator: (rule, value, callback) =>
        form.target === 'host' && !value ? callback(new Error('请选择一台主机')) : callback(),
      trigger: 'change',
    },
  ],
}

// ---------- 接下来几次执行时间的预览 ----------

const preview = ref([])
const previewError = ref('')
let previewTimer
// 每次发请求前加一。请求回来时如果对不上，说明用户在这期间又改了，这次的结果就不要了
let previewSeq = 0

function scheduleFilled() {
  if (form.schedule_kind === 'interval') return form.interval_minutes >= 1
  if (form.schedule_kind === 'cron') return !!form.cron && !!form.cron.trim()
  if (form.schedule_kind === 'weekly') return !!form.at_time && !!form.weekday
  return !!form.at_time
}

function refreshPreview() {
  clearTimeout(previewTimer)
  preview.value = []
  previewError.value = ''
  if (!scheduleFilled()) return
  const params = {
    schedule_kind: form.schedule_kind,
    interval_minutes: form.schedule_kind === 'interval' ? form.interval_minutes : undefined,
    at_time: ['daily', 'weekly'].includes(form.schedule_kind) ? form.at_time : undefined,
    weekday: form.schedule_kind === 'weekly' ? form.weekday : undefined,
    cron: form.schedule_kind === 'cron' ? form.cron.trim() : undefined,
  }
  const seq = ++previewSeq
  // 等用户停顿一下再问后端，免得每敲一个字就发一次请求
  previewTimer = setTimeout(async () => {
    try {
      const { data } = await scheduleApi.preview(params)
      if (seq === previewSeq) preview.value = data
    } catch (error) {
      if (seq === previewSeq) previewError.value = errorMessage(error)
    }
  }, 400)
}

watch(
  () => [form.schedule_kind, form.interval_minutes, form.at_time, form.weekday, form.cron],
  refreshPreview,
)

// 每次打开抽屉时，根据是新增还是编辑来填写表单
watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) {
      // 关掉抽屉后，还在路上的预览结果不要了
      previewSeq++
      return
    }
    Object.assign(form, blankForm())
    if (props.task) {
      Object.assign(form, {
        name: props.task.name,
        target: props.task.target,
        host_id: props.task.host_id,
        command: props.task.command,
        schedule_kind: props.task.schedule_kind,
        interval_minutes: props.task.interval_minutes || 30,
        at_time: props.task.at_time || '03:30',
        weekday: props.task.weekday || 1,
        cron: props.task.cron || '',
        timeout_seconds: props.task.timeout_seconds,
        enabled: props.task.enabled,
      })
    } else if (props.hosts.length) {
      // 新增时默认选第一台主机，省得每次都要点
      form.host_id = props.hosts[0].id
    }
    refreshPreview()
  },
)

async function submit() {
  if (!(await formRef.value.validate().catch(() => false))) return
  saving.value = true
  try {
    const payload = {
      name: form.name.trim(),
      target: form.target,
      host_id: form.target === 'host' ? form.host_id : null,
      command: form.command,
      schedule_kind: form.schedule_kind,
      interval_minutes: form.schedule_kind === 'interval' ? form.interval_minutes : null,
      at_time: ['daily', 'weekly'].includes(form.schedule_kind) ? form.at_time : null,
      weekday: form.schedule_kind === 'weekly' ? form.weekday : null,
      cron: form.schedule_kind === 'cron' ? form.cron.trim() : null,
      timeout_seconds: form.timeout_seconds,
      enabled: form.enabled,
    }
    if (creating.value) await taskApi.create(payload)
    else await taskApi.update(props.task.id, payload)
    ElMessage.success(creating.value ? '任务已添加' : '任务已保存')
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
    :title="creating ? '新增任务' : `编辑任务：${task?.name}`"
    size="min(560px, 100vw)"
    :close-on-click-modal="false"
    destroy-on-close
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="名称" prop="name">
        <el-input v-model="form.name" placeholder="例如：每天看一眼磁盘空间" />
      </el-form-item>

      <el-form-item label="在哪里执行">
        <el-radio-group v-model="form.target">
          <el-radio-button value="host">远程主机</el-radio-button>
          <el-radio-button value="local">本机</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <el-form-item v-if="form.target === 'host'" label="主机" prop="host_id">
        <el-select v-model="form.host_id" style="width: 100%" placeholder="选择一台主机">
          <el-option v-for="host in hosts" :key="host.id" :label="host.name" :value="host.id">
            <span>{{ host.name }}</span>
            <span class="form-drawer__option-hint">{{ host.address }}:{{ host.port }}</span>
          </el-option>
        </el-select>
        <div class="form-drawer__hint">
          还没有主机？先去「主机管理」添加一台。主机上的登录账号是什么，命令就用什么身份执行。
        </div>
      </el-form-item>
      <el-form-item v-else>
        <div class="form-drawer__hint">
          命令会在运行工作台的这台电脑上执行，只填你自己信任的命令。
        </div>
      </el-form-item>

      <el-form-item label="命令" prop="command">
        <el-input
          v-model="form.command"
          type="textarea"
          :rows="5"
          placeholder="例如：df -h、docker ps、/opt/scripts/backup.sh"
        />
        <div class="form-drawer__hint">
          命令的输出会被保存下来，之后可以在执行记录里看。远程执行用的是不加载个人配置的命令行，
          提示找不到命令时，把路径写完整。
        </div>
      </el-form-item>

      <el-form-item label="执行周期">
        <el-select v-model="form.schedule_kind" style="width: 100%">
          <el-option v-for="option in KIND_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </el-form-item>

      <el-form-item v-if="form.schedule_kind === 'interval'" label="每隔多少分钟执行一次">
        <el-input-number v-model="form.interval_minutes" :min="1" :max="1440" style="width: 100%" />
      </el-form-item>
      <el-form-item v-else-if="form.schedule_kind === 'weekly'" label="星期几、几点">
        <div class="form-drawer__inline">
          <el-select v-model="form.weekday" class="form-drawer__inline-item">
            <el-option v-for="option in WEEKDAY_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
          <el-time-picker
            v-model="form.at_time"
            class="form-drawer__inline-item"
            format="HH:mm"
            value-format="HH:mm"
            :clearable="false"
            placeholder="几点几分"
          />
        </div>
      </el-form-item>
      <el-form-item v-else-if="form.schedule_kind === 'daily'" label="几点几分">
        <el-time-picker
          v-model="form.at_time"
          style="width: 100%"
          format="HH:mm"
          value-format="HH:mm"
          :clearable="false"
          placeholder="选择时间"
        />
      </el-form-item>
      <el-form-item v-else label="Cron 表达式">
        <el-input v-model="form.cron" placeholder="分 时 日 月 周，例如 */10 9-18 * * 1-5" />
        <div class="form-drawer__hint">
          五段，用空格隔开：分 时 日 月 周。周那里 0 和 7 都是周日，1 是周一。上面的例子是“周一到周五 9 点到 18 点，每 10 分钟”。
        </div>
      </el-form-item>

      <div class="form-drawer__preview">
        <div class="form-drawer__preview-title">接下来 5 次执行时间</div>
        <div v-if="previewError" class="form-drawer__preview-error">{{ previewError }}</div>
        <ol v-else-if="preview.length" class="form-drawer__preview-list">
          <li v-for="(time, index) in preview" :key="index">{{ formatTime(time) }}</li>
        </ol>
        <div v-else class="muted">填好周期后，这里会显示最近的几次执行时间</div>
      </div>

      <el-form-item label="超时时间（秒）">
        <el-input-number v-model="form.timeout_seconds" :min="1" :max="3600" style="width: 100%" />
        <div class="form-drawer__hint">超过这个时间还没结束就不再等，这一次记为超时。</div>
      </el-form-item>

      <el-form-item label="启用">
        <el-switch v-model="form.enabled" />
        <span class="form-drawer__hint form-drawer__hint--inline">
          {{ form.enabled ? '到点会自动执行' : '只是保存，不会自动执行' }}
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
.form-drawer__inline {
  display: flex;
  gap: 10px;
  width: 100%;
}
.form-drawer__inline-item {
  flex: 1;
}
.form-drawer__option-hint {
  float: right;
  margin-right: 20px;
  color: var(--muted);
  font-size: 12px;
}
.form-drawer__preview {
  width: 100%;
  margin-bottom: 18px;
  padding: 10px 14px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  font-size: 13px;
  line-height: 1.8;
}
.form-drawer__preview-title {
  font-weight: 500;
}
.form-drawer__preview-list {
  margin: 0;
  padding-left: 20px;
  color: var(--el-text-color-regular);
}
.form-drawer__preview-error {
  color: var(--el-color-danger);
}
</style>
