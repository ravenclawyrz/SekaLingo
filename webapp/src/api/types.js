// 前端类型（JSDoc，与后端 Pydantic 模型一一对应，详细设计 5.2）

/** 剧情类型显示名（详细设计 9.5 映射） */
export const STORY_TYPE_LABELS = {
  main: '主线剧情',
  event: '活动剧情',
  card: '卡面剧情',
  area: '区域对话',
  virtual_live: '虚拟演唱会台词',
  special: '特殊·纪念',
  self: '自我介绍',
  mysekai: '我的世界',
}

/** 团体缩写显示名 */
export const GROUP_LABELS = {
  Ln: 'Leo/need',
  MMJ: 'MORE MORE JUMP!',
  VBS: 'Vivid BAD SQUAD',
  WxS: 'Wonderlands×Showtime',
  N25: '25時、ナイトコードで。',
  VS: 'Virtual Singer',
}

/**
 * 查询友好化（与后端 entry_variants 等价）：按「/」拆变体（空格可有可无）、
 * 去除可选标记括号、统一波浪号。供搜索框、?q= 链接与清单条目复用。
 */
export function queryVariants(expr) {
  const parts = (expr || '').split(/\s*\/\s*/).map((p) => p.trim()).filter(Boolean)
  return parts
    .map((p) => p.replace(/[（(｟][^（）()｟｠]{1,25}[）)｠]/g, (m) => m.slice(1, -1)).replace(/～/g, '〜'))
    .filter(Boolean)
}

/**
 * @typedef {Object} ResultItem
 * @property {number} lineId
 * @property {string} textRaw
 * @property {string|null} speaker
 * @property {string|null} unit
 * @property {{storyType:string, storyKey:string, episodeId:string, episodeTitle:string|null,
 *            chapter:number|null, part:string|null, lineNo:number}} source
 * @property {string|null} translation
 * @property {[string,string][]|null} furigana
 * @property {[number,number][]|null} hitSpans  null 表示整行高亮
 * @property {boolean} favorite
 */

/**
 * @typedef {Object} SearchResponse
 * @property {number} total
 * @property {number} page
 * @property {number} pageSize
 * @property {boolean} tooMany
 * @property {ResultItem[]} items
 */
