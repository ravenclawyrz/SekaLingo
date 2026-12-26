// ApiClient（详细设计 5.3）：Axios 封装，统一错误对象 {code, message}
import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 60000 })

http.interceptors.response.use(
  (r) => r.data,
  (err) => {
    const detail = err.response?.data?.detail
    const e = new Error(detail?.message || err.message || '请求失败')
    e.code = detail?.code || (err.response ? `http_${err.response.status}` : 'network')
    throw e
  },
)

export const api = {
  // 查询与状态
  search: (payload) => http.post('/search', payload),
  status: () => http.get('/status'),
  lineDetail: (id) => http.get(`/lines/${id}`),
  searchSpeakers: (q = '', limit = 20) =>
    http.get('/speakers', { params: { q, limit } }),
  // 收藏
  getFavorites: () => http.get('/favorites'),
  addFavorite: (lineId, query = null) => http.post('/favorites', { lineId, query }),
  updateFavorite: (lineId, data) => http.put(`/favorites/${lineId}`, data),
  removeFavorite: (lineId, query = null) =>
    http.delete(`/favorites/${lineId}`, { params: query ? { query } : {} }),
  // 翻译错误报告（用户个性化标记）
  reportTranslationError: (lineId) => http.post('/translation-errors', { lineId }),
  clearTranslationError: (lineId) => http.delete(`/translation-errors/${lineId}`),
  // 设置
  getSettings: () => http.get('/settings'),
  putSettings: (s) => http.put('/settings', s),
  resetSettings: () => http.post('/settings/reset'),
  // 清单
  getChecklists: () => http.get('/checklists'),
  getChecklist: (id) => http.get(`/checklists/${id}`),
  summarize: (id, offset, limit, sort = 'relevance', filters = null, order = 'desc', entryIds = null) =>
    http.post(`/checklists/${id}/summarize`, { offset, limit, sort, filters, order, entryIds }),
  entryResults: (id, entryId, limit, sort = 'relevance', filters = null, order = 'desc') =>
    http.post(`/checklists/${id}/entries/${entryId}/results`, { limit, sort, filters, order }),
  pinLine: (id, entryId, lineId) =>
    http.post(`/checklists/${id}/entries/${entryId}/pins`, { lineId }),
  unpinLine: (id, entryId, lineId) =>
    http.delete(`/checklists/${id}/entries/${entryId}/pins/${lineId}`),
  createChecklist: (data) => http.post('/checklists', data),
  exportChecklistUrl: (id) => `/api/checklists/${id}/export`,
  importChecklist: (data) => http.post('/checklists/import', data),
  updateChecklist: (id, data) => http.put(`/checklists/${id}`, data),
  deleteChecklist: (id) => http.delete(`/checklists/${id}`),
  addEntry: (id, data) => http.post(`/checklists/${id}/entries`, data),
  updateEntry: (id, entryId, data) => http.put(`/checklists/${id}/entries/${entryId}`, data),
  copyEntry: (id, entryId) => http.post(`/checklists/${id}/entries/${entryId}/copy`),
  deleteEntry: (id, entryId) => http.delete(`/checklists/${id}/entries/${entryId}`),
  reorderChecklists: (checklistIds) => http.post('/checklists/reorder', { checklistIds }),
  reorderEntries: (id, entryIds) => http.post(`/checklists/${id}/reorder`, { entryIds }),
  importEntries: (id, fromId, entryIds) =>
    http.post(`/checklists/${id}/import`, { fromId, entryIds }),
  // 更新
  startUpdate: () => http.post('/update'),
  importLocal: () => http.post('/update/import-local'),
  events: (q = '') => http.get('/events' + (q ? '?q=' + encodeURIComponent(q) : '')),
}

export function notifyError(err, fallback = '操作失败') {
  const message = err?.message || fallback
  // 由调用方引入 ElMessage 以避免循环依赖
  return message
}
