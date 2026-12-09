<script setup lang="ts">
// 板块详情弹窗（行业/概念板块指数）：左 分时/日K（含技术指标），
// 右 成分股涨跌榜（点击行打开个股弹窗，快速定位人气股）。
// 板块代码 881xxx/885xxx（沪市板块指数），分时与日K走与个股相同的
// /minute、/bars 接口（协议天然支持板块）。

import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import {
  addWatchItem,
  fetchBars,
  fetchBoardMembers,
  fetchMinute,
  fetchWatchlist,
  formatError,
  marketToken,
  removeWatchItem,
} from '../api'
import { dirClass, fmt2, fmtPctSigned } from '../format'
import { createSeqGuard } from '../utils/asyncGuard'
import { loadIndicatorParams, saveIndicatorParams, subscribeIndicatorParams, type IndicatorParams } from '../indicatorParams'
import { useQuoteStore } from '../stores/quotes'
import type { Bar, MinutePoint, RankRow } from '../types'
import IndicatorChips from './IndicatorChips.vue'
import IntradayChart from './IntradayChart.vue'
import LoadingState from './LoadingState.vue'
import StockKline from './StockKline.vue'
import StockDialog from './StockDialog.vue'

const props = defineProps<{
  code: string // 881106 / 885418 ... 或 HK0285 / US0467
  name: string
}>()

const emit = defineEmits<{ close: []; 'watchlist-changed': [] }>()

/** 板块归属市场：HK/US 开头走扩展栈，其余为 A 股（SH）。 */
const boardMarket = computed(() => {
  const c = props.code.trim().toUpperCase()
  if (c.startsWith('HK')) return 'HK'
  if (c.startsWith('US')) return 'US'
  return 'SH'
})
/** 传给行情接口的代码（HK/US 前缀已含在 market 里，code 保持原样）。 */
const boardCode = computed(() => props.code.trim().toUpperCase())

const quoteStore = useQuoteStore()
const quote = computed(() => quoteStore.getQuote(`${boardMarket.value}${boardCode.value}`))

const changePct = computed(() => {
  const q = quote.value
  if (!q?.price || !q.pre_close) return null
  return (q.price / q.pre_close - 1) * 100
})

const tab = ref<'minute' | 'daily'>('minute')
// 主图叠加由 indParams.overlays 统一驱动（见 toggleOverlay）。
const subPane = ref<string>('macd')

// ── 指标参数（全局共用，技术指标设置页写入后这里同步） ────────────────
const indParams = ref<IndicatorParams>(loadIndicatorParams())
const unsubscribeInd = subscribeIndicatorParams((p) => {
  indParams.value = { ...p }
  subPane.value = p.subPane
})
onUnmounted(unsubscribeInd)

/** 主图叠加多选（写回全局指标配置，与个股弹窗同一套）。 */
function toggleOverlay(v: string) {
  const cur = indParams.value.overlays ?? []
  const next = cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v]
  indParams.value.overlays = next
  indParams.value.overlay = next[0] ?? 'ma'
  saveIndicatorParams(indParams.value)
}

/** 副图切换：写回全局配置（与技术指标页/各 K 线图共用）。 */
function setSubPane(v: string) {
  subPane.value = v
  indParams.value.subPane = v
  saveIndicatorParams(indParams.value)
}

const minutePoints = ref<MinutePoint[]>([])
const dailyBars = ref<Bar[]>([])
const minuteError = ref('')
const dailyError = ref('')
const loading = ref(false)

// 请求序号守卫：快速切换板块时，旧板块的响应可能晚于新板块返回并覆盖结果。
const chartGuard = createSeqGuard()

async function loadMinute(my?: number) {
  const seq = my ?? chartGuard.next()
  minuteError.value = ''
  try {
    const pts = await fetchMinute(boardMarket.value, boardCode.value)
    if (chartGuard.stale(seq)) return
    minutePoints.value = pts
  } catch (e) {
    if (chartGuard.stale(seq)) return
    minutePoints.value = []
    minuteError.value = formatError(e)
  }
}

