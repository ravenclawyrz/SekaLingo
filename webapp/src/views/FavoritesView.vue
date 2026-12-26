<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { QuestionFilled } from '@element-plus/icons-vue'
import { api } from '../api/client'
import ResultList from '../components/ResultList.vue'
import LineDetailDrawer from '../components/LineDetailDrawer.vue'
import { STORY_TYPE_LABELS, GROUP_LABELS } from '../api/types'

// 收藏页：按搜索关键词分组 + 选择性 Anki 卡片导出（例句为单位选择）
const settings = ref({})
const items = ref([])
const loading = ref(false)
const drawerVisible = ref(false)
const drawerLineId = ref(null)
const drawerSpans = ref(null)
const exportVisible = ref(false)
const exportHelpVisible = ref(false)
const selectedKeys = ref(new Set())   // `${lineId}|${sourceQuery}`
const categoryFilter = ref('全部')
const editVisible = ref(false)
const editItem = ref(null)
const editNote = ref('')
const editCategories = ref([])   // 多分类
// 导出的字段（可勾选）
const exportFields = ref(['关键词', '分类', '日文例句', '国服译文', '出处', '备注'])
const FIELD_ORDER = ['关键词', '分类', '日文例句', '国服译文', '出处', '备注']

// 现有分类集合（供筛选与选择）
const categories = computed(() => {
  const s = new Set()
  for (const it of items.value) {
    for (const c of it.categories || []) s.add(c)
  }
  return [...s]
})

// 按分类筛选后的条目
const filteredItems = computed(() =>
  categoryFilter.value === '全部'
    ? items.value
    : items.value.filter((it) => (it.categories || []).includes(categoryFilter.value)))

// 相同搜索关键词的例句整合为一组（无来源的归入「未注明来源」）
const groups = computed(() => {
  const m = new Map()
  for (const it of filteredItems.value) {
    const key = it.sourceQuery || '未注明来源'
    if (!m.has(key)) m.set(key, [])
    m.get(key).push(it)
  }
  return [...m.entries()].map(([kw, list]) => ({ keyword: kw, items: list }))
})

function itemKey(it) {
  return `${it.lineId}|${it.sourceQuery || ''}`
}

function isSelected(it) {
  return selectedKeys.value.has(itemKey(it))
}

function toggleItem(it, v) {
  const s = new Set(selectedKeys.value)
  if (v) s.add(itemKey(it))
  else s.delete(itemKey(it))
  selectedKeys.value = s
}

function groupSelectedCount(g) {
  return g.items.filter(isSelected).length
}

function toggleGroup(g, v) {
  const s = new Set(selectedKeys.value)
  for (const it of g.items) {
    if (v) s.add(itemKey(it))
    else s.delete(itemKey(it))
  }
  selectedKeys.value = s
}

function sourceLabel(it) {
  const s = it.source
  const type = STORY_TYPE_LABELS[s.storyType] || s.storyType
  const unit = it.unit ? `（${GROUP_LABELS[it.unit] || it.unit}）` : ''
  const title = s.episodeTitle ? `/${s.episodeTitle}` : ''
  return `${type}${unit}/${s.storyKey}${title} 第${s.lineNo}条`
}

