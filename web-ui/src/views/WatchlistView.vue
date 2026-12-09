<script setup lang="ts">
// 自选行情：SSE 实时表格 + 行内迷你分时 + 一键加删 + 点击开个股对话框。
// 迷你分时按需懒加载（行可见时才拉 /minute，60s 重拉）——这里简化为
// 打开页面时批量拉前 N 只（80/批上限内），足够 MVP。

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import {
  addWatchItem,
  fetchMinute,
  fetchQuotes,
  fetchSymbolName,
  fetchWatchlist,
  fetchWatchlistReturns,
  formatError,
  removeWatchItem,
} from '../api'
import StockDialog from '../components/StockDialog.vue'
import BoardDialog from '../components/BoardDialog.vue'
import PageShell from '../components/PageShell.vue'
import Sparkline from '../components/Sparkline.vue'
import { dirClass, fmt2, fmtAmount, fmtPctSigned, fmtVol, fmtVolShares } from '../format'
import { detectAShareMarket } from '../market'
import { useMarketStore } from '../stores/market'
import { useQuoteStore } from '../stores/quotes'
import type { WatchItem, WatchReturnItem } from '../types'

const quoteStore = useQuoteStore()
const marketStore = useMarketStore()

// 近 N 交易日涨跌幅（交易日偏移口径，见后端 /watchlist/returns）：列名与窗口一一对应，
// 窗口本身由后端 returns.DEFAULT_WINDOWS 固定，这里只负责标签与取值顺序。
const WINDOWS: ReadonlyArray<{ days: number; label: string }> = [
  { days: 3, label: '近3日' },
  { days: 5, label: '近1周' },
  { days: 10, label: '近2周' },
]

/** 板块指数（881/885/880 开头）走板块弹窗，其余走个股弹窗。
 * 仅 A 股有板块概念，港美股一律走个股弹窗。 */
function isBoardCode(market: string, code: string): boolean {
  if (market === 'HK' || market === 'US') return false
  return /^88\d/.test(code)
}

const items = ref<WatchItem[]>([])
const listError = ref('')
const adding = ref(false)
const addCode = ref('')
const addName = ref('')

// ── 列表加载 ────────────────────────────────────────────────────────────────

async function loadList() {
  listError.value = ''
  try {
    const resp = await fetchWatchlist()
    items.value = resp.items
    // 以下四项都是「锦上添花」，各自失败不应影响列表本身。补名尤其要注意：
    // 它是网络请求，旧实现直接调用而不接 rejection，一次抖动就会冒泡进上面的
    // catch，把整页挂上一条「网络错误：无法连接后端服务」红条。
    void loadSparks()
    void loadReturns()
    void restFallback()
    void fillMissingNames()
  } catch (e) {
    listError.value = formatError(e)
  }
}

/**
 * 给历史遗留的「只有代码没有名称」的自选项补中文名（幂等写回存储）。
 *
 * 并发 4 路：旧实现串行 `await`，自选 80 只就是 80 次串行请求（可见的卡顿）。
 * 单条失败只跳过该条，既不影响其余条目，也不冒泡成页面错误。
 */
async function fillMissingNames() {
  const missing = items.value.filter((i) => !i.name)
  if (missing.length === 0) return
  const CONCURRENCY = 4
  let cursor = 0
  async function worker() {
    while (cursor < missing.length) {
      const it = missing[cursor]
      cursor += 1
      try {
        const name = await fetchSymbolName(it.market, it.code)
        if (!name) continue
        it.name = name
        try {
          await addWatchItem(it.market, it.code, name)
        } catch {
          // 写回失败仅影响下次加载，静默
        }
      } catch {
        // 单只查名失败（网络抖动 / 代码失效）跳过
      }
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(CONCURRENCY, missing.length) }, () => worker()),
  )
}

// ── 行情（SSE 快照 + REST 首次兜底） ────────────────────────────────────────

/** SSE 未覆盖时（自选刚加、服务重启间隙）用 REST 主动拉一次。
 *  后端 /quotes 单次最多 80 只（通达信协议上限），超量需分批。 */
const QUOTE_BATCH = 80

