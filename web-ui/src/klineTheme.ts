// K 线图的统一视觉参数（参照雪球股票页的紧凑网格与悬浮明细）。
//
// 这里只放图表侧常量：颜色一律从当前主题的 CSS 变量读取，涨跌色保持
// A 股语义（红涨绿跌）。后端 /chart/kline-option 用同样的常量组装布局，
// 前端 StockKline / KlineChart 用它们覆盖主题和 tooltip，避免两端口径漂移。

import { currentTheme } from './theme'

/** 后端 layout 参数：与 src/easy_tdx/kline_option.py 保持一致。 */
export const KLINE_LAYOUT = {
  defaultBars: 120,
  maxBars: 1000,
  labelFontSize: 10,
  legendFontSize: 11,
  sliderHeight: 14,
  sliderBottom: 6,
  gridLeft: 56,
  gridRight: 16,
} as const

/** 当前主题下的 K 线文字/网格色（CSS 变量是渲染后的字面颜色，ECharts 可用）。 */
export function klineColors() {
  const vars = currentTheme.value.vars
  return {
    axis: vars['--border'] ?? '#2a2e3a',
    text: vars['--text'] ?? '#e6e8eb',
    muted: vars['--text-muted'] ?? '#8b919e',
    dim: vars['--text-dim'] ?? '#5c6370',
    panel: vars['--bg-panel'] ?? '#161922',
    elevated: vars['--bg-elevated'] ?? '#1a1d26',
    up: vars['--up'] ?? '#ef4146',
    down: vars['--down'] ?? '#18a058',
    warning: vars['--warn'] ?? '#f0a020',
  }
}

/** 安全读取主题变量，避免主题表缺项时出现 undefined class。 */
export function themeVar(name: string, fallback: string): string {
  return currentTheme.value.vars[name] ?? fallback
}
