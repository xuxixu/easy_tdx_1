<script setup lang="ts">
// 根组件：侧边栏终端外壳 + 路由出口。
// 视觉：macOS 毛玻璃窗口——左侧栏与顶栏是半透明玻璃，内容区是「桌面」。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { fetchMeta } from './api'
import MarketTopbar from './components/MarketTopbar.vue'
import { useMarketStore } from './stores/market'
import { useQuoteStore } from './stores/quotes'
import { marketLabel } from './market'

const quoteStore = useQuoteStore()
const marketStore = useMarketStore()
const route = useRoute()

// 涨停生态暂只支持 A 股（涨跌停制度/连板统计无港美股来源），
// 港美股模式下显示降级提示而不是空白页。
const ASHARE_ONLY_ROUTES = new Set(['limitup'])
const showAshareNotice = computed(
  () =>
    !marketStore.isAShareMode &&
    typeof route.name === 'string' &&
    ASHARE_ONLY_ROUTES.has(route.name),
)

// 平板/手机端侧栏改为抽屉：默认隐藏，顶栏菜单按钮打开。
const menuOpen = ref(false)
function closeMenu() {
  menuOpen.value = false
}
watch(() => route.fullPath, closeMenu)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && menuOpen.value) closeMenu()
}

// 应用版本号（GET /meta），品牌区展示；取不到（旧后端/源码未装包）则不显示
const appVersion = ref('')
onMounted(async () => {
  quoteStore.connect()
  appVersion.value = (await fetchMeta()).version
  window.addEventListener('keydown', onKeydown)
})
// 卸载时关闭全局 SSE：否则 App 被卸载（HMR / 微前端 / app.unmount）时
// EventSource 与内部重连定时器都不回收，永久占一条连接。
onBeforeUnmount(() => {
  quoteStore.close()
  window.removeEventListener('keydown', onKeydown)
})

const sseLabel: Record<string, string> = {
  connecting: '连接中',
  open: '实时',
  retrying: '重连中',
  closed: '离线',
}
</script>

<template>
  <div class="app">
    <MarketTopbar :menu-open="menuOpen" @toggle-menu="menuOpen = !menuOpen" />
    <div class="app-row">
      <div v-if="menuOpen" class="sidebar-mask" @click="closeMenu" />
      <aside id="app-sidebar" class="sidebar" :class="{ open: menuOpen }">
        <div class="brand">
          <span class="brand-name">easy-tdx</span>
          <span class="brand-sub">行情终端</span>
          <span v-if="appVersion" class="brand-ver">v{{ appVersion }}</span>
        </div>
        <nav class="side-nav" aria-label="主导航" @click="closeMenu">
          <div class="nav-group">行情</div>
          <RouterLink to="/" exact-active-class="active">市场看板</RouterLink>
          <RouterLink to="/industries" active-class="active">行业总览</RouterLink>
          <RouterLink to="/concepts" active-class="active">概念总览</RouterLink>
          <RouterLink to="/hotspots" active-class="active">热点滚动</RouterLink>
          <RouterLink to="/calendar" active-class="active">大盘日历</RouterLink>
          <RouterLink
            v-if="marketStore.isAShareMode"
            to="/limitup"
            active-class="active"
          >涨停生态</RouterLink>
          <span v-else class="nav-disabled" title="涨停生态暂只支持沪/深/北（港美股无涨跌停制度）">涨停生态</span>
          <RouterLink to="/sentiment" active-class="active">市场情绪</RouterLink>
          <RouterLink to="/watchlist" active-class="active">自选行情</RouterLink>
          <RouterLink to="/ccpm" active-class="active">期货持仓排名</RouterLink>
          <RouterLink to="/us-options" active-class="active">美股期权</RouterLink>
          <RouterLink to="/us-radar" active-class="active">美股观测雷达</RouterLink>
          <div class="nav-group">分析</div>
          <RouterLink to="/backtest" active-class="active">单标的回测</RouterLink>
          <RouterLink to="/portfolio" active-class="active">组合回测</RouterLink>
          <RouterLink to="/optimize" active-class="active">参数寻优</RouterLink>
          <RouterLink to="/compare" active-class="active">结果对比</RouterLink>
          <RouterLink to="/strategies" active-class="active">策略库</RouterLink>
          <RouterLink to="/strategy-types" active-class="active">策略类型</RouterLink>
          <RouterLink to="/signals" active-class="active">信号雷达</RouterLink>
          <RouterLink to="/ai-history" active-class="active">AI 解读历史</RouterLink>
          <div class="nav-group">系统</div>
          <RouterLink to="/settings" active-class="active">服务器设置</RouterLink>
          <RouterLink to="/index-settings" active-class="active">指数设置</RouterLink>
          <RouterLink to="/indicator-settings" active-class="active">技术指标</RouterLink>
          <RouterLink to="/custom-indicators" active-class="active">自定义指标</RouterLink>
          <RouterLink to="/push" active-class="active">推送设置</RouterLink>
          <RouterLink to="/llm" active-class="active">AI 设置</RouterLink>
        </nav>
        <div class="side-footer">
          <span class="dot" :class="quoteStore.status"></span>
          <span class="sse-label">{{ sseLabel[quoteStore.status] ?? '离线' }}</span>
          <span v-if="quoteStore.lastTs" class="sse-ts">{{ quoteStore.lastTs.slice(11, 19) }}</span>
          <span v-if="quoteStore.quoteCount" class="sse-n">×{{ quoteStore.quoteCount }}</span>
        </div>
      </aside>
      <main class="app-main">
        <div v-if="showAshareNotice" class="ashare-notice">
          「{{ route.meta?.label ?? '本页' }}」暂只支持 A 股数据（板块 / 涨跌停 /
          情绪采样无港美股来源）。当前为{{ marketLabel(marketStore.market) }}模式：
          可用「市场看板」（指数K线+榜单）、「自选行情」、「单标的回测」。
        </div>
        <RouterView />
      </main>
    </div>
    <!-- 全局风险提示：所有页面常驻（行情/回测/个股相关内容均在此覆盖范围） -->
    <footer class="global-disclaimer">
      本工具输出（行情数据 / 指标 / 回测 / 选股扫描 / AI 解读）仅供量化研究与学习，
      不构成任何投资建议或个股推荐；历史表现不代表未来，股市有风险，据此操作风险自负。
    </footer>
  </div>
