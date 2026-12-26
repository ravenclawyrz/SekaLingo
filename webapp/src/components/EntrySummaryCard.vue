<script setup>
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api/client'
import { queryVariants } from '../api/types'
import ResultList from './ResultList.vue'

// 清单归纳条目卡片（详细设计 4.3）：默认前 5 条 + 展开全部 + 暂无例句标注
const props = defineProps({
  checklistId: { type: String, default: null },
  builtin: { type: Boolean, default: false },
  entry: { type: Object, required: true }, // {entryId, expression, note, reading, total, top}
  settings: { type: Object, default: () => ({}) },
  sortKey: { type: String, default: 'relevance' }, // relevance / release
  sortOrder: { type: String, default: 'desc' },    // desc / asc
  filters: { type: Object, default: null },        // 剧情类型/团体/角色筛选
})
const emit = defineEmits(['favorite', 'detail', 'copy', 'ambiguous'])

const marking = ref(false)
// 归纳结果中的「搜不到该用法」标记（类似译文错误 ⚠ 反馈，仅自定义清单）
async function toggleAmbiguous() {
  if (marking.value || !props.checklistId || props.builtin) return
  marking.value = true
  const target = !(props.entry.ambiguous ?? false)
  try {
    await api.updateEntry(props.checklistId, props.entry.entryId, {
      expression: props.entry.expression,
      note: props.entry.note || null,
      reading: props.entry.reading || null,
      query: props.entry.query || null,
      ambiguous: target,
    })
    props.entry.ambiguous = target
    emit('ambiguous', props.entry.entryId, target)
    ElMessage.success(target ? '已标记为“有歧义/未搜到该用法”' : '已取消标记')
  } catch (e) {
    ElMessage.error(e.message || '标记失败')
  } finally {
    marking.value = false
  }
}

const expanded = ref(false)
const allItems = ref(null)
const allTotal = ref(0)
const loading = ref(false)

// 与清单页一致的可搜索性：歧义（搜不到该用法）条目统一按全局设置
const linkable = computed(() => {
  if (!(props.entry.ambiguous ?? false)) return true
  return !!props.settings.ambiguous_search_enabled
})


// 该条目下已收藏但缺本清单标签的例句（提示 + 一键添加标签）
const favTagTargets = computed(() => {
  const q = props.entry.query || props.entry.expression
  return (props.entry.top || []).filter((it) =>
    (it.favoriteQueries || []).includes(q)
    && !(it.favoriteCategories || []).includes(props.favoriteCategory))
})

async function addChecklistTag() {
  const q = props.entry.query || props.entry.expression
  const targets = favTagTargets.value
  for (const it of targets) {
    try {
      await api.addFavorite(it.lineId, q, [props.favoriteCategory])
      it.favoriteCategories = [...(it.favoriteCategories || []), props.favoriteCategory]
    } catch (e) {
      ElMessage.error(e.message || '添加标签失败')
      return
    }
  }
  ElMessage.success(`已为 ${targets.length} 条收藏添加「${props.favoriteCategory}」标签`)
}

// 例句置顶：与所在清单、条目相关；切换后本地置顶优先重排（组内保持原顺序）
async function onPin(it) {
  const target = !(it.pinned ?? false)
  try {
    if (target) {
      await api.pinLine(props.checklistId, props.entry.entryId, it.lineId)
    } else {
      await api.unpinLine(props.checklistId, props.entry.entryId, it.lineId)
    }
    it.pinned = target
    const reorder = (list) => {
      if (!list) return
      const p = list.filter((x) => x.pinned)
      const o = list.filter((x) => !x.pinned)
      list.splice(0, list.length, ...p, ...o)
    }
    reorder(props.entry.top || [])
    reorder(allItems.value)
  } catch (e) {
    ElMessage.error(e.message || '置顶失败')
  }
}

