<script setup>
import { computed } from 'vue'

const props = defineProps({
  text: { type: String, required: true },
  spans: { type: Array, default: null }, // [start,end][]；null=不处理；含 -1 = 整行高亮
})

const segments = computed(() => {
  const t = props.text
  if (!props.spans || !props.spans.length) return [{ text: t, hit: false }]
  const spans = props.spans
  if (spans.some(([s]) => s < 0)) return [{ text: t, hit: true }]
  const sorted = [...spans].sort((a, b) => a[0] - b[0])
  const out = []
  let pos = 0
  for (const [s, e] of sorted) {
    if (s > pos) out.push({ text: t.slice(pos, s), hit: false })
    if (e > s) out.push({ text: t.slice(s, e), hit: true })
    pos = Math.max(pos, e)
  }
  if (pos < t.length) out.push({ text: t.slice(pos), hit: false })
  return out
})
</script>

<template>
  <span>
    <template v-for="(seg, i) in segments" :key="i">
      <mark v-if="seg.hit" class="hit">{{ seg.text }}</mark>
      <span v-else>{{ seg.text }}</span>
    </template>
  </span>
</template>
