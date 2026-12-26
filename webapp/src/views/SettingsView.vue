<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { QuestionFilled } from '@element-plus/icons-vue'
import { api } from '../api/client'
import { applyTheme, DEFAULT_THEME, THEME_GROUPS } from '../theme'
import { STORY_TYPE_LABELS, GROUP_LABELS } from '../api/types'

const toleranceHelpVisible = ref(false)
const toleranceHelp = [
  { level: '弱（默认）', desc: '精确匹配：不启用拼写容错' },
  { level: '中', desc: '拼写容错变体（如 ば/は 类写法的宽容匹配）' },
  { level: '强', desc: '中容错的全部功能 + 相近词条（聞こえる ↔ 聞く 等）' },
]

const storyTypeOptions = Object.entries(STORY_TYPE_LABELS).map(([v, l]) => ({ value: v, label: l }))
const groupOptions = Object.entries(GROUP_LABELS).map(([v, l]) => ({ value: v, label: l }))

// 设置页（详细设计 4.6）：个性化设置 + 剧情数据维护（一键更新）
const form = ref({})
const loading = ref(false)
const updating = ref(false)
const updateMessage = ref('')
const updatePercent = ref(0)
const dataStatus = ref(null) // {dataVersion, latestEvent, latestMain}
let pollTimer = null

onMounted(async () => {
  try {
    form.value = await api.getSettings()
  } catch (e) {
    ElMessage.error(e.message)
  }
  refreshDataStatus()
})

async function refreshDataStatus() {
  try {
    const s = await api.status()
    dataStatus.value = s
  } catch { /* 服务未就绪时忽略 */ }
}

function pickTheme(t) {
  form.value.theme_color = t.color
  applyTheme(t.color) // 点击即时换肤，保存后持久化
}

