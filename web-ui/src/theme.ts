// 全局主题（CSS 变量 + localStorage 持久化）。
//
// 为什么主题 token 的「唯一真源」在这里而不是 style.css：
// ECharts 的配色不在 DOM 里，它读不到 CSS 变量，只能吃 JS 传入的字面颜色。
// 若 token 只写在 style.css，图表配色就得在两处各抄一遍（CSS 抄给 DOM、
// TS 抄给图表），迟早漂移。这里把每套主题的变量集中成一张表，
// 应用时既写 <html data-theme="…"> 又把变量逐条 setProperty 到 inline style
// （inline 优先级最高，页面里任何 `:root{}` 都盖不过它），ECharts 侧则从
// 同一张表生成主题注册名——单一真源，改一处两边同时生效。
//
// style.css 里仍保留一份深色 `:root` 兜底：JS 尚未执行（首帧 / noscript）
// 时的呈现，避免闪白。
//
// ── 视觉语言：macOS 毛玻璃（Vibrancy）────────────────────────────────
// 三层深度 + 系统级 backdrop-blur：
//   --bg 最底（桌面层）→ --bg-panel 中层面板 → --bg-elevated 浮起面
// 硬约束（选型即约束，改 token 前先读）：
//   1. 不用渐变做装饰；层次只靠三级底色 + 1px 半透明描边 + blur
//   2. 不用光晕；阴影只服务于「浮起」语义（弹层/抽屉），且必须柔和
//   3. 圆角上限 12px，不再出现 999px 胶囊到处飞（标签除外）
//   4. 过渡只过渡颜色，200ms ease-out；不做位移/缩放
// 涨跌色刻意「不随主题变调性」：A 股红涨绿跌是语义约定，不是装饰，
// 且红绿对比度在明暗两套底色下都已校验过。

import { computed, ref } from 'vue'

export interface ThemeDef {
  id: string
  /** 主题名（弹窗卡片标题） */
  label: string
  /** 一句话说明，给色觉障碍用户不靠颜色也能分辨 */
  desc: string
  /** 色板预览用的三色（底/面/强调），弹窗里画小方块用 */
  swatch: [string, string, string]
  /** CSS 变量表（键即变量名，含 `--` 前缀） */
  vars: Record<string, string>
}

/**
 * 深色毛玻璃：用白色 alpha 做层次（白 5%~10% 叠在深灰底上），
 * 边框一律白 8%~12%，与 macOS 暗色模式的分隔线同一思路。
 */
const DARK_VARS: Record<string, string> = {
  // 三层深度：桌面 → 面板 → 浮起面
  '--bg': '#141417',
  '--bg-panel': 'rgba(30, 30, 33, 0.78)',
  '--bg-elevated': 'rgba(58, 58, 61, 0.72)',
  '--bg-sunken': 'rgba(0, 0, 0, 0.22)',
  '--bg-hover': 'rgba(255, 255, 255, 0.06)',
  '--bg-active': 'rgba(255, 255, 255, 0.1)',
  '--desktop': '#141417',
  // 描边：全部半透明白，深浅层叠时自动产生层次
  '--border': 'rgba(255, 255, 255, 0.1)',
  '--border-strong': 'rgba(255, 255, 255, 0.16)',
  '--hairline': 'rgba(255, 255, 255, 0.06)',
  // 文字：白 95 / 70 / 40
  '--text': 'rgba(255, 255, 255, 0.95)',
  '--text-muted': 'rgba(255, 255, 255, 0.66)',
  '--text-dim': 'rgba(255, 255, 255, 0.4)',
  // 系统蓝（#0A84FF）+ 语义色
  '--accent': '#0a84ff',
  '--accent-hover': '#3d9dff',
  '--accent-soft': 'rgba(10, 132, 255, 0.16)',
  '--accent-line': 'rgba(10, 132, 255, 0.42)',
  '--on-accent': '#ffffff',
  '--up': '#ff453a',
  '--down': '#30d158',
  '--warn': '#ff9f0a',
  '--info': '#64d2ff',
  // 浮层与模糊
  '--overlay': 'rgba(0, 0, 0, 0.5)',
  '--blur': 'blur(28px) saturate(165%)',
  '--shadow': '0 20px 48px rgba(0, 0, 0, 0.42), 0 2px 8px rgba(0, 0, 0, 0.28)',
  '--shadow-sm': '0 1px 2px rgba(0, 0, 0, 0.24)',
  '--sheen': 'rgba(255, 255, 255, 0.07)',
  '--heat-neutral': 'rgba(255, 255, 255, 0.05)',
  '--warn-soft': 'rgba(255, 159, 10, 0.12)',
  '--warn-line': 'rgba(255, 159, 10, 0.36)',
  '--scheme': 'dark',
  '--tag-purple': '#bf8dff',
  '--tag-purple-soft': 'rgba(191, 141, 255, 0.16)',
}

