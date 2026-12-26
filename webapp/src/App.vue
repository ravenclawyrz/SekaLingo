<script setup>
import { onMounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api/client'
import { applyTheme } from './theme'

const route = useRoute()
const router = useRouter()
const ready = ref(true)

const active = computed(() => {
  const m = { search: '/', checklists: '/checklists', favorites: '/favorites', settings: '/settings' }
  return m[route.name] || '/'
})

onMounted(async () => {
  // 加载保存的主题色（失败则保持默认蓝）
  try {
    const s = await api.getSettings()
    applyTheme(s.theme_color)
  } catch { /* 忽略 */ }
  try {
    const s = await api.status()
    ready.value = s.state === 'ready'
    if (!ready.value && route.name !== 'bootstrap' && route.name !== 'settings') {
      router.push('/bootstrap')
    }
  } catch {
    ready.value = false
    if (route.name !== 'bootstrap') router.push('/bootstrap')
  }
})
</script>

<template>
  <div class="app">
    <div class="top-nav-wrap">
      <el-menu mode="horizontal" :default-active="active" router class="top-nav">
        <div class="brand">SekaLingo<span class="brand-en">（語学のセカイ）</span></div>
        <el-menu-item index="/">搜索</el-menu-item>
        <el-menu-item index="/checklists">清单</el-menu-item>
        <el-menu-item index="/favorites">收藏</el-menu-item>
        <el-menu-item index="/settings">设置</el-menu-item>
      </el-menu>
      <span class="subtitle">PJSK 爱好者的日语学习例句检索工具</span>
    </div>
    <div class="page">
      <router-view />
    </div>
  </div>
</template>

<style>
body { margin: 0; background: #f5f7fa; font-family: 'Helvetica Neue', 'PingFang SC', 'Microsoft YaHei', sans-serif; }
.app { min-height: 100vh; }
.top-nav-wrap { position: relative; }
.top-nav { display: flex; align-items: center; padding: 0 16px; }
.brand { font-weight: 700; font-size: 16px; margin-right: 24px; color: var(--el-color-primary); }
.brand-en { font-size: 12px; font-weight: 500; opacity: 0.6; margin-left: 8px; }
.subtitle { position: absolute; right: 16px; top: 50%; transform: translateY(-50%);
            font-size: 12px; color: #909399; white-space: nowrap; }
.page { max-width: 1100px; margin: 16px auto; padding: 0 12px; }
.hit { color: var(--el-color-primary); font-weight: 700; background: var(--el-color-primary-light-9); border-radius: 2px; padding: 0 1px; }
ruby rt { font-size: 0.62em; color: #909399; }
.line-actions { display: flex; gap: 4px; flex-shrink: 0; }
</style>
