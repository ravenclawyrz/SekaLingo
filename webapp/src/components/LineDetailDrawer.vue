<script setup>
import { ref, watch, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api/client'
import FuriganaText from './FuriganaText.vue'
import HighlightText from './HighlightText.vue'

const props = defineProps({
  visible: { type: Boolean, default: false },
  lineId: { type: Number, default: null },
  hitSpans: { type: Array, default: null }, // 点击条目时的命中区间（详情接口不携带）
  settings: { type: Object, default: () => ({}) },
  sourceQuery: { type: String, default: null }, // 搜索来源关键词（收藏时记录）
})
const emit = defineEmits(['update:visible', 'favorite'])

const detail = ref(null)
const loading = ref(false)

// 收藏三态（与结果列表一致）
const favQueries = computed(() => (detail.value?.line.favoriteQueries) || [])
const favCurrent = computed(() => favQueries.value.includes(
  (props.sourceQuery || '').trim() || null))
const favOther = computed(() => favQueries.value.filter(
  (q) => (q || null) !== ((props.sourceQuery || '').trim() || null)))

watch(
  () => [props.visible, props.lineId],
  async ([vis, id]) => {
    if (vis && id != null) {
      loading.value = true
      try {
        detail.value = await api.lineDetail(id)
      } catch (e) {
        ElMessage.error(e.message || '加载详情失败')
        detail.value = null
      } finally {
        loading.value = false
      }
    }
  },
)

function onCopy() {
  const it = detail.value.line
  const parts = [`${it.speaker ? it.speaker + '：' : ''}${it.textRaw}`]
  if (props.settings.copy_with_translation !== false && it.translation) {
    parts.push(`译文：${it.translation}`)
  }
  navigator.clipboard.writeText(parts.join('\n')).then(
    () => ElMessage.success('复制成功'),
    () => ElMessage.error('复制失败'),
  )
}

function onFavorite() {
  const it = detail.value.line
  const q = (props.sourceQuery || '').trim() || null
  const queries = it.favoriteQueries || []
  const hasCurrent = queries.includes(q)
  const call = hasCurrent ? api.removeFavorite(it.lineId, q)
    : api.addFavorite(it.lineId, q)
  call.then(() => {
    it.favoriteQueries = hasCurrent
      ? queries.filter((x) => x !== q)
      : [...queries, q]
    it.favorite = it.favoriteQueries.length > 0
    emit('favorite', it)
    ElMessage.success(it.favorite && hasCurrent ? '已取消收藏' : '已收藏')
  }).catch((e) => ElMessage.error(e.message))
}

function toggleTranslationError(line) {
  const call = line.translationError
    ? api.clearTranslationError(line.lineId)
    : api.reportTranslationError(line.lineId)
  call.then(() => {
    line.translationError = !line.translationError
    ElMessage.success(line.translationError ? '已标记翻译有误' : '已取消标记')
  }).catch((e) => ElMessage.error(e.message))
}
</script>

<template>
  <el-drawer :model-value="visible" title="例句详情" size="42%" @close="emit('update:visible', false)">
    <div v-loading="loading">
      <template v-if="detail">
        <div class="main-text">
          <FuriganaText :text="detail.line.textRaw"
                        :spans="props.hitSpans || detail.line.hitSpans"
                        :furigana="settings.furigana_enabled !== false ? detail.line.furigana : null" />
        </div>
        <div class="meta">
          {{ detail.line.speaker || '—' }} —
          {{ detail.line.source.storyType }}/{{ detail.line.source.storyKey }}
          /{{ detail.line.source.episodeTitle || detail.line.source.episodeId }}
          第{{ detail.line.source.lineNo }}条
        </div>
        <div class="cn">
          {{ detail.line.translation || '暂无翻译' }}
          <el-tag v-if="detail.line.translationUncertain"
                  size="small" type="warning" effect="plain" class="uncertain-tag">译文推测</el-tag>
          <el-tooltip v-if="detail.line.translation" placement="top" content="发现译文有误？点此标记">
            <el-button size="small" text class="err-btn"
                       :type="detail.line.translationError ? 'danger' : 'info'"
                       @click="toggleTranslationError(detail.line)">
              {{ detail.line.translationError ? '⚠ 已标记翻译有误' : '⚠' }}
            </el-button>
          </el-tooltip>
        </div>
        <el-divider>上下文</el-divider>
        <div v-for="c in detail.context" :key="c.lineId" :class="['ctx', { cur: c.isCurrent }]">
          <span v-if="c.speaker" class="ctx-speaker">{{ c.speaker }}：</span>
          <HighlightText :text="c.textRaw"
                         :spans="c.isCurrent ? (detail.line.hitSpans || []) : null" />
          <div v-if="settings.context_translation_enabled && c.textCn" class="ctx-cn">
            {{ c.textCn }}
            <el-tag v-if="c.translationUncertain"
                    size="small" type="warning" effect="plain"
                    class="uncertain-tag">译文推测</el-tag>
            <el-tooltip placement="top" content="发现译文有误？点此标记">
              <el-button size="small" text class="err-btn"
                         :type="c.translationError ? 'danger' : 'info'"
                         @click="toggleTranslationError(c)">
                {{ c.translationError ? '⚠ 已标记翻译有误' : '⚠' }}
              </el-button>
            </el-tooltip>
          </div>
        </div>
        <div class="actions">
          <el-button type="primary" plain @click="onCopy">复制</el-button>
          <el-button :type="favCurrent ? 'warning' : 'default'" @click="onFavorite">
            {{ favCurrent ? '♥ 已收藏' : '♡ 收藏' }}
          </el-button>
          <el-tooltip v-if="favOther.length" placement="top"
                      :content="'已在其他关键词收藏：' + favOther.map((q) => q || '未注明来源').join('、')">
            <el-tag size="small" type="info" effect="plain">其他关键词已收藏</el-tag>
          </el-tooltip>
        </div>
      </template>
    </div>
  </el-drawer>
</template>

<style scoped>
.main-text { font-size: 17px; line-height: 1.8; }
.meta { font-size: 12px; color: #909399; margin: 8px 0; }
.cn { font-size: 14px; color: #606266; margin-bottom: 8px; }
.ctx { padding: 4px 0; color: #606266; font-size: 14px; }
.ctx.cur { background: var(--el-color-primary-light-9); border-radius: 4px; padding: 4px; }
.ctx-speaker { color: var(--el-color-primary); font-weight: 600; }
.ctx-cn { font-size: 12px; color: #909399; padding: 1px 0 2px; }
.err-btn { margin-left: 4px; font-size: 12px; }
.actions { margin-top: 16px; }
</style>