async function loadDaily(my?: number) {
  const seq = my ?? chartGuard.next()
  dailyError.value = ''
  try {
    // 日K只展示最近 250 根：取近 2 年（/bars 单页 800 根即可覆盖，避免全历史分页）；
    // 长期停牌取不到再退回全历史。
    const since = new Date(Date.now() - 2 * 365 * 86400_000).toISOString().slice(0, 10)
    let bars = await fetchBars(boardMarket.value, boardCode.value, 'DAY', since, undefined)
    if (chartGuard.stale(seq)) return
    if (bars.length === 0) {
      bars = await fetchBars(boardMarket.value, boardCode.value, 'DAY', undefined, undefined)
      if (chartGuard.stale(seq)) return
    }
    if (bars.length === 0) throw new Error('该板块无日K数据')
    dailyBars.value = bars
  } catch (e) {
    if (chartGuard.stale(seq)) return
    dailyBars.value = []
    dailyError.value = formatError(e)
  }
}

async function loadCharts() {
  // 序号必须下传给 loadMinute/loadDaily：它们内部各自直接写响应式状态，
  // 若只在本函数的 await 之后比对，早已写入的数据撤不回来（旧实现即此问题）。
  const my = chartGuard.next()
  loading.value = true
  try {
    await Promise.all([loadMinute(my), loadDaily(my)])
  } finally {
    if (!chartGuard.stale(my)) loading.value = false
  }
}

onMounted(loadCharts)
watch(() => props.code, loadCharts)

// ── 自选 ────────────────────────────────────────────────────────────────────

const inWatchlist = ref(false)
const watchBusy = ref(false)

async function refreshWatchState() {
  try {
    const resp = await fetchWatchlist()
    inWatchlist.value = resp.items.some(
      (i) => i.symbol === `${boardMarket.value}${boardCode.value}`,
    )
  } catch {
    inWatchlist.value = false
  }
}
onMounted(refreshWatchState)
watch(() => props.code, refreshWatchState)

async function toggleWatch() {
  watchBusy.value = true
  try {
    if (inWatchlist.value) {
      await removeWatchItem(boardMarket.value, boardCode.value)
      inWatchlist.value = false
    } else {
      await addWatchItem(boardMarket.value, boardCode.value, props.name)
      inWatchlist.value = true
    }
    emit('watchlist-changed')
  } catch (e) {
    alert(formatError(e))
  } finally {
    watchBusy.value = false
  }
}

const preClose = computed(() => quote.value?.pre_close ?? null)

// ── 成分股涨跌榜 ────────────────────────────────────────────────────────────

const members = ref<RankRow[]>([])
const memberOrder = ref<'DESC' | 'ASC'>('DESC')
const membersError = ref('')
const membersLoading = ref(false)

// 全量拉取成分股（此前写死 120，大板块如 CPO 205 只/半导体 185 只被截断）。
// 后端单页 80 自动翻页，1000 覆盖最大概念板块，拉满后按成员清单自然终止。
const MEMBER_FETCH_COUNT = 1000

/** 请求序号守卫：升/降序快速连点、或 props.code 切换时，旧响应直接丢弃。 */
const memberGuard = createSeqGuard()

async function loadMembers() {
  const my = memberGuard.next()
  membersLoading.value = true
  membersError.value = ''
  try {
    const rows = await fetchBoardMembers(props.code, MEMBER_FETCH_COUNT, memberOrder.value)
    // 响应已过期（顺序已再切换 / 板块已切换）：不得覆盖新请求的结果
    if (memberGuard.stale(my)) return
    members.value = rows
  } catch (e) {
    if (memberGuard.stale(my)) return
    members.value = []
    membersError.value = formatError(e)
  } finally {
    if (!memberGuard.stale(my)) membersLoading.value = false
  }
}

