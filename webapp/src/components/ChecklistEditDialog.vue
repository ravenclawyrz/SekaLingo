<script setup>
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api/client'
import EntryEditDialog from './EntryEditDialog.vue'

// 清单编辑对话框（详细设计 4.4）：名称/描述 + 条目表格 + 增删改（条目表单见 EntryEditDialog）
const props = defineProps({
  visible: { type: Boolean, default: false },
  checklist: { type: Object, default: null }, // {id, name, description, builtin, entries?}
})
const emit = defineEmits(['update:visible', 'saved'])

const name = ref('')
const description = ref('')
const entries = ref([])
const entryDialog = ref(false)
const editingEntry = ref(null)

watch(
  () => [props.visible, props.checklist],
  async ([vis, cl]) => {
    if (!vis || !cl) return
    name.value = cl.name || ''
    description.value = cl.description || ''
    await reloadEntries()
  },
)

async function reloadEntries() {
  if (!props.checklist) return
  const r = await api.getChecklist(props.checklist.id)
  entries.value = r.entries.map((e) => ({ ...e }))
}

function openEntry(entry = null) {
  editingEntry.value = entry
  entryDialog.value = true
}

async function onEntrySaved() {
  await reloadEntries()
  emit('saved') // 同步清单页条目列表
}

async function removeEntry(row) {
  try {
    await api.deleteEntry(props.checklist.id, row.id)
    entries.value = entries.value.filter((e) => e.id !== row.id)
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

async function save() {
  if (!name.value.trim()) return ElMessage.warning('清单名称不能为空')
  try {
    await api.updateChecklist(props.checklist.id,
      { name: name.value, description: description.value || null })
    ElMessage.success('已保存')
    emit('saved')
    emit('update:visible', false)
  } catch (e) {
    ElMessage.error(e.message || '保存失败')
  }
}
</script>

<template>
  <el-dialog :model-value="visible" title="编辑清单" width="640px"
             @close="emit('update:visible', false)">
    <el-form label-width="80px">
      <el-form-item label="清单名称">
        <el-input v-model="name" maxlength="50" />
      </el-form-item>
      <el-form-item label="描述">
        <el-input v-model="description" type="textarea" :rows="2" />
      </el-form-item>
    </el-form>
    <el-table :data="entries" size="small" border>
      <el-table-column prop="expression" label="表达" min-width="180" />
      <el-table-column prop="query" label="实际查询" min-width="180">
        <template #default="{ row }">
          <span v-if="row.query" class="q-cell">{{ row.query }}</span>
          <span v-else class="q-none">（同表达）</span>
        </template>
      </el-table-column>
      <el-table-column prop="note" label="说明" min-width="160" />
      <el-table-column prop="reading" label="读音" min-width="120" />
      <el-table-column label="操作" width="140">
        <template #default="{ row }">
          <el-button size="small" text type="primary" @click="openEntry(row)">编辑</el-button>
          <el-button size="small" text type="danger" @click="removeEntry(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <div class="add-row">
      <el-button size="small" type="primary" plain @click="openEntry()">+ 添加条目</el-button>
    </div>
    <template #footer>
      <el-button @click="emit('update:visible', false)">取消</el-button>
      <el-button type="primary" @click="save">保存</el-button>
    </template>

    <EntryEditDialog v-model:visible="entryDialog" :checklist-id="props.checklist?.id"
                     :entry="editingEntry" @saved="onEntrySaved" />
  </el-dialog>
</template>

<style scoped>
.add-row { margin-top: 8px; }
.q-cell { font-size: 12px; color: #606266; word-break: break-all; }
.q-none { font-size: 12px; color: #c0c4cc; }
</style>