</template>

<style scoped>
.app {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  /* 内容区就是「桌面」：玻璃浮在它上面 */
  background: var(--desktop);
}
.app-row {
  flex: 1;
  display: flex;
  min-height: 0;
  min-width: 0;
}
.global-disclaimer {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 26px;
  padding: 3px 16px;
  background: color-mix(in srgb, var(--bg-panel) 62%, transparent);
  border-top: 1px solid var(--hairline);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  font-size: var(--fs-xs);
  line-height: 1.4;
  color: var(--text-dim);
  text-align: center;
}

/* 侧栏：三层里最暗的一层（macOS 侧边栏压暗 + 玻璃） */
.sidebar {
  width: 204px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: color-mix(in srgb, var(--bg-panel) 76%, var(--desktop));
  border-right: 1px solid var(--hairline);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
}
.brand {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
  padding: 18px 16px 12px;
}
/* 品牌字用衬线：这是全站唯一的衬线位，别处保持 sans */
.brand-name {
  font-family: var(--font-serif);
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--text);
}
.brand-sub {
  font-size: var(--fs-xs);
  color: var(--text-dim);
}
.brand-ver {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: var(--fs-2xs);
  font-variant-numeric: tabular-nums;
  background: var(--bg-hover);
  border: 1px solid var(--border);
  color: var(--text-muted);
}
.side-nav {
  flex: 1;
  overflow-y: auto;
  padding: 0 10px 16px;
}
.nav-group {
  padding: 14px 8px 5px;
  font-size: var(--fs-2xs);
  font-weight: 590;
  color: var(--text-dim);
  letter-spacing: 0.06em;
}
.nav-group:first-child {
  padding-top: 8px;
}
.nav-group:not(:first-child) {
  margin-top: 4px;
  border-top: 1px solid var(--hairline);
}
.side-nav a {
  display: flex;
  align-items: center;
  height: 28px;
  padding: 0 9px;
  border-radius: var(--radius-xs);
  color: var(--text-muted);
  text-decoration: none;
  font-size: 12.5px;
  transition:
    background-color 0.2s var(--ease),
    color 0.2s var(--ease);
}
.side-nav a:hover {
  color: var(--text);
  background: var(--bg-hover);
  text-decoration: none;
}
/* 选中项：macOS 侧栏的实心强调块 */
.side-nav a.active {
  color: var(--on-accent);
  background: var(--accent);
  font-weight: 590;
  box-shadow: 0 1px 3px color-mix(in srgb, var(--accent) 30%, transparent);
}
.nav-disabled {
  display: flex;
  align-items: center;
  height: 28px;
  padding: 0 9px;
  border-radius: var(--radius-xs);
  font-size: 12.5px;
  color: var(--text-dim);
  opacity: 0.42;
  cursor: not-allowed;
}
.side-footer {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 14px;
  border-top: 1px solid var(--hairline);
  font-size: var(--fs-xs);
  color: var(--text-dim);
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-dim);
}
.dot.open {
  background: var(--down);
}
.dot.connecting,
.dot.retrying {
  background: var(--warn);
}
/* 退避重连中用呼吸动画区分「连接中」；纯功能性提示，不抢内容注意力 */
.dot.retrying {
  animation: sse-pulse 1.4s ease-in-out infinite;
}
@keyframes sse-pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.3;
  }
}
.sse-ts {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}
.sse-n {
  color: var(--text-dim);
  font-variant-numeric: tabular-nums;
}
.app-main {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.app-main > :last-child {
  flex: 1;
  min-height: 0;
}
.ashare-notice {
  flex-shrink: 0;
  margin: 12px 20px 0;
  padding: 8px 12px;
  font-size: var(--fs-sm);
  color: var(--warn);
  background: var(--warn-soft);
  border: 1px solid var(--warn-line);
  border-radius: var(--radius-sm);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
}
.sidebar-mask {
  position: fixed;
  inset: 48px 0 0;
  z-index: 1190;
  background: var(--overlay);
}

/* 平板及以下：侧栏变抽屉，从左侧滑出，顶栏菜单按钮控制 */
@media (max-width: 1024px) {
  .sidebar {
    position: fixed;
    top: 48px;
    bottom: 0;
    left: 0;
    z-index: 1200;
    width: 252px;
    transform: translateX(-100%);
    transition: transform 0.24s var(--ease);
    box-shadow: var(--shadow);
  }
  .sidebar.open {
    transform: translateX(0);
  }
  .brand {
    padding: 16px 14px 10px;
  }
  .side-nav a,
  .nav-disabled {
    height: 30px;
    font-size: var(--fs-base);
  }
  .ashare-notice {
    margin: 10px 16px 0;
  }
}

@media (max-width: 760px) {
  .global-disclaimer {
    min-height: 0;
    padding: 4px 10px;
    font-size: var(--fs-2xs);
  }
  .brand-sub,
  .brand-ver {
    display: none;
  }
  .sidebar {
    width: min(280px, 86vw);
  }
}
</style>