async function restFallback() {
  if (items.value.length === 0) return
  const missing = items.value.filter((i) => !quoteStore.getQuote(i.symbol))
  if (missing.length === 0) return
  for (let i = 0; i < missing.length; i += QUOTE_BATCH) {
    try {
      // 注：拿到结果必须回灌 quoteStore —— 只 fetch 不 seed 的话，休市/SSE 间隔期
      // 页面「现价/涨跌幅」会一直显示 “—”，直到 SSE 下一轮推送（最长 60s）。
      const seeded = await fetchQuotes(
        missing.slice(i, i + QUOTE_BATCH).map((it) => ({ market: it.market, code: it.code })),
      )
      quoteStore.seedQuotes(seeded)
    } catch {
      // SSE 会补上，静默（单批失败不阻断后续批次）
    }
  }
}

function q(item: WatchItem) {
  return quoteStore.getQuote(item.symbol)
}

function pct(item: WatchItem): number | null {
  const qq = q(item)
  if (!qq?.price || !qq.pre_close) return null
  return (qq.price / qq.pre_close - 1) * 100
}

// ── 近 N 交易日涨跌幅（锚点收盘价来自后端，涨跌幅在这里用实时价现算） ──────────

const returns = ref(new Map<string, WatchReturnItem>())

/** 拉一次锚点（后端按天缓存，盘中/重复刷新不重复请求行情）。 */
async function loadReturns() {
  if (items.value.length === 0) {
    returns.value = new Map()
    return
  }
  try {
    const resp = await fetchWatchlistReturns()
    returns.value = new Map(Object.entries(resp.items))
  } catch {
    // 单只失败/整体失败都不影响其余列，静默（与 loadSparks 同语义）
  }
}

function retItem(item: WatchItem): WatchReturnItem | undefined {
  return returns.value.get(item.symbol)
}

/** 锚点日期（悬停提示用）：近N日涨跌幅的基准 bar 实际日期。 */
function anchorDate(item: WatchItem, days: number): string {
  const a = retItem(item)?.anchors?.find((x) => x.days === days)
  return a?.date ? `锚点 ${a.date}` : '锚点不可用'
}

/** 近 N 交易日涨跌幅：优先 SSE 实时价，无报价时用后端 last_close 兜底。 */
function pctVs(item: WatchItem, days: number): number | null {
  const r = retItem(item)
  const anchor = r?.anchors?.find((a) => a.days === days)?.close
  if (anchor == null || !(anchor > 0)) return null
  const price = q(item)?.price ?? r?.last_close
  if (price == null || !Number.isFinite(price) || price <= 0) return null
  return (price / anchor - 1) * 100
}

/** 长期停牌（最后一根 bar 不在 T）：标灰，避免误读成当日行情。 */
function isStale(item: WatchItem): boolean {
  const r = retItem(item)
  return !!r && !r.error && (r.stale_days ?? 0) > 0
}

// ── 迷你分时 ────────────────────────────────────────────────────────────────

const sparks = ref(new Map<string, number[]>())
const sparkBase = ref(new Map<string, number>())

async function loadSparks() {
  if (sparkBusy) return // 上一轮还没跑完就跳过，避免慢请求下定时器堆积
  sparkBusy = true
  try {
    const targets = items.value.slice(0, 80)
    // 先按当前列表裁剪：删掉的自选不能继续留在两个 Map 里（此前只增不减）
    const alive = new Set(targets.map((it) => it.symbol))
    for (const k of [...sparks.value.keys()]) {
      if (!alive.has(k)) {
        sparks.value.delete(k)
        sparkBase.value.delete(k)
      }
    }
    for (const it of targets) {
      try {
        const pts = await fetchMinute(it.market, it.code)
        if (pts.length > 0) {
          // 直接替换整个 Map 引用，确保 Vue 能感知变化（Map.set 本身是响应式的，
          // 但替换引用对下游 computed 更稳妥）
          const next = new Map(sparks.value)
          next.set(it.symbol, pts.map((p) => p.price))
          sparks.value = next
          const qq = q(it)
          const nextBase = new Map(sparkBase.value)
          nextBase.set(it.symbol, qq?.pre_close ?? pts[0].price)
          sparkBase.value = nextBase
        }
      } catch {
        // 单只失败不影响整表
      }
    }
  } finally {
    sparkBusy = false
  }
}

let sparkBusy = false
let sparkTimer = 0
onMounted(() => {
  loadList()
  // 盘内每 60s 重拉一次迷你分时（此前循环里的 `continue` 让第二次起全是空转，
  // 分时图一整天不更新）
  sparkTimer = window.setInterval(loadSparks, 60_000)
})
onBeforeUnmount(() => window.clearInterval(sparkTimer))

