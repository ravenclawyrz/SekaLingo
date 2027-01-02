<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Rank } from '@element-plus/icons-vue'
import { api } from '../api/client'
import { STORY_TYPE_LABELS, GROUP_LABELS } from '../api/types'
import EntrySummaryCard from '../components/EntrySummaryCard.vue'
import ChecklistEditDialog from '../components/ChecklistEditDialog.vue'
import EntryEditDialog from '../components/EntryEditDialog.vue'
import LineDetailDrawer from '../components/LineDetailDrawer.vue'

// 清单页（详细设计 4.3）：左栏清单分组 + 右栏条目与归纳结果（UC-12/UC-13）
const settings = ref({})
const lists = ref([])
const current = ref(null)
const entries = ref([])
const summary = ref([])
const progress = ref(0)
const shownProgress = ref(0)   // 平滑过渡的显示进度（避免 0→71% 跳变）
const summaryTotal = ref(0)    // 归纳总条目数（进度文案用）
const summarizing = ref(false)
let progressTimer = null
const editMode = ref(false)          // 编辑模式开关：显示行内按钮与拖拽排序
const editVisible = ref(false)
const entryEditVisible = ref(false)
const editingEntry = ref(null)
const importVisible = ref(false)
const importFrom = ref(null)
const importIds = ref([])
const importCandidates = ref([])
const summarySort = ref('relevance')   // 归纳排序：relevance / release（初始值跟随默认排序设置）
const tiebreak = ref('asc')             // 相关度同分时实装时间方向（持久化设置）
const summaryOrder = ref('desc')       // 排序方向：desc / asc（初始值跟随默认设置）
const showFilterBar = ref(false)       // 筛选/排序设置展开开关
const filters = ref({ storyTypes: [], groups: [], characters: [], eventIds: [],
  startDate: null, endDate: null })
const dateRange = ref(null)
const eventOptions = ref([])
const eventInput = ref('')
const characterInput = ref('')
const storyTypeOptions = Object.entries(STORY_TYPE_LABELS).map(([v, l]) => ({ value: v, label: l }))
const groupOptions = Object.entries(GROUP_LABELS).map(([v, l]) => ({ value: v, label: l }))
// 角色搜索匹配（远程自动补全下拉；自由文本仍可直接输入）
function querySpeakers(q, cb) {
  api.searchSpeakers(q || '', 30)
    .then((list) => cb(list.map((s) => ({ value: s.speaker, speaker: s.speaker, cn: s.cn, jpFull: s.jpFull, cnFull: s.cnFull, count: s.count }))))
    .catch(() => cb([]))
}
const drawerVisible = ref(false)
const drawerLineId = ref(null)
const drawerSpans = ref(null)
const detailSourceQuery = ref(null)

// 归纳条目选择（与 Anki 导出同款交互：先勾选，再点「开始归纳」）
const pickVisible = ref(false)
const pickIds = ref([])           // 对话框中勾选的条目 id
let summaryEntryIds = null        // 本次归纳实际使用的条目集（null = 全部）

const builtinLists = computed(() => lists.value.filter((l) => l.builtin))

// 条目是否可点开搜索：与是否有实际查询无关——未被标记「有歧义/未搜到该用法」
// 的条目可搜索；被标记的条目统一按全局设置（默认不可搜索）
function entryLinkable(e) {
  if (!(e.ambiguous ?? false)) return true
  return !!settings.value.ambiguous_search_enabled
}

// 归纳结果中标记「有歧义/未搜到该用法」后同步条目列表
async function onAmbiguousChanged(entryId, value) {
  const ent = entries.value.find((x) => x.id === entryId)
  if (ent) ent.ambiguous = value
}
const customLists = computed(() => lists.value.filter((l) => !l.builtin))

onMounted(async () => {
  try {
    settings.value = await api.getSettings()
    lists.value = await api.getChecklists()
    // 初始排序与筛选跟随默认设置
    if (settings.value.default_sort === 'release') summarySort.value = 'release'
    if (settings.value.default_sort_order === 'asc') summaryOrder.value = 'asc'
    tiebreak.value = settings.value.tiebreak_release_order || 'asc'
    filters.value.storyTypes = settings.value.default_story_types || []
    filters.value.groups = settings.value.default_groups || []
    eventOptions.value = await api.events()
  } catch (e) {
    ElMessage.error(e.message)
  }
})

