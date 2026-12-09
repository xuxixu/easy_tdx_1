<script setup lang="ts">
// 全局顶栏：市场切换 + 交易时段 + 手动刷新 + 主题 / 全局异常入口。
//
// 为什么是"全局"而不是放进各页面的 toolbar：
// 现有布局是「左导航 + 右内容」，没有任何全局横条，市场切换器无处安放；
// 而市场是一个正交于页面的概念——用户可能想从「自选行情」直接跳到「单标的回测」
// 且保持美股，塞进单个页面的 toolbar 就断了。
//
// 各页面自己的 session-bar / toolbar 保持原样（它们管的是本页数据的刷新节奏，
// 语义不同），全局顶栏只管"当前在看哪个市场"。
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { fetchMarketSession } from '../api'
import AppIcon from './AppIcon.vue'
import ErrorLogModal from './ErrorLogModal.vue'
import ThemeModal from './ThemeModal.vue'
import { errorUnread, errors } from '../errors'
import { currentTheme, isLightTheme, toggleTheme } from '../theme'
import {
  A_SHARE_MARKETS,
  currencyLabel,
  isAShare,
  marketLabel,
  US_SESSION_LABELS,
  usSession,
} from '../market'
import type { Market } from '../market'
import { useMarketStore } from '../stores/market'

defineProps<{ menuOpen?: boolean }>()
const emit = defineEmits<{ 'toggle-menu': [] }>()

const marketStore = useMarketStore()

/** 顶栏展示三个区：A股 / 港股 / 美股（沪深北统一为 A 股）。 */
const REGIONS = [
  { key: 'A', label: 'A股', markets: [...A_SHARE_MARKETS] },
  { key: 'HK', label: '港股', markets: ['HK'] },
  { key: 'US', label: '美股', markets: ['US'] },
] as const

function pickRegion(key: 'A' | 'HK' | 'US') {
  if (key === 'A') {
    // 回到上次的 A 股市场（默认沪市）
    const last = (['SH', 'SZ', 'BJ'] as Market[]).includes(marketStore.market)
      ? marketStore.market
      : (localStorage.getItem('easytdx.lastAshare') as Market | null)
    marketStore.setMarket(last && ['SH', 'SZ', 'BJ'].includes(last) ? last : 'SH')
    return
  }
  // 港美股依赖扩展栈；栈不可用时按钮已禁用，这里再挡一道防止脚本直调
  if (!marketStore.exAvailable) return
  marketStore.setMarket(key)
}

// ── 交易时段（按市场用各自时区）──────────────────────────────────────────────
// A股 09:15-11:30 / 13:00-15:05；港股 09:30-12:00 / 13:00-16:00；
// 美股四态见 usSession（盘前/盘中/盘后/夜盘）。
const SESSIONS: Record<Exclude<Market, 'US'>, { tz: string; windows: [number, number][] }> = {
  SH: { tz: 'Asia/Shanghai', windows: [[555, 690], [780, 905]] },
  SZ: { tz: 'Asia/Shanghai', windows: [[555, 690], [780, 905]] },
  BJ: { tz: 'Asia/Shanghai', windows: [[555, 690], [780, 905]] },
  HK: { tz: 'Asia/Hong_Kong', windows: [[570, 720], [780, 960]] },
}

const inSession = ref(false)
const usSessionLabel = ref('')

function refreshSession() {
  const m = marketStore.market
  if (m === 'US') {
    const s = usSession()
    usSessionLabel.value = US_SESSION_LABELS[s]
    inSession.value = s === 'open'
    return
  }
  usSessionLabel.value = ''
  const cfg = SESSIONS[m as Exclude<Market, 'US'>]
  const now = new Date().toLocaleString('en-US', { timeZone: cfg.tz })
  const d = new Date(now)
  const day = d.getDay()
  if (day === 0 || day === 6) {
    inSession.value = false
    return
  }
  const mins = d.getHours() * 60 + d.getMinutes()
  inSession.value = cfg.windows.some(([a, b]) => mins >= a && mins <= b)
}