async function loadAll() {
  if (!expanded.value) {
    expanded.value = true
    if (allItems.value === null) {
      loading.value = true
      let items = null
      let total = 0
      if (props.checklistId) {
        try {
          // 优先走条目完整结果端点（后端按变体拆分查询）
          const r = await api.entryResults(props.checklistId, props.entry.entryId, 200,
                                           props.sortKey, props.filters, props.sortOrder)
          items = r.items
          total = r.total
        } catch (e) {
          ElMessage.warning(`${e.message || '接口调用失败'}，已切换为前端变体搜索兜底（如提示接口不存在，请重启服务）`)
        }
      }
      if (items === null) {
        // 兜底：前端按变体拆分逐个搜索并合并去重
        const seen = new Set()
        items = []
        for (const v of queryVariants(props.entry.query || props.entry.expression)) {
          try {
            const r = await api.search({ query: v, pageSize: 100, filters: props.filters })
            total = Math.max(total, r.total)
            for (const it of r.items) {
              if (!seen.has(it.lineId)) {
                seen.add(it.lineId)
                items.push(it)
              }
              if (items.length >= 200) break
            }
          } catch { /* 忽略单个变体失败 */ }
          if (items.length >= 200) break
        }
      }
      if (items.length === 0 && props.entry.top && props.entry.top.length) {
        // 两路都空但归纳时曾有命中：保留 top 展示并允许下次点击重试
        allItems.value = null
        allTotal.value = 0
        ElMessage.info('完整结果暂未获取到，已展示归纳结果，可稍后重试')
      } else {
        allItems.value = items
        allTotal.value = total || props.entry.total
      }
      loading.value = false
    }
  } else {
    expanded.value = false
  }
}
</script>

<template>
  <el-card shadow="never" class="entry-card">
    <template #header>
      <div class="head">
        <router-link v-if="linkable" class="expr"
                     :to="{ path: '/', query: { q: entry.query || entry.expression } }"
                     title="在搜索页查询该条目">
          {{ entry.expression }}</router-link>
        <span v-else class="expr plain" title="该用法的结果未收录，默认不可搜索（可在设置中允许）">
          {{ entry.expression }}</span>
        <span v-if="entry.note" class="note">{{ entry.note }}</span>
        <template v-if="entry.ambiguous">
          <el-tag size="small" type="warning" effect="plain" class="amb-tag"
                  title="该用法可能有歧义或未搜到对应结果，默认不可搜索（可在设置中允许）">
            有歧义/未搜到该用法
          </el-tag>
          <el-button v-if="!builtin && checklistId" size="small" text type="warning"
                     :loading="marking" title="取消标记" @click="toggleAmbiguous">
            取消
          </el-button>
        </template>
        <el-button v-else-if="!builtin && checklistId" size="small" text class="mark-btn"
                   :loading="marking" title="标记该条目为有歧义/未搜到该用法（类似译文错误反馈）"
                   @click="toggleAmbiguous">
          ⚠ 标记为有歧义/未搜到该用法
        </el-button>
        <template v-if="favTagTargets.length">
          <el-tag size="small" type="success" effect="plain">已收藏</el-tag>
          <el-button size="small" text type="warning"
                     title="这些例句已在该关键词下收藏，但缺少本清单标签"
                     @click="addChecklistTag">
            添加「{{ favoriteCategory }}」标签
          </el-button>
        </template>
        <el-tag v-if="entry.total === 0" type="info" size="small">暂无例句</el-tag>
        <el-tag v-else type="success" size="small">{{ entry.total }} 条</el-tag>
        <el-button size="small" text type="primary" class="more"
                   :disabled="entry.total === 0" @click="loadAll">
          {{ expanded ? '收起' : '展开全部' }}
        </el-button>
      </div>
    </template>
    <template v-if="entry.total === 0">
      <div class="empty">剧情中没有命中该语法，可尝试调整容错级别</div>
    </template>
    <template v-else>
      <ResultList :items="expanded && allItems && allItems.length ? allItems : entry.top"
                  :settings="settings" :current-query="entry.query || entry.expression"
                  :show-pin="!!checklistId && !builtin"
                  :pinned-fn="(it) => it.pinned"
                  @favorite="emit('favorite', $event, entry.query || entry.expression)"
                  @detail="emit('detail', $event, entry.query || entry.expression)"
                  @copy="emit('copy', $event)"
                  @pin="onPin" />
      <div v-if="expanded" v-loading="loading" class="more-tip">
        共 {{ allTotal || entry.total }} 条（最多展示 200 条）
      </div>
    </template>
  </el-card>
</template>

<style scoped>
.entry-card { margin-bottom: 8px; }
.head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.expr { font-weight: 700; color: var(--el-color-primary); text-decoration: none; }
.expr:hover { text-decoration: underline; }
.expr.plain { color: #606266; cursor: default; }
.expr.plain:hover { text-decoration: none; }
.note { font-size: 12px; color: #909399; }
.more { margin-left: auto; }
.amb-tag { transform: scale(0.9); }
.mark-btn { color: #e6a23c; }
.empty { color: #c0c4cc; font-size: 13px; padding: 4px 0; }
.more-tip { font-size: 12px; color: #909399; padding-top: 6px; }
</style>