// ── 加/删自选 ───────────────────────────────────────────────────────────────

async function add() {
  const rawCode = addCode.value.trim().toUpperCase()
  const mkt = marketStore.market
  // 代码形状跟随顶栏市场：A 股 6 位数字 / 港股 4-5 位数字 / 美股字母
  let market: string
  if (mkt === 'HK') {
    if (!/^\d{4,5}$/.test(rawCode)) {
      listError.value = '港股代码为 4-5 位数字（如 00700）'
      return
    }
    market = 'HK'
  } else if (mkt === 'US') {
    if (!/^[A-Z][A-Z0-9.\-]{0,11}$/.test(rawCode)) {
      listError.value = '美股代码为字母（如 AAPL）'
      return
    }
    market = 'US'
  } else {
    if (!/^\d{6}$/.test(rawCode)) {
      listError.value = '请输入 6 位数字代码'
      return
    }
    market = detectAShareMarket(rawCode)
  }
  const code = rawCode
  adding.value = true
  listError.value = ''
  try {
    // 名称优先级：用户备注 > 证券名称接口（五档行情协议本身不带名称）。
    // 名称取不到不阻断（BJ 等市场 MAC 协议可能不支持），退回显示代码。
    let name = addName.value.trim()
    if (!name) name = await fetchSymbolName(market, code)
    try {
      const quotes = await fetchQuotes([{ market, code }])
      const qq = quotes[0]
      if (qq && qq.price == null) {
        listError.value = `提示：${market}${code} 暂无行情返回，仍已加入自选`
      } else if (qq && Number.isFinite(qq.vol) && qq.vol === 0 && qq.amount === 0) {
        listError.value = `提示：${market}${code} 今日无成交（停牌或非交易日），仍已加入自选`
      }
    } catch {
      listError.value = `提示：行情校验不可用，${market}${code} 仍已加入自选`
    }
    await addWatchItem(market, code, name)
    addCode.value = ''
    addName.value = ''
    await loadList()
  } catch (e) {
    listError.value = formatError(e)
  } finally {
    adding.value = false
  }
}

async function remove(item: WatchItem) {
  listError.value = ''
  try {
    await removeWatchItem(item.market, item.code)
    items.value = items.value.filter((i) => i.symbol !== item.symbol)
    sparks.value.delete(item.symbol)
    returns.value.delete(item.symbol)
  } catch (e) {
    listError.value = formatError(e)
  }
}

// ── 弹窗（个股 / 板块分流） ─────────────────────────────────────────────────

const dialog = ref<WatchItem | null>(null)
const boardDlg = ref<WatchItem | null>(null)

function openItem(item: WatchItem) {
  if (isBoardCode(item.market, item.code)) boardDlg.value = item
  else dialog.value = item
}

const emptyHint = computed(() =>
  items.value.length === 0 && !listError.value
    ? `当前${marketStore.market === 'HK' ? '港股' : marketStore.market === 'US' ? '美股' : 'A股'}模式，在上方输入${
        marketStore.market === 'US' ? '字母代码（如 AAPL）' : marketStore.market === 'HK' ? '4-5 位代码（如 00700）' : '6 位代码（如 600519）'
      }加入自选；加入后行情实时推送，点击行可看分时与盘口。`
    : '',
)

const addPlaceholder = computed(() =>
  marketStore.market === 'US' ? '字母代码' : marketStore.market === 'HK' ? '4-5 位代码' : '6 位代码',
)
</script>

