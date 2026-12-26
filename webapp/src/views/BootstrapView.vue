<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api/client'

// 启动/引导页（详细设计 4.1）：状态检查 + 数据引导更新
const router = useRouter()
const state = ref('loading') // loading/ready/no_data/error
const progress = ref(0)
const updating = ref(false)
const updateMessage = ref('')
let timer = null

async function check() {
  try {
    const s = await api.status()
    if (s.state === 'ready') {
      state.value = 'ready'
      router.replace('/')
      return
    }
    state.value = s.state === 'manual_data' ? 'manual_data' : 'no_data'
    updating.value = !!s.updating
    if (s.updating) {
      progress.value = Math.round((s.updateProgress || 0) * 100)
      updateMessage.value = `更新中 ${progress.value}%`
    } else if (s.updateState === 'failed') {
      updateMessage.value = `上次更新失败：${s.updateMessage || '未知原因'}（旧数据已保留，可重试）`
    }
  } catch {
    state.value = 'error'
  }
}

async function doImportLocal() {
  updating.value = true
  updateMessage.value = '正在导入本地数据文件…'
  try {
    await api.importLocal()
    ElMessage.info('导入已开始，请稍候…')
  } catch (e) {
    updating.value = false
    ElMessage.error(e.message || '导入启动失败')
  }
}

async function doUpdate() {
  updating.value = true
  updateMessage.value = '更新中…'
  try {
    await api.startUpdate()
    ElMessage.info('更新已开始，请稍候…')
  } catch (e) {
    updating.value = false
    ElMessage.error(e.message || '更新失败')
  }
}

onMounted(() => {
  check()
  // 每 3 秒自动重试：服务慢启动时自动恢复，更新中显示进度，失败显示原因
  timer = setInterval(async () => {
    if (state.value === 'error' || state.value === 'no_data' || updating.value) {
      try {
        const s = await api.status()
        if (s.state === 'ready') {
          updating.value = false
          if (state.value !== 'loading') ElMessage.success('更新完成，进入搜索页')
          router.replace('/')
        } else {
          state.value = 'no_data'
          updating.value = !!s.updating
          if (s.updating) {
            progress.value = Math.round((s.updateProgress || 0) * 100)
            updateMessage.value = `更新中 ${progress.value}%`
          } else if (s.updateState === 'failed') {
            updating.value = false
            updateMessage.value = `更新失败：${s.updateMessage || '未知原因'}（旧数据已保留，可重试）`
          }
        }
      } catch {
        state.value = 'error'
      }
    }
  }, 3000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="bootstrap">
    <h2>SekaLingo（語学のセカイ）</h2>
    <p class="subtitle">PJSK 爱好者的日语学习例句检索工具</p>
    <el-card class="panel">
      <template v-if="state === 'loading'">
        <p>正在检查剧情数据与索引…</p>
        <el-progress :percentage="100" :indeterminate="true" />
      </template>
      <template v-else-if="state === 'manual_data'">
        <el-alert type="success" :closable="false" title="检测到手动放入的数据文件"
                  description="数据目录中发现了剧情数据（story_jp 目录或 zip 压缩包），点击下方按钮即可导入并重建索引。" />
        <div class="row">
          <el-button type="primary" :loading="updating" @click="doImportLocal">导入本地数据文件</el-button>
          <span class="msg">{{ updateMessage }}</span>
        </div>
        <el-progress v-if="updating" :percentage="progress" :stroke-width="8" class="up-progress" />
      </template>
      <template v-else-if="state === 'no_data'">
        <el-alert type="warning" :closable="false" title="请先更新剧情数据"
                  description="未找到剧情数据或数据损坏，更新后即可开始检索。失败时旧数据会保留。" />
        <div class="row">
          <el-button type="primary" :loading="updating" @click="doUpdate">一键更新</el-button>
          <span class="msg">{{ updateMessage }}</span>
        </div>
        <el-progress v-if="updating" :percentage="progress" :stroke-width="8" class="up-progress" />
        <p class="tip">手动导入：将符合格式的数据文件放入软件数据目录后重启服务（数据目录位置见 README）。</p>
      </template>
      <template v-else-if="state === 'error'">
        <el-alert type="error" :closable="false" title="无法连接服务"
                  description="请先运行后端启动脚本，或检查端口是否被占用。" />
        <div class="row"><el-button @click="check">重试</el-button></div>
      </template>
    </el-card>
  </div>
</template>

<style scoped>
.bootstrap { max-width: 560px; margin: 60px auto; text-align: center; }
.subtitle { color: #909399; font-size: 13px; margin-top: -8px; }
.panel { text-align: left; }
.row { margin-top: 16px; display: flex; gap: 12px; align-items: center; }
.msg { color: #909399; font-size: 13px; }
.tip { color: #c0c4cc; font-size: 12px; margin-top: 12px; }
.up-progress { margin-top: 12px; }
</style>