function toggleMemberOrder() {
  // 请求在飞时忽略连点：全量成分股是重请求，重复触发只会互相取消
  if (membersLoading.value) return
  memberOrder.value = memberOrder.value === 'DESC' ? 'ASC' : 'DESC'
  loadMembers()
}

onMounted(loadMembers)
watch(() => props.code, loadMembers)

/** 成分股行点击 → 叠开个股弹窗。 */
const stockDlg = ref<{ market: string; code: string; name: string } | null>(null)

/** 成分股行点击 → 叠开个股弹窗（market 归一：31/74 等 int 转 HK/US）。 */
function openMember(r: RankRow) {
  const mkt = marketToken(String(r.market ?? ''))
  stockDlg.value = {
    // 归一失败（如成员缺 market 列）时回落到板块所属市场，
    // 绝不默认 SZ（外盘成员误标 SZ 就是"A股代码应为6位数字"报错的来源）
    market: mkt === 'HK' || mkt === 'US' || mkt === 'SH' || mkt === 'SZ' || mkt === 'BJ'
      ? mkt
      : boardMarket.value,
    code: String(r.code ?? ''),
    name: String(r.name ?? ''),
  }
}
</script>

<template>
  <teleport to="body">
    <div class="dlg-mask" @click.self="emit('close')">
      <div class="dlg" :key="code">
        <div class="dlg-head">
          <div class="head-left">
            <span class="board-name">{{ name }}</span>
            <span class="board-code mono">{{ boardMarket }}{{ boardCode }} · 板块指数</span>
          </div>
          <div class="head-quote">
            <span v-if="quote" class="price mono" :class="dirClass(changePct)">{{ fmt2(quote.price) }}</span>
            <span v-if="changePct !== null" class="chg mono" :class="dirClass(changePct)">
              {{ fmtPctSigned(changePct) }}
            </span>
            <button
              class="watch-btn"
              :class="{ watched: inWatchlist }"
              :disabled="watchBusy"
              @click="toggleWatch"
            >
              {{ inWatchlist ? '★ 移除自选' : '☆ 加入自选' }}
            </button>
            <button class="close-btn" @click="emit('close')">✕</button>
          </div>
        </div>

        <div class="dlg-body">
          <!-- 左：分时 / 日K -->
          <div class="chart-area">
            <div class="tabs">
              <button :class="{ active: tab === 'minute' }" @click="tab = 'minute'">分时</button>
              <button :class="{ active: tab === 'daily' }" @click="tab = 'daily'">日K</button>
              <template v-if="tab === 'daily'">
                <IndicatorChips
                  :overlays="indParams.overlays ?? []"
                  :sub="subPane"
                  @toggle-overlay="toggleOverlay"
                  @select-sub="setSubPane"
                />
              </template>
            </div>
            <LoadingState v-if="loading" label="行情加载中…" :lines="4" />
            <template v-else>
              <template v-if="tab === 'minute'">
                <div v-if="minuteError" class="chart-msg error">分时：{{ minuteError }}</div>
                <IntradayChart v-else :points="minutePoints" :pre-close="preClose" />
              </template>
              <template v-else>
                <div v-if="dailyError" class="chart-msg error">日K：{{ dailyError }}</div>
                <StockKline
                  v-else
                  :bars="dailyBars"
                  :overlays="indParams.overlays ?? []"
                  :sub-pane="subPane"
                  :params="indParams"
                />
              </template>
            </template>
          </div>

          <!-- 右：成分股涨跌榜 -->
          <div class="members-panel">
            <div class="members-head">
              <h3>成分股 <span class="dim members-count">（{{ members.length }}）</span></h3>
              <button class="order-btn" @click="toggleMemberOrder">
                {{ memberOrder === 'DESC' ? '↓ 涨幅降序' : '↑ 涨幅升序' }}
              </button>
            </div>
            <div v-if="membersError" class="chart-msg error">{{ membersError }}</div>
            <LoadingState v-else-if="membersLoading" label="成分股加载中…" compact :lines="3" />
            <div v-else class="members-list">
              <div
                v-for="(r, i) in members"
                :key="i"
                class="member-row"
                @click="openMember(r)"
              >
                <span class="m-idx">{{ i + 1 }}</span>
                <span class="m-name">{{ r.name }}</span>
                <span class="m-code mono dim">{{ r.code }}</span>
                <span class="m-price mono">{{ fmt2(r.price) }}</span>
                <span class="m-pct mono" :class="dirClass(r.change_pct)">
                  {{ fmtPctSigned(r.change_pct) }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <StockDialog
      v-if="stockDlg"
      :market="stockDlg.market"
      :code="stockDlg.code"
      :name="stockDlg.name"
      @close="stockDlg = null"
      @watchlist-changed="emit('watchlist-changed')"
    />
  </teleport>
</template>

<style scoped>
.dlg-mask {
  position: fixed;
  inset: 0;
  background: var(--overlay);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}
.dlg {
  width: min(1280px, 96vw);
  max-height: 94vh;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  box-shadow: var(--shadow);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  position: relative;
}
.dlg-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border);
}
.head-left {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.board-name {
  font-size: 16px;
  font-weight: 700;
}
.board-code {
  font-size: 12px;
  color: var(--text-dim);
}
.head-quote {
  display: flex;
  align-items: baseline;
  gap: 12px;
}
.price {
  font-size: 20px;
  font-weight: 700;
}
.chg {
  font-size: 13px;
}
.watch-btn {
  font-size: 12px;
  padding: 4px 10px;
  margin-left: 10px;
  align-self: center;
}
.watch-btn.watched {
  border-color: var(--warn);
  color: var(--warn);
}
.close-btn {
  padding: 2px 8px;
  font-size: 12px;
  align-self: center;
}
.dlg-body {
  display: flex;
  overflow: hidden;
}
.chart-area {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  overflow: auto;
}
.members-panel {
  width: 330px;
  flex-shrink: 0;
  border-left: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.members-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 12px 6px;
}
.members-head h3 {
  font-size: 13px;
  font-weight: 600;
}
.members-count {
  font-weight: 400;
  font-size: 11px;
}
.order-btn {
  font-size: 11px;
  padding: 2px 8px;
}
.members-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 8px 10px;
}
.member-row {
  display: grid;
  grid-template-columns: 20px 1fr 66px 58px 62px;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  font-size: 12px;
  border-radius: var(--radius-xs);
  cursor: pointer;
}
.member-row:hover {
  background: var(--bg-elevated);
}
.m-idx {
  color: var(--text-dim);
  font-size: 10.5px;
}
.m-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.m-code {
  font-size: 10.5px;
}
.m-price {
  text-align: right;
}
.m-pct {
  text-align: right;
  font-weight: 600;
}
.dim {
  color: var(--text-dim);
}
.tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 6px;
  align-items: center;
  flex-wrap: wrap;
}
.tabs button.active {
  border-color: var(--accent);
  color: var(--accent);
}
.ind-group {
  display: inline-flex;
  gap: 4px;
  margin-left: 12px;
}
.chip {
  padding: 2px 8px;
  font-size: 11px;
}
.chip.on {
  border-color: var(--accent);
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
}
.chart-msg {
  padding: 40px 0;
  text-align: center;
  color: var(--text-dim);
}
.chart-msg.error {
  color: var(--up);
}

@media (max-width: 900px) {
  .dlg-mask {
    align-items: stretch;
  }
  .dlg {
    width: 100vw;
    height: 100dvh;
    max-height: none;
    border: none;
    border-radius: 0;
  }
  .dlg-head {
    flex-wrap: wrap;
    gap: 8px;
  }
  .dlg-body {
    flex-direction: column;
    overflow: auto;
  }
  .chart-area {
    flex: none;
    min-height: 320px;
  }
  .members-panel {
    width: 100%;
    max-height: 42dvh;
    border-left: none;
    border-top: 1px solid var(--border);
  }
}
</style>