function csvEscape(v) {
  const s = (v == null ? '' : String(v)).replace(/"/g, '""')
  return `"${s}"`
}

// 导出所选例句为 Anki 卡片：字段可勾选，列序固定为
// 关键词/分类/日文例句/国服译文/出处/备注；相同关键词相邻排列；
// 带 UTF-8 BOM（Excel 直接打开不乱码）
function exportSelected() {
  const chosen = groups.value.flatMap((g) => g.items.filter(isSelected))
  if (!chosen.length) return ElMessage.warning('请先勾选要导出的例句')
  const fields = FIELD_ORDER.filter((f) => exportFields.value.includes(f))
  if (!fields.length) return ElMessage.warning('请至少勾选一个导出字段')
  const rows = [fields]
  const sorted = [...chosen].sort((a, b) =>
    (a.sourceQuery || '').localeCompare(b.sourceQuery || '', 'ja'))
  const get = {
    '关键词': (it) => it.sourceQuery || '',
    '分类': (it) => (it.categories || []).join('、'),
    '日文例句': (it) => it.textRaw,
    '国服译文': (it) => it.translation || '',
    '出处': (it) => sourceLabel(it),
    '备注': (it) => it.note || '',
  }
  for (const it of sorted) {
    rows.push(fields.map((f) => get[f](it)))
  }
  const csv = '﻿' + rows.map((r) => r.map(csvEscape).join(',')).join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'anki_cards.csv'
  a.click()
  URL.revokeObjectURL(url)
  exportVisible.value = false
  ElMessage.success(`已导出 ${sorted.length} 张卡片（${fields.length} 个字段）`)
}

// ---------- 备注 / 分类编辑 ----------

function openEdit(it) {
  editItem.value = it
  editNote.value = it.note || ''
  editCategories.value = [...(it.categories || [])]
  editVisible.value = true
}

async function saveEdit() {
  const it = editItem.value
  try {
    await api.updateFavorite(it.lineId, {
      query: it.sourceQuery || null,
      note: editNote.value.trim() || null,
      categories: editCategories.value.filter(Boolean),
    })
    it.note = editNote.value.trim() || null
    it.categories = editCategories.value.filter(Boolean)
    editVisible.value = false
    ElMessage.success('已保存备注与分类')
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  }
}

async function load() {
  loading.value = true
  try {
    settings.value = await api.getSettings()
    const r = await api.getFavorites()
    items.value = r.items
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function onFavorite(item) {
  try {
    // 只移除该关键词下的这条收藏（同一例句可按不同关键词重复收藏）
    await api.removeFavorite(item.lineId, item.sourceQuery || null)
    items.value = items.value.filter(
      (i) => !(i.lineId === item.lineId && (i.sourceQuery || null) === (item.sourceQuery || null)))
    ElMessage.success('已移除')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openDetail(item) {
  drawerLineId.value = item.lineId
  drawerSpans.value = item.hitSpans || null
  drawerVisible.value = true
}

onMounted(load)
</script>

<template>
  <el-card shadow="never" v-loading="loading">
    <template #header>
      <div class="fav-head">
        <span>我的收藏</span>
        <el-select v-model="categoryFilter" size="small" style="width: 150px"
                   placeholder="按分类筛选">
          <el-option value="全部" label="全部收藏" />
          <el-option v-for="c in categories" :key="c" :value="c" :label="c" />
        </el-select>
        <el-button size="small" type="primary" plain @click="exportVisible = true">
          导出 Anki 卡片
        </el-button>
        <el-button circle size="small" text class="help-btn" title="Anki 导入使用说明"
                   @click="exportHelpVisible = true">
          <el-icon><QuestionFilled /></el-icon>
        </el-button>
      </div>
    </template>
    <el-empty v-if="!items.length" description="还没有收藏，去搜索结果或清单例句里点 ♡ 收藏吧" />
    <div v-for="g in groups" :key="g.keyword" class="fav-group">
      <div class="group-head">
        <el-tag size="small" effect="dark" class="group-kw">{{ g.keyword }}</el-tag>
        <span class="group-cnt">{{ g.items.length }} 条</span>
      </div>
      <ResultList :items="g.items" :settings="settings"
                  :current-query="g.keyword === '未注明来源' ? null : g.keyword"
                  @favorite="onFavorite" @detail="openDetail" @edit="openEdit" />
    </div>

    <el-dialog v-model="exportHelpVisible" title="Anki 导入使用说明" width="600px">
      <div class="help-body">
        <h4>推荐做法（先建笔记类型，再导入）</h4>
        <ol>
          <li>Anki 桌面版：「工具 → 管理笔记类型 → 添加」，命名如「PJSK 例句」，添加 6 个字段：<b>关键词、分类、日文例句、国服译文、出处、备注</b></li>
          <li>卡片模板：正面填 <code v-pre>{{关键词}}</code>；背面填
            <code v-pre>{{日文例句}}&lt;br&gt;&lt;br&gt;{{国服译文}}&lt;br&gt;{{出处}}&lt;br&gt;{{备注}}</code></li>
          <li>「文件 → 导入」选择 anki_cards.csv，字段分隔符选逗号，六列分别映射到六个字段，选择牌组（如「日语语法」）</li>
          <li>重复导入时把「重复项」设为「更新」，不会产生重复卡片</li>
        </ol>
        <p>导入后：正面 = 关键词（如「〜に違いない」），背面 = 例句 + 译文 + 出处；相同关键词的卡片相邻排列，同类语法复习时自然连在一起。</p>
        <h4>最省事方案</h4>
        <p>直接用 Anki 自带的基础笔记类型：关键词 → 正面，日文例句 → 背面，其余两列选「忽略」（译文和出处不进卡片）。</p>
        <h4>手机端（AnkiDroid）</h4>
        <p>把 CSV 传到手机 → 菜单「导入」→ 选择文件，把「关键词」映射为正面即可。</p>
      </div>
      <template #footer>
        <el-button type="primary" @click="exportHelpVisible = false">知道了</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="exportVisible" title="选择要导出的例句" width="680px">
      <div class="export-fields">
        <span class="fields-label">导出字段：</span>
        <el-checkbox-group v-model="exportFields">
          <el-checkbox v-for="f in FIELD_ORDER" :key="f" :value="f">{{ f }}</el-checkbox>
        </el-checkbox-group>
      </div>
      <div class="export-list">
        <div v-for="g in groups" :key="g.keyword" class="export-group">
          <div class="export-group-head">
            <el-checkbox
              :model-value="groupSelectedCount(g) === g.items.length && g.items.length > 0"
              :indeterminate="groupSelectedCount(g) > 0 && groupSelectedCount(g) < g.items.length"
              @change="(v) => toggleGroup(g, v)">
              <el-tag size="small" effect="dark">{{ g.keyword }}</el-tag>
            </el-checkbox>
            <span class="export-cnt">{{ groupSelectedCount(g) }}/{{ g.items.length }}</span>
          </div>
          <div v-for="it in g.items" :key="itemKey(it)" class="export-item">
            <el-checkbox :model-value="isSelected(it)" @change="(v) => toggleItem(it, v)">
              <span class="export-text">{{ it.speaker ? it.speaker + '：' : '' }}{{ it.textRaw }}</span>
            </el-checkbox>
            <div class="export-src">{{ sourceLabel(it) }}</div>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="exportVisible = false">取消</el-button>
        <el-button type="primary" @click="exportSelected">导出所选为 CSV</el-button>
      </template>
    </el-dialog>

    <LineDetailDrawer v-model:visible="drawerVisible" :line-id="drawerLineId"
                      :hit-spans="drawerSpans" :settings="settings" @favorite="onFavorite" />

    <el-dialog v-model="editVisible" title="备注 / 分类" width="460px">
      <el-form label-width="70px">
        <el-form-item label="分类">
          <el-select v-model="editCategories" multiple filterable allow-create
                     default-first-option placeholder="可多选或输入新分类" style="width: 100%">
            <el-option v-for="c in categories" :key="c" :value="c" :label="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="editNote" type="textarea" :rows="4"
                    placeholder="如：这里的 わけ 是理由用法，与 わけにはいかない 区分" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<style scoped>
.fav-head { display: flex; justify-content: space-between; align-items: center; }
.fav-group { margin-bottom: 16px; }
.group-head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px;
              padding: 6px 8px; background: #f5f7fa; border-radius: 4px; }
.group-cnt { font-size: 12px; color: #909399; }
.export-fields { margin-bottom: 10px; display: flex; align-items: center; gap: 10px;
                  flex-wrap: wrap; font-size: 13px; }
.fields-label { color: #606266; }
.help-body { font-size: 13px; color: #606266; line-height: 1.8; }
.help-body h4 { margin: 12px 0 4px; }
.help-body ol { padding-left: 20px; }
.help-btn { color: #909399; }
.export-list { max-height: 480px; overflow-y: auto; }
.export-group { margin-bottom: 12px; }
.export-group-head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.export-cnt { font-size: 12px; color: #909399; }
.export-item { padding: 3px 0 3px 8px; border-left: 2px solid #f0f2f5; margin: 2px 0; }
.export-text { font-size: 13px; color: #606266; }
.export-src { font-size: 12px; color: #c0c4cc; margin-left: 24px; }
</style>
