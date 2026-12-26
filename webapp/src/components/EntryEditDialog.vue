<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus, Close } from '@element-plus/icons-vue'
import { api } from '../api/client'
import { WILDCARDS, WILDCARD_HINTS } from '../api/wildcards'

// 条目编辑对话框（新增/修改）：显示形式 + 实际查询（结构化多情况 + 通配符快捷插入）
const props = defineProps({
  visible: { type: Boolean, default: false },
  checklistId: { type: String, default: null },
  entry: { type: Object, default: null }, // null = 新增
})
const emit = defineEmits(['update:visible', 'saved'])

const form = ref({ id: null, expression: '', note: '', reading: '', queryCases: [''],
                   ambiguous: false })

watch(
  () => [props.visible, props.entry],
  ([vis, entry]) => {
    if (!vis) return
    form.value = entry
      ? { id: entry.id, expression: entry.expression || '', note: entry.note || '',
          reading: entry.reading || '',
          queryCases: entry.query ? entry.query.split(/\s*\/\s*/).filter(Boolean) : [''],
          ambiguous: entry.ambiguous ?? false }
      : { id: null, expression: '', note: '', reading: '', queryCases: [''],
          ambiguous: false }
  },
)

function addQueryCase() {
  form.value.queryCases.push('')
}

function removeQueryCase(i) {
  form.value.queryCases.splice(i, 1)
  if (!form.value.queryCases.length) form.value.queryCases.push('')
}

// 通配符快捷插入：记住最后聚焦的查询情况输入框，在光标处插入
const activeCase = ref(0)
let activeInput = null

function onCaseFocus(i, e) {
  activeCase.value = i
  activeInput = e.target
}

function insertWildcard(w) {
  const i = activeCase.value
  const el = activeInput
  if (el && document.contains(el)) {
    const s = el.selectionStart ?? (form.value.queryCases[i] || '').length
    const e = el.selectionEnd ?? (form.value.queryCases[i] || '').length
    form.value.queryCases[i] = (form.value.queryCases[i] || '').slice(0, s)
      + w + (form.value.queryCases[i] || '').slice(e)
    requestAnimationFrame(() => {
      el.focus()
      el.setSelectionRange(s + w.length, s + w.length)
    })
  } else {
    form.value.queryCases[i] = (form.value.queryCases[i] || '') + w
  }
}

async function saveEntry() {
  const f = form.value
  if (!f.expression.trim()) return ElMessage.warning('语法表达不能为空')
  const cases = f.queryCases.map((c) => (c || '').trim()).filter(Boolean)
  const payload = { expression: f.expression, note: f.note || null,
                    reading: f.reading || null,
                    query: cases.length ? cases.join(' / ') : null,
                    ambiguous: f.ambiguous }
  try {
    if (f.id) {
      await api.updateEntry(props.checklistId, f.id, payload)
    } else {
      await api.addEntry(props.checklistId, payload)
    }
    emit('saved')
    emit('update:visible', false)
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  }
}
</script>

<template>
  <el-dialog :model-value="visible" :title="form.id ? '编辑条目' : '添加条目'"
             width="520px" append-to-body @close="emit('update:visible', false)">
    <el-form label-width="80px">
      <el-form-item label="显示形式">
        <el-input v-model="form.expression" maxlength="100"
                  placeholder="清单中展示的写法，如：〜ことになっている" />
      </el-form-item>
      <el-form-item label="实际查询">
        <div class="query-cases">
          <div v-for="(c, i) in form.queryCases" :key="i" class="case-row">
            <el-input v-model="form.queryCases[i]" maxlength="200"
                      :placeholder="i === 0 ? '查询情况（留空则按显示形式查询）' : '另一种查询情况'"
                      @focus="onCaseFocus(i, $event)" />
            <el-button v-if="form.queryCases.length > 1" circle size="small" text
                       type="danger" title="删除该查询情况" @click="removeQueryCase(i)">
              <el-icon><Close /></el-icon>
            </el-button>
          </div>
          <el-button size="small" text type="primary" @click="addQueryCase">
            <el-icon><Plus /></el-icon>&nbsp;添加查询情况
          </el-button>
          <div class="wc-chips">
            <el-tooltip v-for="w in WILDCARDS" :key="w" :content="WILDCARD_HINTS[w]"
                        placement="top">
              <el-tag class="chip" effect="plain"
                      @mousedown.prevent @click="insertWildcard(w)">{{ w }}</el-tag>
            </el-tooltip>
          </div>
          <div class="case-hint">
            点击上方通配符可在当前查询情况的光标处插入；多种查询情况分别检索后合并结果；
            每种情况可用形态标记（[V基本] 等）与可选小括号，如 [V基本]ことになっている、[Vない形]ことになっている
          </div>
        </div>
      </el-form-item>
      <el-form-item label="说明">
        <el-input v-model="form.note" />
      </el-form-item>
      <el-form-item label="读音">
        <el-input v-model="form.reading" placeholder="可选" />
      </el-form-item>
      <el-form-item label="检索标记">
        <div class="amb-box">
          <el-checkbox v-model="form.ambiguous">标记为「有歧义/未搜到该用法」</el-checkbox>
          <div class="case-hint">
            勾选后该条目默认不可搜索（该用法有歧义或未被检索命中）；
            是否可搜索统一由设置中的开关控制
          </div>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:visible', false)">取消</el-button>
      <el-button type="primary" @click="saveEntry">确定</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.query-cases { width: 100%; }
.case-row { display: flex; gap: 6px; margin-bottom: 6px; }
.wc-chips { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 2px; }
.chip { cursor: pointer; }
.chip:hover { border-color: var(--el-color-primary); color: var(--el-color-primary); }
.case-hint { font-size: 12px; color: #909399; margin-top: 4px; line-height: 1.6; }
.amb-box { width: 100%; }
</style>
