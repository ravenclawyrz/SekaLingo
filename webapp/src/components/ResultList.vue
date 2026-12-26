<script setup>
import ResultItem from './ResultItem.vue'

defineProps({
  items: { type: Array, default: () => [] },
  settings: { type: Object, default: () => ({}) },
  currentQuery: { type: String, default: null }, // 当前搜索关键词（收藏状态判断用）
  showPin: { type: Boolean, default: false },    // 置顶按钮开关（清单归纳上下文）
  pinnedFn: { type: Function, default: null },   // (it) => boolean 置顶状态
})
const emit = defineEmits(['favorite', 'detail', 'copy', 'edit', 'pin'])
</script>

<template>
  <div>
    <ResultItem v-for="it in items" :key="it.lineId" :item="it" :settings="settings"
                :current-query="currentQuery"
                :pinned="pinnedFn ? !!pinnedFn(it) : false"
                :show-pin="showPin"
                @favorite="emit('favorite', $event)" @detail="emit('detail', $event)"
                @copy="emit('copy', $event)" @edit="emit('edit', $event)"
                @pin="emit('pin', $event)" />
    <el-empty v-if="!items.length" description="未找到结果" />
  </div>
</template>
