<script setup lang="ts">
// A 股 K 线面板（看板右侧常驻）：默认当前市场指数，可输 6 位代码切换。
//
// 与外盘看板（OverseasDashboard）的 K 线面板是同一概念的不同实现：
// A 股代码无歧义（6 位直输 + detectAShareMarket），不需要服务端搜索框。
import { computed, onUnmounted, ref, watch } from 'vue'

import { fetchBars, fetchSymbolName, formatError } from '../api'
import { loadIndicatorParams, saveIndicatorParams, subscribeIndicatorParams, type IndicatorParams } from '../indicatorParams'
import { detectAShareMarket, MARKET_DEFAULT_INDEX, marketLabel, type Market } from '../market'
import { useQuoteStore } from '../stores/quotes'
import { createSeqGuard } from '../utils/asyncGuard'
import type { Bar } from '../types'
import StockDialog from './StockDialog.vue'
import IndicatorChips from './IndicatorChips.vue'
import LoadingState from './LoadingState.vue'
import StockKline from './StockKline.vue'

const props = defineProps<{ market: Market }>()
const quoteStore = useQuoteStore()

interface Focal {
  market: string
  code: string
  name: string
}

const focal = ref<Focal>({ ...MARKET_DEFAULT_INDEX[props.market] })

watch(
  () => props.market,
  (m) => {
    focal.value = { ...MARKET_DEFAULT_INDEX[m] }
    inputCode.value = ''
    loadBars()
  },
)

const inputCode = ref('')
const inputError = ref('')

const bars = ref<Bar[]>([])
const barsError = ref('')
const barsLoading = ref(false)
const kCategory = ref<'DAY' | 'WEEK' | 'MONTH'>('DAY')
const K_CATS: Array<{ value: 'DAY' | 'WEEK' | 'MONTH'; label: string }> = [
  { value: 'DAY', label: '日K' },
  { value: 'WEEK', label: '周K' },
  { value: 'MONTH', label: '月K' },
]

const indParams = ref<IndicatorParams>(loadIndicatorParams())
// 技术指标设置页写入后同步最新配置（全局共用）。
const unsubscribeInd = subscribeIndicatorParams((p) => {
  indParams.value = { ...p }
})
onUnmounted(unsubscribeInd)

/** 主图叠加多选 + 副图切换：写回全局指标配置（各 K 线图/技术指标页共用）。 */
function toggleOverlay(v: string) {
  const cur = indParams.value.overlays ?? []
  const next = cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v]
  indParams.value.overlays = next
  indParams.value.overlay = next[0] ?? 'ma'
  saveIndicatorParams(indParams.value)
}

function setSubPane(v: string) {
  indParams.value.subPane = v
  saveIndicatorParams(indParams.value)
}
const dialog = ref<Focal | null>(null)

/** A 股指数代码段：沪 000xxx / 深 399xxx / 北 899xxx，其余按个股处理。 */
function isIndexCode(market: string, code: string): boolean {
  if (market === 'SH') return code.startsWith('000')
  if (market === 'SZ') return code.startsWith('399')
  if (market === 'BJ') return code.startsWith('899')
  return false
}

// 标题跟随**当前标的**的市场（点深证成指不能还写“沪市指数”），个股不写“指数”。
const title = computed(() => {
  const m = focal.value.market as Market
  const suffix = isIndexCode(focal.value.market, focal.value.code) ? '指数' : ''
  return `${marketLabel(m)}${suffix} · ${focal.value.name}`
})

/** 当前标的最新报价：SSE 已订阅全市场指数，直接查 store 即可。 */
const focalQuote = computed(() => quoteStore.getQuote(`${focal.value.market}${focal.value.code}`))
const focalPct = computed(() => {
  const q = focalQuote.value
  if (!q?.price || !q.pre_close) return null
  return ((q.price / q.pre_close) - 1) * 100
})
const firstPreClose = computed(() => focalQuote.value?.pre_close ?? null)

// 序号守卫：日K 要按页翻（单页 800 根）远慢于月K，快速切换周期或连点指数卡
// 时，慢的日K 会晚于快的月K 返回并覆盖 —— 高亮月K、图表画日K。
const barsGuard = createSeqGuard()

