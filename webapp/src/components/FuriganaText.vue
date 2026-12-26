<script setup>
import { computed } from 'vue'

// 注音 + 高亮合一（FR-5/FR-11）：先按命中区间切分，再对每段渲染 <ruby>；
// 命中段加 .hit 类（蓝色加粗，见 App.vue 全局样式）。
const props = defineProps({
  text: { type: String, required: true },
  furigana: { type: Array, default: null },  // [[汉字片段, 读音], ...]
  spans: { type: Array, default: null },     // [start,end][]；null=不处理；含 -1=整行
})

const segments = computed(() => {
  const t = props.text
  // 1) 命中区间切分
  let base
  if (!props.spans || !props.spans.length) {
    base = [{ start: -1, end: -1, hit: false, text: t }]
  } else if (props.spans.some(([s]) => s < 0)) {
    base = [{ start: -1, end: -1, hit: true, text: t }]
  } else {
    const sorted = [...props.spans].sort((a, b) => a[0] - b[0])
    base = []
    let pos = 0
    for (const [s, e] of sorted) {
      if (s > pos) base.push({ start: pos, end: s, hit: false, text: t.slice(pos, s) })
      if (e > s) base.push({ start: s, end: e, hit: true, text: t.slice(s, e) })
      pos = Math.max(pos, e)
    }
    if (pos < t.length) base.push({ start: pos, end: t.length, hit: false, text: t.slice(pos) })
  }
  // 2) 每段再按注音切分渲染 <ruby>
  const out = []
  for (const seg of base) {
    if (!props.furigana || !props.furigana.length) {
      out.push(seg)
      continue
    }
    let pos = 0
    const subs = []
    for (const [surf, reading] of props.furigana) {
      const idx = seg.text.indexOf(surf, pos)
      if (idx < 0) continue
      if (idx > pos) subs.push({ kind: 'text', text: seg.text.slice(pos, idx) })
      subs.push({ kind: 'ruby', text: surf, reading })
      pos = idx + surf.length
    }
    if (pos < seg.text.length) subs.push({ kind: 'text', text: seg.text.slice(pos) })
    if (!subs.length) {
      out.push(seg)
    } else {
      out.push({ ...seg, subs })
    }
  }
  return out
})
</script>

<template>
  <span>
    <template v-for="(seg, i) in segments" :key="i">
      <mark v-if="seg.hit" class="hit">
        <template v-if="seg.subs">
          <template v-for="(s, j) in seg.subs" :key="j">
            <ruby v-if="s.kind === 'ruby'">{{ s.text }}<rt>{{ s.reading }}</rt></ruby>
            <span v-else>{{ s.text }}</span>
          </template>
        </template>
        <template v-else>{{ seg.text }}</template>
      </mark>
      <span v-else>
        <template v-if="seg.subs">
          <template v-for="(s, j) in seg.subs" :key="j">
            <ruby v-if="s.kind === 'ruby'">{{ s.text }}<rt>{{ s.reading }}</rt></ruby>
            <span v-else>{{ s.text }}</span>
          </template>
        </template>
        <template v-else>{{ seg.text }}</template>
      </span>
    </template>
  </span>
</template>
