<script setup>
import { computed } from 'vue'
import { ElMessage } from 'element-plus'
import HighlightText from './HighlightText.vue'
import FuriganaText from './FuriganaText.vue'
import { api } from '../api/client'
import { STORY_TYPE_LABELS, GROUP_LABELS } from '../api/types'

const props = defineProps({
  item: { type: Object, required: true },
  settings: { type: Object, default: () => ({}) },
  currentQuery: { type: String, default: null }, // 当前搜索关键词
  pinned: { type: Boolean, default: false },     // 归纳上下文的置顶状态
  showPin: { type: Boolean, default: false },    // 是否显示置顶按钮（仅清单归纳）
})
const emit = defineEmits(['favorite', 'detail', 'copy', 'edit', 'pin'])

// 收藏三态：未收藏 / 当前关键词已收藏 / 其他关键词已收藏（仍可收藏）
const favQueries = computed(() => props.item.favoriteQueries || [])
const favCurrent = computed(() => favQueries.value.includes(props.currentQuery || null))
const favOther = computed(() =>
  favQueries.value.filter((q) => (q || null) !== (props.currentQuery || null)))

const sourceLabel = computed(() => {
  const s = props.item.source
  const type = STORY_TYPE_LABELS[s.storyType] || s.storyType
  const unit = props.item.unit ? `（${GROUP_LABELS[props.item.unit] || props.item.unit}）` : ''
  const title = s.episodeTitle ? `/${s.episodeTitle}` : ''
  return `${type}${unit}/${s.storyKey}${title} 第${s.lineNo}条`
})

function onCopy() {
  const it = props.item
  const parts = [`${it.speaker ? it.speaker + '：' : ''}${it.textRaw}`]
  if (props.settings.copy_with_translation !== false && it.translation) {
    parts.push(`译文：${it.translation}`)
  }
  const text = parts.join('\n')
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).then(
      () => ElMessage.success('复制成功'),
      () => fallbackCopy(text),
    )
  } else fallbackCopy(text)
  emit('copy', it)
}

function fallbackCopy(text) {
  const ta = document.createElement('textarea')
  ta.value = text
  document.body.appendChild(ta)
  ta.select()
  document.execCommand('copy')
  document.body.removeChild(ta)
  ElMessage.success('复制成功')
}

function toggleTranslationError() {
  const it = props.item
  const call = it.translationError
    ? api.clearTranslationError(it.lineId)
    : api.reportTranslationError(it.lineId)
  call.then(() => {
    it.translationError = !it.translationError
    ElMessage.success(it.translationError ? '已标记翻译有误' : '已取消标记')
  }).catch((e) => ElMessage.error(e.message))
}
</script>

<template>
  <div class="result-item">
    <div class="line-text">
      <FuriganaText :text="item.textRaw" :spans="item.hitSpans"
                    :furigana="settings.furigana_enabled !== false ? item.furigana : null" />
    </div>
    <div class="line-meta">
      <span class="speaker">{{ item.speaker || '—' }}</span>
      <span class="source" @click="emit('detail', item)">{{ sourceLabel }}</span>
      <el-tag v-if="item.sourceQuery" size="small" effect="plain"
              class="kw-tag" title="收藏时使用的搜索关键词">关键词：{{ item.sourceQuery }}</el-tag>
    </div>
    <div v-if="item.translation" class="line-cn">
      <HighlightText :text="item.translation" :spans="null" />
      <el-tag v-if="item.translationUncertain"
              size="small" type="warning" effect="plain" class="uncertain-tag">译文推测</el-tag>
      <el-tooltip placement="top" content="发现译文有误？点此标记">
        <el-button size="small" text class="err-btn"
                   :type="item.translationError ? 'danger' : 'info'"
                   @click="toggleTranslationError">
          {{ item.translationError ? '⚠ 已标记翻译有误' : '⚠' }}
        </el-button>
      </el-tooltip>
    </div>
    <div v-else class="line-cn empty">暂无翻译</div>
    <div v-if="(item.favoriteCategories && item.favoriteCategories.length)
             || (item.categories && item.categories.length) || item.note" class="fav-meta">
      <el-tag v-for="c in (item.favoriteCategories || item.categories || [])" :key="c"
              size="small" type="success" effect="plain" class="cat-tag">
        {{ c }}
      </el-tag>
      <span v-if="item.note" class="fav-note">{{ item.note }}</span>
    </div>
    <div class="line-actions">
      <el-button size="small" text :type="favCurrent ? 'warning' : 'default'"
                 @click="emit('favorite', item)">
        {{ favCurrent ? '♥ 已收藏' : '♡ 收藏' }}
      </el-button>
      <el-tooltip v-if="favOther.length" placement="top"
                  :content="'已在其他关键词收藏：' + favOther.map((q) => q || '未注明来源').join('、')">
        <el-tag size="small" type="info" effect="plain" class="fav-other">其他关键词已收藏</el-tag>
      </el-tooltip>
      <el-button v-if="showPin" size="small" text :type="pinned ? 'warning' : 'default'"
                 :title="pinned ? '取消置顶' : '置顶（仅在本清单本条目的归纳中优先显示）'"
                 @click="emit('pin', item)">
        {{ pinned ? '📌 已置顶' : '📌 置顶' }}
      </el-button>
      <el-button size="small" text @click="onCopy">复制</el-button>
      <el-button size="small" text type="primary" @click="emit('detail', item)">详情</el-button>
      <el-button v-if="item.sourceQuery !== undefined" size="small" text
                 @click="emit('edit', item)">备注 / 分类</el-button>
    </div>
  </div>
</template>

<style scoped>
.result-item { border-bottom: 1px solid #ebeef5; padding: 8px 4px; }
.line-text { font-size: 15px; line-height: 1.7; cursor: pointer; }
.line-meta { font-size: 12px; color: #909399; margin-top: 2px; }
.speaker { color: #606266; font-weight: 600; margin-right: 8px; }
.source { cursor: pointer; }
.kw-tag { margin-left: 8px; }
.source:hover { color: var(--el-color-primary); }
.line-cn { font-size: 13px; color: #606266; margin-top: 2px; }
.line-cn.empty { color: #c0c4cc; font-style: italic; }
.uncertain-tag { margin-left: 6px; }
.err-btn { margin-left: 4px; font-size: 12px; }
.fav-other { margin-left: 6px; }
.fav-meta { margin-top: 2px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.fav-note { font-size: 12px; color: #909399; }
.line-actions { margin-top: 2px; }
</style>