export const THEMES: ThemeDef[] = [
  {
    id: 'dark',
    label: '暗色毛玻璃',
    desc: 'macOS 深色模式：深灰底 + 半透明浮层',
    swatch: ['#141417', '#3a3a3d', '#0a84ff'],
    vars: DARK_VARS,
  },
  {
    id: 'light',
    label: '浅色毛玻璃',
    desc: 'macOS 浅色模式：雾白底 + 白色玻璃面板',
    swatch: ['#eef0f4', 'rgba(255,255,255,0.76)', '#007aff'],
    vars: {
      // 浅色层叠方向相反：深色用「白叠上去」，浅色用「白浮起来 + 黑描边」
      '--bg': '#eef0f4',
      '--bg-panel': 'rgba(255, 255, 255, 0.74)',
      '--bg-elevated': 'rgba(255, 255, 255, 0.92)',
      '--bg-sunken': 'rgba(20, 24, 32, 0.045)',
      '--bg-hover': 'rgba(20, 24, 32, 0.055)',
      '--bg-active': 'rgba(20, 24, 32, 0.09)',
      '--desktop': '#eef0f4',
      '--border': 'rgba(20, 24, 32, 0.1)',
      '--border-strong': 'rgba(20, 24, 32, 0.18)',
      '--hairline': 'rgba(20, 24, 32, 0.07)',
      '--text': 'rgba(20, 22, 28, 0.94)',
      '--text-muted': 'rgba(20, 22, 28, 0.62)',
      '--text-dim': 'rgba(20, 22, 28, 0.4)',
      // 浅色沿用 macOS 浅色模式的系统蓝 #007AFF（#0A84FF 在白底上偏浅）
      '--accent': '#007aff',
      '--accent-hover': '#0062cc',
      '--accent-soft': 'rgba(0, 122, 255, 0.12)',
      '--accent-line': 'rgba(0, 122, 255, 0.34)',
      '--on-accent': '#ffffff',
      '--up': '#d70015',
      '--down': '#1a8a3e',
      '--warn': '#b25000',
      '--info': '#0071a4',
      '--overlay': 'rgba(30, 34, 44, 0.28)',
      '--blur': 'blur(28px) saturate(190%)',
      '--shadow': '0 20px 44px rgba(30, 36, 50, 0.18), 0 2px 8px rgba(30, 36, 50, 0.1)',
      '--shadow-sm': '0 1px 2px rgba(30, 36, 50, 0.08)',
      '--sheen': 'rgba(255, 255, 255, 0.85)',
      '--heat-neutral': 'rgba(20, 24, 32, 0.05)',
      '--warn-soft': 'rgba(178, 80, 0, 0.1)',
      '--warn-line': 'rgba(178, 80, 0, 0.32)',
      '--scheme': 'light',
      '--tag-purple': '#7a3fd1',
      '--tag-purple-soft': 'rgba(122, 63, 209, 0.12)',
    },
  },
]

const DEFAULT_ID = 'dark'
const STORAGE_KEY = 'easytdx.theme'

/** 查表，未知 id 退回默认深色（防止手改 localStorage 写坏整站配色）。 */
export function themeById(id: string): ThemeDef {
  return THEMES.find((t) => t.id === id) ?? THEMES[0]
}

/** 从 localStorage 读回上次的主题；不可用 / 非法值都退回默认深色。 */
function loadStoredId(): string {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw && THEMES.some((t) => t.id === raw)) return raw
  } catch {
    // localStorage 不可用（隐私模式 / 沙箱 iframe），用默认值即可
  }
  return DEFAULT_ID
}

/** 当前主题 id（响应式；弹窗选中态与图表主题都由它驱动）。 */
export const themeId = ref(loadStoredId())
export const currentTheme = computed(() => themeById(themeId.value))

/** 当前是否浅色主题（给 ECharts 等需要布尔判断的地方）。 */
export const isLightTheme = computed(() => currentTheme.value.vars['--scheme'] === 'light')