async function selectList(cl) {
  current.value = cl
  editMode.value = false
  summary.value = []
  progress.value = 0
  summaryEntryIds = null
  const r = await api.getChecklist(cl.id)
  entries.value = r.entries
}

// 打开条目选择对话框（默认全选，与 Anki 导出交互一致）
function openSummarizePick() {
  if (!current.value || summarizing.value) return
  pickIds.value = entries.value.map((e) => e.id)
  pickVisible.value = true
}

function togglePick(id, v) {
  pickIds.value = v
    ? [...pickIds.value, id]
    : pickIds.value.filter((x) => x !== id)
}

function startPickedSummarize() {
  if (!pickIds.value.length) return ElMessage.warning('请至少勾选一个条目')
  summaryEntryIds = [...pickIds.value]
  pickVisible.value = false
  onSummarize()
}

async function onSummarize() {
  if (!current.value || summarizing.value) return
  summarizing.value = true
  summary.value = []
  progress.value = 0
  shownProgress.value = 0
  const f = filters.value
  const sel = summaryEntryIds   // null = 全部条目
  try {
    // 批大小自适应：小清单用更小的批（约总数的 1/10，最少 2 条），
    // 避免 10 条 10 条整批冒出；不超过设置的上限
    const totalKnown = sel ? sel.length : entries.value.length
    const maxBatch = settings.value.summary_batch_size || 10
    const batch = Math.max(2, Math.min(maxBatch, Math.ceil(totalKnown / 10)))
    const first = await api.summarize(current.value.id, 0, batch, summarySort.value, f,
                                     summaryOrder.value, sel)
    summaryTotal.value = first.total
    summary.value.push(...first.entries)
    setProgress(first.total ? Math.round((first.entries.length / first.total) * 100) : 100)
    for (let offset = batch; offset < first.total; offset += batch) {
      const r = await api.summarize(current.value.id, offset, batch, summarySort.value, f,
                                   summaryOrder.value, sel)
      summary.value.push(...r.entries)
      setProgress(Math.round(((offset + r.entries.length) / r.total) * 100))
    }
    ElMessage.success('归纳完成')
  } catch (e) {
    ElMessage.error(e.message || '归纳失败，可重试')
  } finally {
    summarizing.value = false
  }
}

// 显示进度向目标进度过渡：每步按总条目数的 8% 变化（约 150ms 一步），
// 避免批处理（每批 10 条）带来的 0→71% 式跳变
function setProgress(target) {
  progress.value = target
  clearInterval(progressTimer)
  const stepPct = 8
  progressTimer = setInterval(() => {
    const cur = shownProgress.value
    if (cur >= target) {
      shownProgress.value = target
      clearInterval(progressTimer)
      return
    }
    shownProgress.value = Math.min(target, cur + stepPct)
  }, 150)
}

async function onTiebreakChange() {
  try {
    await api.putSettings({ tiebreak_release_order: tiebreak.value })
    if (summary.value.length && !summarizing.value) onSummarize()
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  }
}

function onSummarySortChange() {
  // 已有归纳结果时按新排序重跑
  if (summary.value.length && !summarizing.value) onSummarize()
}

function onCharacterFilter(v) {
  filters.value.characters = v ? [v] : []
  if (summary.value.length && !summarizing.value) onSummarize()
}

function queryEvents(q, cb) {
  // 后端过滤：活动号/日文名/国服译名/角色名（读音·罗马音·简称）均可命中
  api.events(q || '').then(cb).catch(() => cb([]))
}

function onEventSelect(item) {
  filters.value.eventIds = [item.eventId]
  onFilterChange()
}

function onEventInput(v) {
  if (!v) {
    filters.value.eventIds = []
    onFilterChange()
  }
}

function onDateRange(v) {
  filters.value.startDate = v && v[0] ? v[0] : null
  filters.value.endDate = v && v[1] ? v[1] : null
  onFilterChange()
}

function onFilterChange() {
  // 筛选仅在本次会话生效（默认值在设置页配置）
  if (summary.value.length && !summarizing.value) onSummarize()
}