<template>
  <PageShell title="自选行情" :desc="`共 ${items.length} 只 · 行情实时推送`">
    <template #actions>
      <div class="add-row">
        <input v-model="addCode" class="code-input" :placeholder="addPlaceholder" :maxlength="marketStore.market === 'US' ? 12 : 6" @keyup.enter="add" />
        <input v-model="addName" class="name-input" placeholder="备注名（可空）" maxlength="16" @keyup.enter="add" />
        <button class="primary" :disabled="adding" @click="add">{{ adding ? '加入中…' : '加入自选' }}</button>
      </div>
    </template>

    <div v-if="listError" class="err">{{ listError }}</div>

    <div class="table-wrap">
      <div v-if="emptyHint" class="wl-empty">
        <div class="wl-empty-mark">☆</div>
        <div class="wl-empty-title">自选列表还是空的</div>
        <div class="wl-empty-desc">{{ emptyHint }}</div>
      </div>
      <table v-else class="qtable">
        <thead>
          <tr>
            <th>名称</th>
            <th>现价</th>
            <th>涨跌幅</th>
            <th v-for="w in WINDOWS" :key="w.days">{{ w.label }}</th>
            <th>涨跌额</th>
            <th>成交量</th>
            <th>成交额</th>
            <th>最高</th>
            <th>最低</th>
            <th>今开</th>
            <th>昨收</th>
            <th>分时</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.symbol" class="data-row" @click="openItem(item)">
            <td>
              <div class="cell-name">{{ item.name || item.code }}</div>
              <div class="cell-code mono dim">{{ item.symbol }}</div>
            </td>
            <td class="big" :class="dirClass(pct(item))">{{ fmt2(q(item)?.price) }}</td>
            <td :class="dirClass(pct(item))">{{ fmtPctSigned(pct(item)) }}</td>
            <td
              v-for="w in WINDOWS"
              :key="w.days"
              :class="[dirClass(pctVs(item, w.days)), { dim: isStale(item) }]"
              :title="anchorDate(item, w.days)"
            >
              {{ fmtPctSigned(pctVs(item, w.days)) }}
            </td>
            <td :class="dirClass(pct(item))">
              {{ q(item)?.price && q(item)?.pre_close ? fmt2(q(item)!.price! - q(item)!.pre_close!) : '-' }}
            </td>
            <td>{{ item.market === 'HK' || item.market === 'US' ? fmtVolShares(q(item)?.vol) : fmtVol(q(item)?.vol) }}</td>
            <td>{{ fmtAmount(q(item)?.amount) }}</td>
            <td>{{ fmt2(q(item)?.high) }}</td>
            <td>{{ fmt2(q(item)?.low) }}</td>
            <td>{{ fmt2(q(item)?.open) }}</td>
            <td class="dim">{{ fmt2(q(item)?.pre_close) }}</td>
            <td>
              <Sparkline :prices="sparks.get(item.symbol) ?? []" :base="sparkBase.get(item.symbol) ?? null" />
            </td>
            <td>
              <button class="del" @click.stop="remove(item)">✕</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <StockDialog
      v-if="dialog"
      :market="dialog.market"
      :code="dialog.code"
      :name="dialog.name"
      @close="dialog = null"
      @watchlist-changed="loadList"
    />
    <BoardDialog
      v-if="boardDlg"
      :code="boardDlg.code"
      :name="boardDlg.name || boardDlg.code"
      @close="boardDlg = null"
      @watchlist-changed="loadList"
    />
  </PageShell>
</template>

<style scoped>
.toolbar h2 {
  font-size: 16px;
}
.add-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.code-input {
  width: 110px;
}
.name-input {
  width: 140px;
}
.err {
  color: var(--up);
  font-size: 12px;
}
.table-wrap {
  flex: 1;
  overflow: auto;
  background: var(--bg-panel);
  backdrop-filter: var(--blur);
  -webkit-backdrop-filter: var(--blur);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  display: flex;
  flex-direction: column;
}
.data-row {
  cursor: pointer;
}
.data-row:hover {
  background: var(--bg-elevated);
}
.cell-name {
  font-weight: 600;
}
.cell-code {
  font-size: 11px;
}
.big {
  font-size: 14px;
  font-weight: 700;
}
/* 空态：整页发白时给一个视觉锚点，而不是一行贴在表头下的灰字 */
.wl-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: clamp(320px, 48vh, 560px);
  padding: 56px 20px;
  margin: auto;
  width: 100%;
}
.wl-empty-mark {
  font-size: 38px;
  line-height: 1;
  color: var(--accent);
  opacity: 0.5;
}
.wl-empty-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-muted);
}
.wl-empty-desc {
  max-width: 480px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-dim);
}
.del {
  padding: 1px 7px;
  font-size: 11px;
  color: var(--text-dim);
  border: none;
  background: transparent;
}
.del:hover {
  color: var(--up);
}
.dim {
  color: var(--text-dim);
}

@media (max-width: 900px) {
  .code-input,
  .name-input {
    flex: 1;
    width: auto;
    min-width: 120px;
  }
  .qtable {
    min-width: 900px;
  }
}

@media (max-width: 640px) {
  .add-row {
    gap: 6px;
  }
  .add-row .primary {
    flex-basis: 100%;
  }
  .wl-empty {
    padding: 32px 16px;
  }
}
</style>