/**
 * 把主题变量写到 <html> 的 inline style 上并打 data-theme 标记。
 *
 * 走 inline style 而非 `[data-theme=x]{…}` 选择器：inline 优先级最高，
 * 组件里的 `:root{}` / `@media` 规则无法意外盖掉已选主题；
 * data-theme 属性仍然打上——便于 e2e 选择器和浏览器 devtools 里一眼确认。
 */
export function applyTheme(id: string): ThemeDef {
  const def = themeById(id)
  const root = document.documentElement
  for (const [k, v] of Object.entries(def.vars)) root.style.setProperty(k, v)
  root.setAttribute('data-theme', def.id)
  // 通知浏览器原生控件（滚动条、表单默认色）跟随明暗
  root.style.setProperty('color-scheme', def.vars['--scheme'])
  themeId.value = def.id
  try {
    localStorage.setItem(STORAGE_KEY, def.id)
  } catch {
    // 持久化失败不影响本次会话内的切换
  }
  return def
}

/** 首帧前调用：按存储的主题铺好变量，避免深浅色闪一下。 */
export function initTheme(): ThemeDef {
  return applyTheme(loadStoredId())
}

/** 在明暗两套之间直接对切（顶栏一键切换用）。 */
export function toggleTheme(): ThemeDef {
  return applyTheme(isLightTheme.value ? 'dark' : 'light')
}

/** `#rrggbb` + 透明度 → `rgba(...)`，给 ECharts 这类不吃 CSS 变量的地方用。 */
export function withAlpha(hex: string, alpha: number): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim())
  if (!m) return hex
  const n = parseInt(m[1], 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

/**
 * 把主题变量解析成不透明色。
 *
 * 为什么需要：毛玻璃主题里 --bg-panel 是 rgba，ECharts 画在 canvas 上，
 * 拿半透明色当图表底色会透出后面的东西（且 tooltip 背景会发灰）。
 * 这里按给定底色做一次 alpha 合成，得到视觉上等价的不透明色。
 */
export function flattenColor(color: string, underHex: string): string {
  const a = parseColor(color)
  const u = parseColor(underHex)
  if (!a || !u) return color
  const mix = (x: number, y: number) => Math.round(x * a.alpha + y * (1 - a.alpha))
  return `rgb(${mix(a.r, u.r)}, ${mix(a.g, u.g)}, ${mix(a.b, u.b)})`
}

function parseColor(color: string): { r: number; g: number; b: number; alpha: number } | null {
  const c = color.trim()
  const hex = /^#([0-9a-f]{6})([0-9a-f]{2})?$/i.exec(c)
  if (hex) {
    const n = parseInt(hex[1], 16)
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255, alpha: hex[2] ? parseInt(hex[2], 16) / 255 : 1 }
  }
  const rgb = /^rgba?\(([^)]+)\)$/i.exec(c)
  if (rgb) {
    const parts = rgb[1].split(/[,\s/]+/).filter(Boolean).map(Number)
    if (parts.length >= 3) {
      return { r: parts[0], g: parts[1], b: parts[2], alpha: parts[3] ?? 1 }
    }
  }
  return null
}

/** 主题里的不透明等价色：给 canvas 类渲染（ECharts）当背景用。 */
export function solidVar(name: string, underHex = '#141417'): string {
  return flattenColor(currentTheme.value.vars[name] ?? '', underHex)
}

function toHex(r: number, g: number, b: number): string {
  return '#' + [r, g, b].map((x) => x.toString(16).padStart(2, '0')).join('')
}

/**
 * 把主题变量解析成后端校验要求的 6 位十六进制色（`^#[0-9a-fA-F]{6}$`）。
 *
 * 为什么需要：毛玻璃主题的 --border / --text 等是 rgba，而 /chart/kline-option
 * 接口对 axis_color 做严格六位 hex 校验，直接传 rgba 会被 422 拒掉。
 * 半透明色按 --desktop 摊平成不透明等价色，视觉上与页面里那条描边一致。
 */
export function themeHex(name: string, fallback = '#2a2e3a'): string {
  const raw = currentTheme.value.vars[name]
  if (!raw) return fallback
  const c = parseColor(raw)
  if (!c) return fallback
  if (c.alpha >= 1) return toHex(c.r, c.g, c.b)
  const u = parseColor(currentTheme.value.vars['--desktop'] ?? '#141417') ?? { r: 20, g: 20, b: 23, alpha: 1 }
  return toHex(
    Math.round(c.r * c.alpha + u.r * (1 - c.alpha)),
    Math.round(c.g * c.alpha + u.g * (1 - c.alpha)),
    Math.round(c.b * c.alpha + u.b * (1 - c.alpha)),
  )
}
