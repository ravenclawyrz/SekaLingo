import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'search', component: () => import('../views/SearchView.vue') },
  { path: '/checklists', name: 'checklists', component: () => import('../views/ChecklistView.vue') },
  { path: '/favorites', name: 'favorites', component: () => import('../views/FavoritesView.vue') },
  { path: '/settings', name: 'settings', component: () => import('../views/SettingsView.vue') },
  { path: '/bootstrap', name: 'bootstrap', component: () => import('../views/BootstrapView.vue') },
]

export default createRouter({ history: createWebHistory(), routes })
