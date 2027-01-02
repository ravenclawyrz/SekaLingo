<script setup>
import { ref, reactive, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api/client'
import ResultList from '../components/ResultList.vue'
import LineDetailDrawer from '../components/LineDetailDrawer.vue'
import { STORY_TYPE_LABELS, GROUP_LABELS, queryVariants } from '../api/types'
import { WILDCARDS, WILDCARD_HELP, WILDCARD_HINTS } from '../api/wildcards'
import { QuestionFilled } from '@element-plus/icons-vue'

// 搜索页（详细设计 4.2）：搜索框 + 筛选/排序条 + 结果列表 + 详情抽屉
const route = useRoute()
const settings = ref({})
const query = ref('')
const filters = reactive({ storyTypes: [], groups: [], characters: [], eventIds: [],
  startDate: null, endDate: null })
const dateRange = ref(null)
const eventOptions = ref([])
const eventInput = ref('')
const sort = reactive({ key: 'relevance', order: 'desc' })
const tiebreak = ref('asc')   // 相关度同分时实装时间方向（持久化设置）
const page = ref(1)
const pageSize = ref(50)
const result = ref(null)
const loading = ref(false)
const drawerVisible = ref(false)
const drawerLineId = ref(null)
const drawerSpans = ref(null)

const characterInput = ref('')
const speakerOptions = ref([])
const speakerLoading = ref(false)

function onCharacterInput(v) {
  filters.characters = v ? [v] : []
  if (result.value) doSearch(1)
}

// 角色搜索匹配（远程自动补全下拉；自由文本仍可直接输入）
function querySpeakers(q, cb) {
  api.searchSpeakers(q || '', 30)
    .then((list) => cb(list.map((s) => ({ value: s.speaker, speaker: s.speaker, cn: s.cn, jpFull: s.jpFull, cnFull: s.cnFull, count: s.count }))))
    .catch(() => cb([]))
}

// 剧情类型/团体筛选：仅在本次会话生效（默认值在设置页配置）
function onDefaultFilterChange() {
  if (result.value) doSearch(1)
}

const storyTypeOptions = Object.entries(STORY_TYPE_LABELS).map(([v, l]) => ({ value: v, label: l }))
const groupOptions = Object.entries(GROUP_LABELS).map(([v, l]) => ({ value: v, label: l }))

const totalPages = computed(() => Math.ceil((result.value?.total || 0) / pageSize.value))

const helpVisible = ref(false)
const inputRef = ref(null)

function insertWildcard(w) {
  // 标签点击用 @mousedown.prevent 保持输入框焦点，此处始终在光标处插入
  const el = inputRef.value?.input || inputRef.value?.$el?.querySelector('input')
  if (el) {
    const s = el.selectionStart ?? query.value.length
    const e = el.selectionEnd ?? query.value.length
    query.value = query.value.slice(0, s) + w + query.value.slice(e)
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(s + w.length, s + w.length)
    })
  } else {
    query.value = (query.value + w).trimStart()
  }
}

onMounted(async () => {
  try {
    eventOptions.value = await api.events()
  } catch { /* 活动列表失败不影响搜索 */ }
  try {
    settings.value = await api.getSettings()
    pageSize.value = settings.value.page_size || 50
    // 初始排序与筛选跟随默认设置
    if (settings.value.default_sort === 'release') sort.key = 'release'
    if (settings.value.default_sort_order === 'asc') sort.order = 'asc'
    tiebreak.value = settings.value.tiebreak_release_order || 'asc'
    filters.storyTypes = settings.value.default_story_types || []
    filters.groups = settings.value.default_groups || []
  } catch (e) {
    ElMessage.error(e.message)
  }
  // 从清单条目等链接进入：?q=表达式 自动执行搜索；
  // 含「 / 」或可选括号的条目按变体拆分逐条搜索合并（清单链接规范化，非斜杠查询语法）
  const q = route.query.q
  if (q && typeof q === 'string' && q.trim()) {
    query.value = q.trim()
    const variants = queryVariants(q.trim())
    if (variants.length > 1 || variants[0] !== q.trim()) {
      await mergedLinkSearch(variants)
    } else {
      doSearch(1)
    }
  }
})