const sessionLabel = computed(() => {
  if (marketStore.market === 'US') return usSessionLabel.value || '夜盘'
  return inSession.value ? '交易中' : '休市'
})

/** 市场说明文案：股票数 + 计价货币。 */
const marketMeta = computed(() => {
  const n = marketStore.symbolCount
  const cur = currencyLabel(marketStore.market)
  if (!n) return cur
  return `${n.toLocaleString()} 只 · ${cur}`
})

let sessionTimer = 0
onMounted(async () => {
  refreshSession()
  sessionTimer = window.setInterval(refreshSession, 60_000)
  await marketStore.loadMeta()
  // 元信息到位后可能改变可用性（扩展栈是否连上），再刷一次时段标签
  refreshSession()
  void fetchMarketSession().catch(() => undefined)
})

onUnmounted(() => {
  window.clearInterval(sessionTimer)
})

// ── 主题 / 全局异常入口 ─────────────────────────────────────────────────────
// 挂在「休市 · 交易中」这一组右侧：它们是「当前终端会话」层面的开关
// （配色、页面级故障），既不属于某个市场，也不属于某一页，放这里全局可见。
const themeOpen = ref(false)
const errOpen = ref(false)
</script>

<template>
  <header class="topbar">
    <button
      class="menu-btn"
      :aria-label="menuOpen ? '关闭导航' : '打开导航'"
      :aria-expanded="menuOpen"
      aria-controls="app-sidebar"
      @click="emit('toggle-menu')"
    >
      <AppIcon :name="menuOpen ? 'close' : 'menu'" :size="18" />
    </button>

    <nav class="seg" aria-label="市场切换">
      <button
        v-for="r in REGIONS"
        :key="r.key"
        class="seg-btn"
        :class="{
          active:
            r.key === 'A' ? isAShare(marketStore.market) : marketStore.market === r.key,
        }"
        :disabled="r.key !== 'A' && !marketStore.exAvailable"
        :title="
          r.key !== 'A' && !marketStore.exAvailable
            ? `${r.label}行情不可用：扩展市场协议栈（端口 7727）未连接`
            : r.key === 'A'
              ? `A股（当前${marketLabel(marketStore.market)}）`
              : r.label
        "
        @click="pickRegion(r.key)"
      >
        {{ r.label }}
      </button>
    </nav>

    <div class="topbar-right">
      <span class="market-meta">{{ marketMeta }}</span>
      <span class="sep" />
      <span class="dot" :class="{ live: inSession }" />
      <span class="session">{{ sessionLabel }}</span>
      <span class="sep" />
      <button
        class="tool"
        :class="{ on: isLightTheme }"
        :title="`明暗切换：当前${currentTheme.label}`"
        :aria-label="isLightTheme ? '切换到深色主题' : '切换到浅色主题'"
        @click="toggleTheme()"
      >
        <AppIcon :name="isLightTheme ? 'sun' : 'moon'" :size="17" />
      </button>
      <button
        class="tool"
        :title="`主题：${currentTheme.label}（更多配色）`"
        aria-label="打开主题设置"
        @click="themeOpen = true"
      >
        <AppIcon name="palette" :size="17" />
      </button>
      <button
        class="tool"
        :class="{ hot: errorUnread > 0 }"
        :title="
          errors.length
            ? `全局异常：${errors.length} 条记录${errorUnread ? `，${errorUnread} 条未读` : ''}（点击查看/复制/清空）`
            : '全局异常：暂无记录（点击查看）'
        "
        aria-label="查看全局异常"
        @click="errOpen = true"
      >
        <AppIcon name="bug" :size="17" />
        <span v-if="errorUnread" class="badge">{{ errorUnread > 99 ? '99+' : errorUnread }}</span>
      </button>
    </div>

    <ThemeModal v-if="themeOpen" @close="themeOpen = false" />
    <ErrorLogModal v-if="errOpen" @close="errOpen = false" />
  </header>
