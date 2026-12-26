// 主题色：默认蓝 + PJSK 26 角色 + 5 团体代表色（游戏官方印象色）
// 通过覆盖 Element Plus 的 --el-color-primary 系列 CSS 变量实现换肤

export const DEFAULT_THEME = '#409eff'

export const THEME_GROUPS = [
  {
    name: '默认',
    items: [{ name: '默认蓝', color: '#409eff' }],
  },
  {
    name: '团体',
    items: [
      { name: 'Leo/need', color: '#4455dd' },
      { name: 'MORE MORE JUMP!', color: '#88dd44' },
      { name: 'Vivid BAD SQUAD', color: '#ee1166' },
      { name: 'Wonderlands×Showtime', color: '#ff9900' },
      { name: '25時、ナイトコードで。', color: '#884499' },
    ],
  },
  {
    name: 'Virtual Singer',
    items: [
      { name: '初音ミク', color: '#33ccbb' },
      { name: '鏡音リン', color: '#ffcc11' },
      { name: '鏡音レン', color: '#ffee11' },
      { name: '巡音ルカ', color: '#ffbbcc' },
      { name: 'MEIKO', color: '#dd4444' },
      { name: 'KAITO', color: '#3366cc' },
    ],
  },
  {
    name: 'Leo/need',
    items: [
      { name: '星乃一歌', color: '#33aaee' },
      { name: '天馬咲希', color: '#ffdd44' },
      { name: '望月穂波', color: '#ee6666' },
      { name: '日野森志歩', color: '#bbdd22' },
    ],
  },
  {
    name: 'MORE MORE JUMP!',
    items: [
      { name: '花里みのり', color: '#ffccaa' },
      { name: '桐谷遥', color: '#99ccff' },
      { name: '桃井愛莉', color: '#ffaacc' },
      { name: '日野森雫', color: '#99eedd' },
    ],
  },
  {
    name: 'Vivid BAD SQUAD',
    items: [
      { name: '小豆沢こはね', color: '#ff6699' },
      { name: '白石杏', color: '#00bbdd' },
      { name: '東雲彰人', color: '#ff7722' },
      { name: '青柳冬弥', color: '#0077dd' },
    ],
  },
  {
    name: 'Wonderlands×Showtime',
    items: [
      { name: '天馬司', color: '#ffbb00' },
      { name: '鳳えむ', color: '#ff66bb' },
      { name: '草薙寧々', color: '#33dd99' },
      { name: '神代類', color: '#bb88ee' },
    ],
  },
  {
    name: '25時、ナイトコードで。',
    items: [
      { name: '宵崎奏', color: '#bb6688' },
      { name: '朝比奈まふゆ', color: '#8888cc' },
      { name: '東雲絵名', color: '#ccaa88' },
      { name: '暁山瑞希', color: '#ddaacc' },
    ],
  },
]

function hexToRgb(hex) {
  const h = hex.replace('#', '')
  return [
    parseInt(h.slice(0, 2), 16),
    parseInt(h.slice(2, 4), 16),
    parseInt(h.slice(4, 6), 16),
  ]
}

function mix(a, b, ratio) {
  // ratio: a 的占比（0~1）
  const ca = hexToRgb(a)
  const cb = hexToRgb(b)
  const c = ca.map((v, i) => Math.round(v * ratio + cb[i] * (1 - ratio)))
  return '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('')
}

export function applyTheme(color) {
  const root = document.documentElement
  const c = color || DEFAULT_THEME
  root.style.setProperty('--el-color-primary', c)
  // Element Plus 的浅色/深色变体（light-3/5/7/8/9 与 dark-2）
  const levels = { 3: 0.7, 5: 0.5, 7: 0.3, 8: 0.2, 9: 0.1 }
  for (const [n, ratio] of Object.entries(levels)) {
    root.style.setProperty(`--el-color-primary-light-${n}`, mix(c, '#ffffff', ratio))
  }
  root.style.setProperty('--el-color-primary-dark-2', mix(c, '#000000', 0.8))
}