async function mergedLinkSearch(variants) {
  loading.value = true
  const seen = new Set()
  const items = []
  for (const v of variants) {
    try {
      const r = await api.search({ query: v, filters, sort, page: 1, pageSize: 100 })
      for (const it of r.items) {
        if (!seen.has(it.lineId)) {
          seen.add(it.lineId)
          items.push(it)
        }
      }
    } catch { /* 忽略单个变体失败 */ }
    if (items.length >= 100) break
  }
  result.value = {
    total: seen.size, page: 1, pageSize: pageSize.value,
    tooMany: seen.size > 1000, items: items.slice(0, pageSize.value),
  }
  loading.value = false
}

async function doSearch(p = 1) {
  page.value = p
  const raw = query.value.trim()
  // 设置了筛选时可留空（全通配符查询）；无筛选时必须输入内容
  const hasFilters = filters.storyTypes.length || filters.groups.length
    || filters.characters.length || filters.eventIds.length
    || filters.startDate || filters.endDate
  if (!raw && !hasFilters) return
  loading.value = true
  try {
    result.value = await api.search({
      query: raw,
      filters,
      sort: { key: sort.key, order: sort.order },
      page: p,
      pageSize: pageSize.value,
    })
  } catch (e) {
    ElMessage.error(e.message || '查询失败')
  } finally {
    loading.value = false
  }
}

async function onTiebreakChange() {
  try {
    await api.putSettings({ tiebreak_release_order: tiebreak.value })
    if (result.value) doSearch(1)
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  }
}

function queryEvents(q, cb) {
  // 后端过滤：活动号/日文名/国服译名/角色名（读音·罗马音·简称）均可命中
  api.events(q || '').then(cb).catch(() => cb([]))
}

function onEventSelect(item) {
  filters.eventIds = [item.eventId]
  if (result.value) doSearch(1)
}

function onEventInput(v) {
  if (!v) {
    filters.eventIds = []
    if (result.value) doSearch(1)
  }
}

function onDateRange(v) {
  filters.startDate = v && v[0] ? v[0] : null
  filters.endDate = v && v[1] ? v[1] : null
  if (result.value) doSearch(1)
}

function clearFilters() {
  filters.storyTypes = []
  filters.groups = []
  filters.characters = []
  filters.eventIds = []
  eventInput.value = ''
  filters.startDate = null
  filters.endDate = null
  dateRange.value = null
  if (result.value) doSearch(1)
}

function onFavorite(item) {
  // 按当前关键词收藏/取消；同句在其他关键词下的收藏保留
  const q = query.value.trim() || null
  const queries = item.favoriteQueries || []
  const hasCurrent = queries.includes(q)
  const call = hasCurrent ? api.removeFavorite(item.lineId, q)
    : api.addFavorite(item.lineId, q)
  call.then(() => {
    item.favoriteQueries = hasCurrent
      ? queries.filter((x) => x !== q)
      : [...queries, q]
    item.favorite = item.favoriteQueries.length > 0
  }).catch((e) => ElMessage.error(e.message))
}

function openDetail(item) {
  drawerLineId.value = item.lineId
  drawerSpans.value = item.hitSpans || null
  drawerVisible.value = true
}
</script>