async function save() {
  loading.value = true
  try {
    form.value = await api.putSettings(form.value)
    applyTheme(form.value.theme_color || DEFAULT_THEME)
    ElMessage.success('设置已保存，即时生效')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function resetDefaults() {
  try {
    await ElMessageBox.confirm('确认恢复全部默认设置？主题色、容错级别等都会还原。', '恢复默认设置', { type: 'warning' })
  } catch { return }
  try {
    form.value = await api.resetSettings()
    applyTheme(form.value.theme_color || DEFAULT_THEME)
    ElMessage.success('已恢复默认设置')
  } catch (e) {
    ElMessage.error(e.message || '恢复失败')
  }
}

async function doUpdate() {
  updating.value = true
  updateMessage.value = ''
  updatePercent.value = 0
  try {
    await api.startUpdate()
    ElMessage.info('更新已开始，请稍候…')
    pollTimer = setInterval(async () => {
      try {
        const s = await api.status()
        if (s.updating) {
          updatePercent.value = Math.round((s.updateProgress || 0) * 100)
          updateMessage.value = `更新中 ${updatePercent.value}%（可离开本页，完成后自动提示）`
        } else if (s.updateState === 'success') {
          clearInterval(pollTimer)
          updating.value = false
          updateMessage.value = ''
          refreshDataStatus()
          ElMessage.success('更新完成，可查询最新剧情')
        } else if (s.updateState === 'failed') {
          clearInterval(pollTimer)
          updating.value = false
          updateMessage.value = `更新失败：${s.updateMessage || '未知原因'}（旧数据已保留，可重试）`
          ElMessage.error(updateMessage.value)
        }
      } catch { /* 轮询错误忽略 */ }
    }, 2000)
  } catch (e) {
    updating.value = false
    ElMessage.error(e.message || '更新启动失败')
  }
}
</script>

<template>
  <el-card shadow="never">
    <template #header>个性化设置</template>
    <el-form label-width="150px" class="form">
      <el-form-item label="匹配容错级别">
        <el-radio-group v-model="form.tolerance">
          <el-radio-button value="weak">弱（默认）</el-radio-button>
          <el-radio-button value="medium">中</el-radio-button>
          <el-radio-button value="strong">强</el-radio-button>
        </el-radio-group>
        <el-button circle size="small" text class="help-btn" title="容错级别说明"
                   @click="toleranceHelpVisible = true">
          <el-icon><QuestionFilled /></el-icon>
        </el-button>
      </el-form-item>
      <el-dialog v-model="toleranceHelpVisible" title="匹配容错级别说明" width="560px">
        <el-table :data="toleranceHelp" size="small" border>
          <el-table-column prop="level" label="级别" width="90" />
          <el-table-column prop="desc" label="说明" min-width="420" />
        </el-table>
        <p class="help-tip">
          假名 ↔ 汉字互通由单独的「假名汉字互通」开关控制（默认开启），
          与容错级别无关；带形态通配符的多段查询同样生效
          （如 [N]とともに 可命中「皆と共に」）。
        </p>
      </el-dialog>
      <el-form-item label="口语缩约等价">
        <el-switch v-model="form.contraction_enabled" />
        <span class="tip">ではない ↔ じゃない 双向互查（默认开启）</span>
      </el-form-item>
      <el-form-item label="假名汉字互通">
        <el-switch v-model="form.kana_kanji_enabled" />
        <span class="tip">とともに ↔ と共に 按读音互通（默认开启；关闭后假名查询严格匹配假名写法）</span>
      </el-form-item>
      <el-form-item label="主题色">
        <div class="theme-picker">
          <div v-for="g in THEME_GROUPS" :key="g.name" class="theme-group">
            <div class="theme-group-name">{{ g.name }}</div>
            <div class="theme-swatches">
              <el-tooltip v-for="t in g.items" :key="t.name" :content="t.name" placement="top">
                <div class="swatch" :title="t.name"
                     :class="{ active: (form.theme_color || DEFAULT_THEME) === t.color }"
                     :style="{ background: t.color }" @click="pickTheme(t)"></div>
              </el-tooltip>
            </div>
          </div>
        </div>
        <div class="tip theme-tip">选择后立即预览，点击「保存设置」持久化（默认蓝 / 5 团体 / 26 角色代表色）</div>
      </el-form-item>
      <el-form-item label="默认排序">
        <el-radio-group v-model="form.default_sort">
          <el-radio-button value="relevance">相关度</el-radio-button>
          <el-radio-button value="release">实装时间</el-radio-button>
        </el-radio-group>
        <el-radio-group v-model="form.default_sort_order" style="margin-left: 10px">
          <el-radio-button value="desc">{{ form.default_sort === 'relevance' ? '高→低' : '新→旧' }}</el-radio-button>
          <el-radio-button value="asc">{{ form.default_sort === 'relevance' ? '低→高' : '旧→新' }}</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="默认剧情类型">
        <el-select v-model="form.default_story_types" multiple collapse-tags
                   placeholder="全部" clearable style="width: 320px">
          <el-option v-for="o in storyTypeOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <span class="tip">搜索页与清单页打开时的初始筛选</span>
      </el-form-item>
      <el-form-item label="默认团体">
        <el-select v-model="form.default_groups" multiple collapse-tags
                   placeholder="全部" clearable style="width: 320px">
          <el-option v-for="o in groupOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <span class="tip">Virtual Singer 包含所有虚拟歌手的台词</span>
      </el-form-item>
      <el-form-item label="假名注音显示">
        <el-switch v-model="form.furigana_enabled" />
      </el-form-item>
      <el-form-item label="上下文翻译显示">
        <el-switch v-model="form.context_translation_enabled" />
        <span class="tip">详情界面的上下文台词下方显示国服译文（默认隐藏）</span>
      </el-form-item>
      <el-form-item label="歧义条目可搜索">
        <el-switch v-model="form.ambiguous_search_enabled" />
        <span class="tip">标记为「有歧义/未搜到该用法」的清单条目允许搜索（默认关闭，开启后仍请自行甄别结果）</span>
      </el-form-item>
      <el-form-item label="通配符符号">
        <el-select v-model="form.wildcard_symbol" style="width: 120px">
          <el-option value="〜" label="〜（波浪）" />
          <el-option value="……" label="……" />
          <el-option value="＊" label="＊" />
          <el-option value="※" label="※" />
        </el-select>
      </el-form-item>
      <el-form-item label="复制附带内容">
        <el-checkbox v-model="form.copy_with_translation">译文</el-checkbox>
        <el-checkbox v-model="form.copy_with_furigana">注音</el-checkbox>
      </el-form-item>
      <el-form-item label="每页条数">
        <el-input-number v-model="form.page_size" :min="10" :max="200" />
      </el-form-item>
      <el-form-item label="归纳每批条目数">
        <el-input-number v-model="form.summary_batch_size" :min="1" :max="50" />
      </el-form-item>
        <el-form-item label="每条目归纳默认展示条数">
          <el-input-number v-model="form.summary_top_n" :min="1" :max="20" size="small" />
          <span class="setting-tip">归纳时每条目默认展示的相关度最高的例句数</span>
        </el-form-item>
      <el-form-item label="每条目默认展示">
        <el-input-number v-model="form.summary_top_n" :min="1" :max="50" />
      </el-form-item>
      <el-form-item label="局域网访问">
        <el-switch v-model="form.lan_access" />
        <span class="tip">开启后监听 0.0.0.0，同网设备可访问（需重启服务生效）</span>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" :loading="loading" @click="save">保存设置</el-button>
        <el-button text type="danger" @click="resetDefaults">恢复默认设置</el-button>
      </el-form-item>
    </el-form>
  </el-card>

  <el-card shadow="never" class="update-card">
    <template #header>剧情数据维护</template>
    <div v-if="dataStatus && dataStatus.state === 'ready'" class="data-progress">
      <el-descriptions :column="1" size="small" border>
        <el-descriptions-item label="最近更新时间">
          {{ dataStatus.dataVersion || '—' }}
        </el-descriptions-item>
        <el-descriptions-item label="最新活动">
          <template v-if="dataStatus.latestEvent">
            第 {{ dataStatus.latestEvent.eventId }} 期：{{ dataStatus.latestEvent.name }}
          </template>
          <template v-else>—</template>
        </el-descriptions-item>
        <el-descriptions-item label="国服进度（最新活动）">
          <template v-if="dataStatus.latestCnEvent">
            第 {{ dataStatus.latestCnEvent.eventId }} 期：{{ dataStatus.latestCnEvent.name }}
          </template>
          <template v-else>暂无国服数据</template>
        </el-descriptions-item>
      </el-descriptions>
    </div>
    <p class="tip">
      数据源：{{ form.repo_url }}（不稳定时自动回退 Gitee 镜像：{{ form.mirror_url }}；
      镜像内容少于本地时不会覆盖）
    </p>
    <div class="row">
      <el-button type="primary" :loading="updating" @click="doUpdate">一键更新</el-button>
      <span class="msg">{{ updateMessage }}</span>
    </div>
    <el-progress v-if="updating" :percentage="updatePercent" :stroke-width="8" class="up-progress" />
  </el-card>
</template>

<style scoped>
.form { max-width: 640px; }
.tip { color: #909399; font-size: 12px; margin-left: 8px; }
.help-btn { color: #909399; }
.help-tip { font-size: 12px; color: #909399; margin-top: 10px; line-height: 1.8; }
.theme-picker { display: flex; flex-direction: column; gap: 6px; }
.theme-group { display: flex; align-items: center; gap: 10px; }
.theme-group-name { width: 180px; font-size: 12px; color: #606266; flex-shrink: 0; text-align: right; }
.theme-swatches { display: flex; gap: 7px; flex-wrap: wrap; }
.swatch { width: 24px; height: 24px; border-radius: 50%; cursor: pointer; border: 2px solid #fff; box-sizing: border-box; box-shadow: 0 0 0 1px #dcdfe6; transition: transform 0.1s; }
.swatch:hover { transform: scale(1.15); }
.swatch.active { box-shadow: 0 0 0 2px #303133; }
.theme-tip { display: block; margin: 8px 0 0; }
.update-card { margin-top: 12px; }
.row { display: flex; gap: 12px; align-items: center; }
.msg { color: #909399; font-size: 13px; }
.up-progress { margin-top: 10px; max-width: 480px; }
.data-progress { margin-bottom: 12px; max-width: 560px; }
</style>