async function loadBars() {
  const my = barsGuard.next()
  barsLoading.value = true
  barsError.value = ''
  try {
    const fetched = await fetchBars(
      focal.value.market,
      focal.value.code,
      kCategory.value,
      undefined,
      undefined,
    )
    if (barsGuard.stale(my)) return
    if (fetched.length === 0) throw new Error('无K线数据')
    bars.value = fetched
  } catch (e) {
    if (barsGuard.stale(my)) return
    bars.value = []
    barsError.value = formatError(e)
  } finally {
    if (!barsGuard.stale(my)) barsLoading.value = false
  }
}

watch(kCategory, loadBars)

async function applyCode() {
  const c = inputCode.value.trim()
  inputError.value = ''
  if (!/^\d{6}$/.test(c)) {
    inputError.value = '请输入 6 位 A 股代码'
    return
  }
  const mkt = detectAShareMarket(c)
  try {
    const name = (await fetchSymbolName(mkt, c)) || c
    setFocal(mkt, c, name)
    inputCode.value = ''
  } catch (e) {
    // 查名失败不应静默（旧实现会让输入框毫无反应）；代码本身有效，
    // 仍按代码切换标的，同时把原因显示出来。
    inputError.value = formatError(e)
    setFocal(mkt, c, c)
  }
}

/** 外部切换标的（看板指数卡点击）。 */
function setFocal(market: string, code: string, name: string) {
  focal.value = { market, code, name }
  loadBars()
}

defineExpose({ setFocal })

loadBars()
</script>

<template>
  <div class="card k-panel">
    <div class="k-head">
      <h3>{{ title }} <span class="dim mono code">{{ focal.market }}{{ focal.code }}</span></h3>
      <span v-if="focalQuote && focalQuote.price !== null" class="focal-quote mono">
        {{ Number(focalQuote.price).toFixed(2) }}
        <b :class="focalPct === null ? 'flat' : focalPct >= 0 ? 'up' : 'down'">
          {{ focalPct === null ? '-' : `${focalPct >= 0 ? '+' : ''}${focalPct.toFixed(2)}%` }}
        </b>
      </span>
      <span class="k-cats">
        <button
          v-for="c in K_CATS"
          :key="c.value"
          class="chip"
          :class="{ on: kCategory === c.value }"
          :disabled="barsLoading"
          @click="kCategory = c.value"
        >
          {{ c.label }}
        </button>
      </span>
      <IndicatorChips
        :overlays="indParams.overlays ?? []"
        :sub="indParams.subPane"
        @toggle-overlay="toggleOverlay"
        @select-sub="setSubPane"
      />
      <button class="chip" title="打开分时/盘口弹窗" @click="dialog = { ...focal }">分时/盘口 ⌗</button>
    </div>
    <div class="k-search">
      <input
        v-model="inputCode"
        class="code-input"
        maxlength="6"
        placeholder="输入 6 位代码切换（如 600519）"
        @keyup.enter="applyCode"
      />
      <button class="chip" @click="applyCode">查看</button>
      <span v-if="inputError" class="err">{{ inputError }}</span>
    </div>
    <LoadingState v-if="barsLoading" label="K 线加载中…" :lines="4" />
    <div v-else-if="barsError" class="err">{{ barsError }}</div>
    <StockKline v-else :bars="bars" :params="indParams" :pre-close="firstPreClose" />
    <StockDialog
      v-if="dialog"
      :market="dialog.market"
      :code="dialog.code"
      :name="dialog.name"
      @close="dialog = null"
    />
  </div>
</template>

<style scoped>
.k-panel {
  min-width: 0;
  margin-bottom: 10px;
}
.k-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.k-head h3 {
  margin-right: auto;
}
.k-head .code {
  font-size: 11px;
  font-weight: 400;
}
.focal-quote {
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}
.focal-quote b {
  margin-left: 4px;
}
.k-cats {
  display: inline-flex;
  gap: 4px;
}
.ind-group {
  display: inline-flex;
  gap: 4px;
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
.k-search {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
}
.code-input {
  width: 220px;
  padding: 5px 10px;
  font-size: 12px;
}
.err {
  color: var(--up);
  font-size: 12px;
}
.loading {
  color: var(--text-dim);
  padding: 12px 0;
  font-size: 12px;
}
.dim {
  color: var(--text-dim);
}
</style>