<template>
  <div>
    <el-card shadow="never">
      <el-input ref="inputRef" v-model="query" size="large" clearable
                placeholder="输入日语单词 / 短语 / 语法模式（通配符「〜」、形态标记 [Vて]；设置筛选后可留空搜索全部）"
                @keyup.enter="doSearch(1)">
        <template #append>
          <el-button type="primary" :loading="loading" @click="doSearch(1)">搜索</el-button>
        </template>
      </el-input>
      <div class="wildcard-chips">
        <span class="chips-hint">形态通配符（点击插入）：</span>
        <el-tooltip v-for="w in WILDCARDS" :key="w" :content="WILDCARD_HINTS[w]" placement="top">
          <el-tag class="chip" effect="plain"
                  @mousedown.prevent @click="insertWildcard(w)">{{ w }}</el-tag>
        </el-tooltip>
        <el-button circle size="small" text class="help-btn" title="通配符说明"
                   @click="helpVisible = true">
          <el-icon><QuestionFilled /></el-icon>
        </el-button>
      </div>
      <el-dialog v-model="helpVisible" title="形态通配符说明" width="640px">
        <el-table :data="WILDCARD_HELP" size="small" border max-height="420">
          <el-table-column prop="0" label="通配符" width="130" />
          <el-table-column prop="1" label="含义" min-width="220" />
          <el-table-column prop="2" label="例句/示例" min-width="220" />
        </el-table>
        <p class="help-tip">用法：与普通文本或「〜」组合使用，标记与相邻文本默认紧邻（间距 0）。<br/>
          例：[V基本]そうだ（传闻）、[Vます]そうだ / [A1語幹]そうだ（様态）、[N]だけ、[用連体]のに。<br/>
          标记括号支持三种字体：英文半角 [ ]、日文全角 ［ ］、中文 【 】，混用亦可。<br/>
          并列查询与可选括号（斜线、小括号）仅在清单条目的「实际查询」中使用，搜索框为字面查询。</p>
      </el-dialog>
      <div class="bars">
        <div class="filters">
          <el-select v-model="filters.storyTypes" multiple collapse-tags placeholder="剧情类型"
                     clearable style="width: 190px" @change="onDefaultFilterChange">
            <el-option v-for="o in storyTypeOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <el-select v-model="filters.groups" multiple collapse-tags placeholder="团体"
                     clearable style="width: 170px" @change="onDefaultFilterChange">
            <el-option v-for="o in groupOptions" :key="o.value" :label="o.label" :value="o.value" />
          </el-select>
          <el-autocomplete v-model="characterInput" clearable
                           placeholder="角色（输入或选择）" style="width: 170px"
                           :fetch-suggestions="querySpeakers"
                           @select="(item) => onCharacterInput(item.value)"
                           @change="onCharacterInput">
            <template #default="{ item }">
              <span v-if="item.jpFull">{{ item.jpFull }}（{{ item.cnFull }}）</span>
              <span v-else>{{ item.speaker }}<template v-if="item.cn && item.cn !== item.speaker">（{{ item.cn }}）</template></span>
              <span class="sp-cnt">{{ item.count }} 句</span>
            </template>
          </el-autocomplete>
          <span class="filter-hint">空白角色台词输入「无说话人」</span>
        </div>
        <div class="filters2">
          <el-autocomplete v-model="eventInput" clearable value-key="eventId"
                           placeholder="活动（搜索或选择，匹配活动号/日文名/中文译名）"
                           style="width: 230px"
                           :fetch-suggestions="queryEvents"
                           @select="onEventSelect" @change="onEventInput">
            <template #default="{ item }">
              <span>{{ item.eventId }} {{ item.name.replace(/^\d+ /, '') }}</span>
              <span v-if="item.nameCn" class="ev-cn">（{{ item.nameCn }}）</span>
              <span class="sp-cnt">{{ item.date }}</span>
            </template>
          </el-autocomplete>
          <el-date-picker v-model="dateRange" type="daterange" clearable
                          value-format="YYYY-MM-DD"
                          start-placeholder="开始日期" end-placeholder="结束日期"
                          style="width: 240px" @change="onDateRange" />
          <el-button size="small" text @click="clearFilters">清除筛选</el-button>
        </div>
        <div class="sorts">
          <el-radio-group v-model="sort.key" size="small" @change="result && doSearch(1)">
            <el-radio-button value="relevance">相关度</el-radio-button>
            <el-radio-button value="release">
              实装时间<span class="sort-note">（推测）</span>
            </el-radio-button>
          </el-radio-group>
          <el-radio-group v-model="sort.order" size="small" @change="result && doSearch(1)">
            <el-radio-button value="desc">{{ sort.key === 'relevance' ? '高→低' : '新→旧' }}</el-radio-button>
            <el-radio-button value="asc">{{ sort.key === 'relevance' ? '低→高' : '旧→新' }}</el-radio-button>
          </el-radio-group>
          <span v-if="sort.key === 'relevance'" class="tiebreak">
            同分时
            <el-radio-group v-model="tiebreak" size="small" @change="onTiebreakChange">
              <el-radio-button value="asc">早在前</el-radio-button>
              <el-radio-button value="desc">晚在前</el-radio-button>
            </el-radio-group>
          </span>
          <span class="ps">每页
            <el-input-number v-model="pageSize" :min="10" :max="200" size="small"
                             @change="result && doSearch(1)" />
          </span>
        </div>
      </div>
    </el-card>

    <el-card v-if="result" shadow="never" class="results">
      <el-alert v-if="result.tooMany" type="warning" :closable="false"
                title="结果过多，建议筛选" class="too-many" />
      <el-alert type="info" :closable="false" class="translation-note"
                title="译文与语义说明：国服与日服字幕并非一一对应，标注「译文推测」的译文为推断结果，可能不准确，发现译文有误可点译文旁的 ⚠ 标记；形态通配符与清单查询只按语法结构匹配、不判断语义，命中的例句可能与条目说明的语义要求不完全一致，请自行甄别" />
      <ResultList :items="result.items" :settings="settings" :current-query="query"
                  @favorite="onFavorite" @detail="openDetail" />
      <div class="pager">
        <el-pagination background layout="prev, pager, next" :total="result.total"
                       :page-size="pageSize" :current-page="page"
                       @current-change="doSearch" />
        <span class="total">共 {{ result.total }} 条</span>
      </div>
    </el-card>
    <el-card v-else-if="!loading" shadow="never">
      <el-empty description="输入查询内容开始检索剧情例句" />
    </el-card>

    <LineDetailDrawer v-model:visible="drawerVisible" :line-id="drawerLineId"
                      :hit-spans="drawerSpans" :settings="settings"
                      :source-query="query" @favorite="onFavorite" />
  </div>