</template>

<style scoped>
.topbar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 16px;
  height: 48px;
  padding: 0 16px;
  background: color-mix(in srgb, var(--bg-panel) 72%, transparent);
  border-bottom: 1px solid var(--hairline);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  /* 压在页面级弹窗（z-index 1000）之上：顶栏是会话级工具，个股/板块等
     弹窗打开期间仍需可达——否则遮罩会把主题 / 异常入口一起盖掉。
     层级规范见 style.css 顶部注释。 */
  position: relative;
  z-index: 1100;
}
/* 玻璃顶边高光：1px，不铺渐变 */
.topbar::after {
  content: '';
  position: absolute;
  inset: 0 0 auto;
  height: 1px;
  background: var(--sheen);
  pointer-events: none;
}
.menu-btn {
  display: none;
  width: 30px;
  height: 30px;
  padding: 0;
  border-color: transparent;
  background: transparent;
  color: var(--text-muted);
  flex-shrink: 0;
}
.menu-btn:hover {
  color: var(--text);
  background: var(--bg-hover);
}
/* 市场切换：macOS 分段控件，贴着顶栏居中留白 */
.seg {
  display: flex;
  align-self: center;
  gap: 2px;
  padding: 2px;
  border-radius: var(--radius-sm);
  background: var(--bg-sunken);
  border: 1px solid var(--border);
}
.seg-btn {
  position: relative;
  height: 26px;
  padding: 0 14px;
  border: 1px solid transparent;
  border-radius: var(--radius-xs);
  background: transparent;
  color: var(--text-muted);
  font-size: 12.5px;
  font-weight: 510;
  cursor: pointer;
  box-shadow: none;
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  transition:
    background-color 0.2s var(--ease),
    color 0.2s var(--ease),
    border-color 0.2s var(--ease);
}
.seg-btn:hover:not(:disabled):not(.active) {
  color: var(--text);
  background: var(--bg-hover);
}
.seg-btn.active {
  color: var(--text);
  font-weight: 590;
  background: var(--bg-elevated);
  border-color: var(--border);
  box-shadow: var(--shadow-sm);
}
.seg-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.topbar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: var(--fs-xs);
  color: var(--text-dim);
}
.market-meta {
  font-variant-numeric: tabular-nums;
}
.sep {
  width: 1px;
  height: 12px;
  background: var(--border);
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-dim);
}
.dot.live {
  background: var(--down);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--down) 18%, transparent);
}
.session {
  min-width: 30px;
  color: var(--text-muted);
}
.tool {
  position: relative;
  width: 28px;
  height: 28px;
  padding: 0;
  border-color: transparent;
  background: transparent;
  color: var(--text-muted);
}
.tool:hover {
  background: var(--bg-hover);
  color: var(--text);
}
.tool.hot {
  color: var(--up);
  background: color-mix(in srgb, var(--up) 12%, transparent);
}
.badge {
  position: absolute;
  top: -4px;
  right: -5px;
  min-width: 15px;
  padding: 0 4px;
  font-size: 9px;
  line-height: 15px;
  text-align: center;
  color: #fff;
  background: var(--up);
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 1024px) {
  .topbar {
    padding: 0 12px;
    gap: 10px;
  }
  .menu-btn {
    display: inline-flex;
  }
}

@media (max-width: 760px) {
  .topbar {
    gap: 6px;
    padding: 0 10px;
  }
  .market-meta,
  .sep {
    display: none;
  }
  .topbar-right {
    gap: 4px;
  }
  .seg-btn {
    padding: 0 10px;
  }
}

@media (max-width: 480px) {
  .session {
    display: none;
  }
  .seg-btn {
    padding: 0 8px;
    font-size: var(--fs-sm);
  }
}
</style>