async function createList() {
  try {
    const { value } = await ElMessageBox.prompt('请输入清单名称', '新建清单')
    const cl = await api.createChecklist({ name: value.trim() })
    lists.value.push({ ...cl })
    await selectList(cl)
  } catch { /* 取消 */ }
}

async function deleteList(cl) {
  try {
    await ElMessageBox.confirm(`确认删除清单「${cl.name}」？`, '提示', { type: 'warning' })
  } catch { return }
  try {
    await api.deleteChecklist(cl.id)
    lists.value = lists.value.filter((l) => l.id !== cl.id)
    if (current.value?.id === cl.id) { current.value = null; summary.value = [] }
    ElMessage.success('已删除')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function onFavorite(item, sourceQuery = null) {
  // 按条目来源关键词收藏/取消；同句在其他关键词下的收藏保留。
  // 来自清单的收藏自动附加「来自清单xxx」标签（重复收藏时合并，不覆盖）
  const q = sourceQuery || null
  const queries = item.favoriteQueries || []
  const hasCurrent = queries.includes(q)
  const autoCat = current.value ? `来自清单：${current.value.name}` : null
  const call = hasCurrent ? api.removeFavorite(item.lineId, q)
    : api.addFavorite(item.lineId, q, autoCat ? [autoCat] : null)
  call.then(() => {
    item.favoriteQueries = hasCurrent
      ? queries.filter((x) => x !== q)
      : [...queries, q]
    item.favorite = item.favoriteQueries.length > 0
  }).catch((e) => ElMessage.error(e.message))
}

// ---------- 条目级操作（自定义清单，列表行内按钮） ----------

function openEntryEdit(entry = null) {
  if (!current.value) return
  editingEntry.value = entry
  entryEditVisible.value = true
}

async function reloadEntries() {
  if (!current.value) return
  const r = await api.getChecklist(current.value.id)
  entries.value = r.entries
  await refreshLists()
}

async function removeEntryRow(e) {
  try {
    await ElMessageBox.confirm(`确认删除条目「${e.expression}」？`, '提示', { type: 'warning' })
  } catch { return }
  try {
    await api.deleteEntry(current.value.id, e.id)
    await reloadEntries()
  } catch (err) {
    ElMessage.error(err.message || '删除失败')
  }
}

async function copyEntryRow(e) {
  try {
    const copied = await api.copyEntry(current.value.id, e.id)
    await reloadEntries()
    ElMessage.success(`已复制为「${copied.expression}」`)
  } catch (err) {
    ElMessage.error(err.message || '复制失败')
  }
}

// ---------- 导出 / 导入清单 ----------

const importFileRef = ref(null)

function exportChecklist() {
  if (!current.value) return
  window.open(api.exportChecklistUrl(current.value.id), '_blank')
}

async function onImportFile(ev) {
  const file = ev.target.files && ev.target.files[0]
  ev.target.value = ''
  if (!file) return
  try {
    const data = JSON.parse(await file.text())
    if (!data || !Array.isArray(data.entries)) {
      return ElMessage.error('文件格式不正确：需要包含 entries 数组')
    }
    const r = await api.importChecklist(data)
    await refreshLists()
    ElMessage.success(`已导入「${r.name}」：${r.imported} 条` + (r.skipped ? `，跳过 ${r.skipped} 条` : ''))
  } catch (e) {
    ElMessage.error(e.message || '导入失败，请确认是清单导出文件')
  }
}

// ---------- 条目拖拽排序（编辑模式） ----------

const dragEntryIdx = ref(-1)

function onEntryDragStart(i, e) {
  dragEntryIdx.value = i
  if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move'
}

function onEntryDragOver(i) {
  if (dragEntryIdx.value < 0 || dragEntryIdx.value === i) return
  const arr = entries.value
  const moved = arr.splice(dragEntryIdx.value, 1)[0]
  arr.splice(i, 0, moved)
  dragEntryIdx.value = i
}

async function onEntryDragEnd() {
  if (dragEntryIdx.value < 0) return
  const ids = entries.value.map((x) => x.id)
  dragEntryIdx.value = -1
  try {
    await api.reorderEntries(current.value.id, ids)
  } catch (e) {
    ElMessage.error(e.message || '排序保存失败')
    await reloadEntries()
  }
}

// ---------- 清单列表拖拽排序（编辑模式，仅自定义） ----------

const dragListIdx = ref(-1)

function onListDragStart(i, e) {
  dragListIdx.value = i
  if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move'
}

function onListDragOver(i) {
  if (dragListIdx.value < 0 || dragListIdx.value === i) return
  const customs = lists.value.filter((l) => !l.builtin)
  const moved = customs.splice(dragListIdx.value, 1)[0]
  customs.splice(i, 0, moved)
  lists.value = [...builtinLists.value, ...customs]
  dragListIdx.value = i
}

async function onListDragEnd() {
  if (dragListIdx.value < 0) return
  const ids = lists.value.filter((l) => !l.builtin).map((l) => l.id)
  dragListIdx.value = -1
  try {
    await api.reorderChecklists(ids)
  } catch (e) {
    ElMessage.error(e.message || '排序保存失败')
    await refreshLists()
  }
}

// ---------- 导入条目（编辑模式） ----------

async function openImport() {
  importVisible.value = true
  importFrom.value = null
  importIds.value = []
  importCandidates.value = []
}

async function onImportFromChange(id) {
  if (!id) return
  const r = await api.getChecklist(id)
  importCandidates.value = r.entries
  importIds.value = []
}

async function doImport() {
  if (!importFrom.value) return ElMessage.warning('请选择来源清单')
  if (!importIds.value.length) return ElMessage.warning('请选择要导入的条目')
  try {
    const r = await api.importEntries(current.value.id, importFrom.value, importIds.value)
    ElMessage.success(`已导入 ${r.imported} 条` + (r.skipped ? `，跳过重复 ${r.skipped} 条` : ''))
    importVisible.value = false
    await reloadEntries()
  } catch (e) {
    ElMessage.error(e.message || '导入失败')
  }
}

async function refreshLists() {
  lists.value = await api.getChecklists()
}

// 编辑对话框内任何保存（清单信息/条目增删改）后：刷新清单列表 + 当前条目列表
async function onDialogSaved() {
  await refreshLists()
  if (current.value) {
    try {
      const r = await api.getChecklist(current.value.id)
      entries.value = r.entries
    } catch { /* 清单已被删除时忽略 */ }
  }
}

function openDetail(item, sourceQuery = null) {
  drawerLineId.value = item.lineId
  drawerSpans.value = item.hitSpans || null
  detailSourceQuery.value = sourceQuery || null
  drawerVisible.value = true
}
</script>

<template>
  <div class="layout">
    <el-card shadow="never" class="side">
      <div class="group-title">内置清单</div>
      <div v-for="l in builtinLists" :key="l.id" :class="['list-item', { active: current?.id === l.id }]"
           @click="selectList(l)">
        {{ l.name }} <span class="cnt">{{ l.entryCount }}</span>
      </div>
      <div class="group-title">
        自定义清单
        <el-tag v-if="editMode" size="small" type="warning" effect="plain">可拖拽排序</el-tag>
      </div>
      <div v-for="(l, idx) in customLists" :key="l.id"
           :class="['list-item', { active: current?.id === l.id, dragging: dragListIdx === idx }]"
           :draggable="editMode"
           @dragstart="onListDragStart(idx, $event)" @dragover.prevent="onListDragOver(idx)"
           @dragend="onListDragEnd" @click="selectList(l)">
        <el-icon v-if="editMode" class="drag-ico"><Rank /></el-icon>
        {{ l.name }} <span class="cnt">{{ l.entryCount }}</span>
      </div>
      <el-button size="small" type="primary" plain class="new-btn" @click="createList">
        + 新建清单
      </el-button>
      <el-button size="small" text class="new-btn" @click="importFileRef.click()">
        导入清单文件
      </el-button>
      <input ref="importFileRef" type="file" accept=".json,application/json"
             style="display: none" @change="onImportFile" />
    </el-card>

    <div class="main">
      <el-card v-if="current" shadow="never">
        <div class="head">
          <div>
            <b>{{ current.name }}</b>
            <span class="desc">{{ current.description }}</span>
          </div>
          <div class="head-ops">
            <template v-if="!current.builtin">
              <el-switch v-model="editMode" active-text="编辑模式" size="small" class="edit-switch" />
              <el-button size="small" @click="editVisible = true">清单设置</el-button>
              <el-button size="small" type="danger" plain @click="deleteList(current)">删除</el-button>
            </template>
            <el-button size="small" text :type="showFilterBar ? 'primary' : 'default'"
                       @click="showFilterBar = !showFilterBar">
              筛选 / 排序{{ showFilterBar ? ' ▲' : ' ▼' }}
            </el-button>
            <el-button size="small" text @click="exportChecklist">导出</el-button>
            <el-button type="primary" :loading="summarizing" @click="openSummarizePick">归纳例句</el-button>
          </div>
        </div>
        <div v-if="showFilterBar" class="filter-bar">
          <span class="filter-label">剧情类型</span>
          <el-select v-model="filters.storyTypes" multiple collapse-tags placeholder="全部"
                     clearable style="width: 210px" size="small" @change="onFilterChange">
            <el-option v-for="o in storyTypeOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <span class="filter-label">团体</span>
          <el-select v-model="filters.groups" multiple collapse-tags placeholder="全部"
                     clearable style="width: 180px" size="small" @change="onFilterChange">
            <el-option v-for="o in groupOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <span class="filter-label">角色</span>
          <el-autocomplete v-model="characterInput" clearable
                           placeholder="角色（输入或选择）" style="width: 170px" size="small"
                           :fetch-suggestions="querySpeakers"
                           @select="(item) => onCharacterFilter(item.value)"
                           @change="onCharacterFilter">
            <template #default="{ item }">
              <span v-if="item.jpFull">{{ item.jpFull }}（{{ item.cnFull }}）</span>
              <span v-else>{{ item.speaker }}<template v-if="item.cn && item.cn !== item.speaker">（{{ item.cn }}）</template></span>
              <span class="sp-cnt">{{ item.count }} 句</span>
            </template>
          </el-autocomplete>
          <span class="filter-hint">空白角色台词输入「无说话人」</span>
        </div>
        <div class="filters2">
          <span class="filter-label">活动</span>
          <el-autocomplete v-model="eventInput" clearable value-key="eventId"
                           placeholder="搜索或选择（活动号/日文/中文）"
                           style="width: 240px" size="small"
                           :fetch-suggestions="queryEvents"
                           @select="onEventSelect" @change="onEventInput">
            <template #default="{ item }">
              <span>{{ item.eventId }} {{ item.name.replace(/^\d+ /, '') }}</span>
              <span v-if="item.nameCn" class="ev-cn">（{{ item.nameCn }}）</span>
              <span class="sp-cnt">{{ item.date }}</span>
            </template>
          </el-autocomplete>
          <span class="filter-label">时间</span>
          <el-date-picker v-model="dateRange" type="daterange" clearable
                          value-format="YYYY-MM-DD" size="small"
                          start-placeholder="开始日期" end-placeholder="结束日期"
                          style="width: 240px" @change="onDateRange" />
          <el-radio-group v-model="summarySort" size="small" @change="onSummarySortChange">
            <el-radio-button value="relevance">相关度</el-radio-button>
            <el-radio-button value="release">
              实装时间<span class="sort-note">（推测）</span>
            </el-radio-button>
          </el-radio-group>
          <el-radio-group v-model="summaryOrder" size="small" @change="onSummarySortChange">
            <el-radio-button value="desc">{{ summarySort === 'relevance' ? '高→低' : '新→旧' }}</el-radio-button>
            <el-radio-button value="asc">{{ summarySort === 'relevance' ? '低→高' : '旧→新' }}</el-radio-button>
          </el-radio-group>
          <span v-if="summarySort === 'relevance'" class="tiebreak">
            同分时
            <el-radio-group v-model="tiebreak" size="small" @change="onTiebreakChange">
              <el-radio-button value="asc">早在前</el-radio-button>
              <el-radio-button value="desc">晚在前</el-radio-button>
            </el-radio-group>
          </span>
        </div>
        <div v-if="summarizing" class="summarize-progress">
          <el-progress :percentage="shownProgress" :stroke-width="10" />
          <span class="progress-note">归纳中 {{ summary.length }}/{{ summaryTotal }} 条</span>
        </div>
        <div v-if="!summarizing && !summary.length" class="entry-list">
          <div v-for="(e, idx) in entries" :key="e.id"
               :class="['entry', { dragging: dragEntryIdx === idx }]"
               :draggable="editMode && !current.builtin"
               @dragstart="onEntryDragStart(idx, $event)" @dragover.prevent="onEntryDragOver(idx)"
               @dragend="onEntryDragEnd">
            <div class="entry-main">
              <el-icon v-if="editMode && !current.builtin" class="drag-ico"><Rank /></el-icon>
              <router-link v-if="entryLinkable(e)" class="expr"
                           :to="{ path: '/', query: { q: e.query || e.expression } }"
                           :title="e.query ? '在搜索页查询该条目（按实际查询）'
                                    : '在搜索页查询该条目（按显示形式）'">
                {{ e.expression }}</router-link>
              <span v-else class="expr plain"
                    title="该用法的结果未收录，默认不可搜索（可在设置中允许）">
                {{ e.expression }}</span>
              <el-tag v-if="e.ambiguous" size="small" type="warning" effect="plain"
                      class="amb-tag" title="该用法可能有歧义或未搜到对应结果，默认不可搜索（可在设置中允许）">
                有歧义/未搜到该用法
              </el-tag>
              <span class="note">{{ e.note }}</span>
            </div>
            <div v-if="editMode && !current.builtin" class="entry-ops">
              <el-button size="small" text @click="copyEntryRow(e)">复制</el-button>
              <el-button size="small" text type="primary" @click="openEntryEdit(e)">编辑</el-button>
              <el-button size="small" text type="danger" @click="removeEntryRow(e)">删除</el-button>
            </div>
          </div>
          <el-empty v-if="!entries.length" description="清单为空，添加条目或从其他清单导入" />
          <div v-if="editMode && !current.builtin" class="add-entry-row">
            <el-button size="small" type="primary" plain @click="openEntryEdit()">+ 添加条目</el-button>
            <el-button size="small" type="primary" plain @click="openImport">从清单导入</el-button>
          </div>
        </div>
      </el-card>

      <div v-if="summary.length" class="summary">
        <el-alert type="info" :closable="false" class="translation-note"
                  title="译文与语义说明：国服与日服字幕并非一一对应，标注「译文推测」的译文为推断结果，可能不准确，发现译文有误可点译文旁的 ⚠ 标记；查询与归纳只按语法结构匹配、不判断语义，命中的例句可能与条目说明的语义要求不完全一致（标记为「有歧义/未搜到该用法」的条目表示未命中该意思的例句），请自行甄别" />
        <EntrySummaryCard v-for="e in summary" :key="e.entryId" :entry="e"
                          :checklist-id="current && current.id" :builtin="current && current.builtin"
                          :settings="settings"
                          :sort-key="summarySort" :sort-order="summaryOrder"
                          :filters="filters"
                          :favorite-category="current ? '来自清单' + current.name : null"
                          :favorites-first="favoritesFirst"
                          @favorite="onFavorite" @detail="openDetail"
                          @ambiguous="onAmbiguousChanged" />
      </div>
    </div>

    <ChecklistEditDialog v-model:visible="editVisible" :checklist="current"
                         @saved="onDialogSaved" />
    <EntryEditDialog v-model:visible="entryEditVisible" :checklist-id="current && current.id"
                     :entry="editingEntry" @saved="reloadEntries" />
    <LineDetailDrawer v-model:visible="drawerVisible" :line-id="drawerLineId"
                      :hit-spans="drawerSpans" :settings="settings"
                      :source-query="detailSourceQuery" @favorite="onFavorite" />

    <el-dialog v-model="pickVisible" title="选择要归纳的条目" width="620px" append-to-body>
      <div class="pick-head">
        <el-checkbox
          :model-value="entries.length > 0 && pickIds.length === entries.length"
          :indeterminate="pickIds.length > 0 && pickIds.length < entries.length"
          @change="(v) => (pickIds = v ? entries.map((e) => e.id) : [])">
          全选
        </el-checkbox>
        <span class="pick-cnt">{{ pickIds.length }}/{{ entries.length }} 条</span>
      </div>
      <div class="pick-list">
        <div v-for="e in entries" :key="e.id" class="pick-item">
          <el-checkbox :model-value="pickIds.includes(e.id)"
                       @change="(v) => togglePick(e.id, v)">
            <span class="pick-expr">{{ e.expression }}</span>
          </el-checkbox>
          <div v-if="e.note" class="pick-note">{{ e.note }}</div>
        </div>
      </div>
      <template #footer>
        <el-button @click="pickVisible = false">取消</el-button>
        <el-button type="primary" @click="startPickedSummarize">开始归纳</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importVisible" title="从清单导入条目" width="560px" append-to-body>
      <el-form label-width="80px">
        <el-form-item label="来源清单">
          <el-select v-model="importFrom" filterable style="width: 100%"
                     placeholder="选择内置或其他自定义清单" @change="onImportFromChange">
            <el-option v-for="l in lists.filter((x) => x.id !== current?.id)" :key="l.id"
                       :label="l.name + (l.builtin ? '（内置）' : '')" :value="l.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="选择条目">
          <el-select v-model="importIds" multiple filterable collapse-tags
                     style="width: 100%" placeholder="勾选要导入的条目">
            <el-option v-for="e in importCandidates" :key="e.id" :value="e.id"
                       :label="e.expression + (e.note ? ' — ' + e.note : '')" />
          </el-select>
        </el-form-item>
      </el-form>
      <div class="import-tip">
        导入后可在编辑模式下修改显示形式与实际查询；与当前清单重复的条目会自动跳过
      </div>
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="doImport">导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.layout { display: flex; gap: 12px; align-items: flex-start; }
.side { width: 220px; flex-shrink: 0; }
.main { flex: 1; min-width: 0; }
.group-title { font-size: 12px; color: #c0c4cc; margin: 10px 0 4px; }
.list-item { padding: 8px 10px; border-radius: 4px; cursor: pointer; font-size: 14px; }
.list-item:hover { background: var(--el-color-primary-light-9); }
.list-item.active { background: var(--el-color-primary-light-9); color: var(--el-color-primary); font-weight: 600; }
.cnt { float: right; color: #c0c4cc; font-size: 12px; }
.new-btn { margin-top: 10px; width: 100%; }
.head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 8px; }
.head-ops { display: flex; gap: 8px; align-items: center; }
.sort-note { font-size: 11px; opacity: 0.75; }
.filter-bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
              margin-bottom: 10px; padding: 8px 10px; background: #fafbfc;
              border-radius: 4px; border: 1px dashed #e4e7ed; }
.filter-label { font-size: 12px; color: #909399; }
.sp-cnt { float: right; color: #c0c4cc; font-size: 12px; margin-left: 16px; }
.filter-hint { font-size: 11px; color: #c0c4cc; }
.summarize-progress { margin-bottom: 10px; }
.progress-note { font-size: 12px; color: #909399; margin-left: 8px; }
.edit-switch { margin-right: 4px; }
.desc { color: #909399; font-size: 12px; margin-left: 8px; }
.entry-list { margin-top: 8px; }
.entry { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; padding: 6px 0; border-bottom: 1px dashed #ebeef5; }
.entry.dragging { opacity: 0.45; }
.entry-main { min-width: 0; display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.entry-ops { flex-shrink: 0; }
.add-entry-row { margin-top: 8px; display: flex; gap: 8px; }
.expr { color: var(--el-color-primary); font-weight: 600; margin-right: 10px; text-decoration: none; }
.expr:hover { text-decoration: underline; }
.expr.plain { color: #606266; cursor: default; }
.expr.plain:hover { text-decoration: none; }
.drag-ico { color: #c0c4cc; cursor: grab; flex-shrink: 0; }
.drag-ico:active { cursor: grabbing; }
.list-item.dragging { opacity: 0.45; }
.note { color: #909399; font-size: 13px; }
.amb-tag { margin-left: 4px; transform: scale(0.85); }
.translation-note { margin-bottom: 8px; }
.import-tip { font-size: 12px; color: #909399; }
.summary { margin-top: 12px; }
.pick-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.pick-cnt { font-size: 12px; color: #909399; }
.pick-list { max-height: 480px; overflow-y: auto; }
.pick-item { padding: 6px 0 6px 10px; border-left: 2px solid #f0f2f5; margin: 6px 0; }
.pick-expr { font-weight: 600; color: var(--el-color-primary); }
.pick-note { font-size: 12px; color: #c0c4cc; margin-left: 24px; margin-top: 2px; }
</style>