</template>

<style scoped>
.bars { display: flex; justify-content: space-between; margin-top: 10px; flex-wrap: wrap; gap: 8px; }
.wildcard-chips { margin-top: 8px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.chips-hint { font-size: 12px; color: #909399; }
.sort-note { font-size: 11px; opacity: 0.75; }
.sp-cnt { float: right; color: #c0c4cc; font-size: 12px; margin-left: 16px; }
.filter-hint { font-size: 11px; color: #c0c4cc; }
.chip { cursor: pointer; }
.chip:hover { border-color: var(--el-color-primary); color: var(--el-color-primary); }
.help-btn { color: #909399; }
.help-tip { font-size: 12px; color: #909399; margin-top: 10px; line-height: 1.8; }
.filters { display: flex; gap: 8px; align-items: center; }
.filters2 { display: flex; gap: 8px; align-items: center; margin-top: 8px; }
.sorts { display: flex; gap: 8px; align-items: center; }
.ps { font-size: 12px; color: #909399; display: flex; align-items: center; gap: 4px; }
.results { margin-top: 12px; }
.too-many { margin-bottom: 8px; }
.translation-note { margin-bottom: 8px; }
.pager { display: flex; justify-content: space-between; align-items: center; margin-top: 12px; }
.total { font-size: 13px; color: #909399; }
</style>
