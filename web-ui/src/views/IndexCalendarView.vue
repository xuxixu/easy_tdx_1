<script setup lang="ts">
// 大盘日历（/calendar）：指数全年每日涨跌红绿日历热力图（GitHub 贡献图风格）。
// 数据 = 指数日K（A股走 /bars/index；港美股走 /bars），前端算逐日涨跌幅、按年渲染 12 个月块。
// 指数随顶栏市场切换：沪/深=上证、北交=北证50、港股=恒生+国企+恒科、美股=道指+纳指+标普。
import { computed, onMounted, ref, watch } from 'vue'

import { fetchBars, fetchIndexBars, formatError } from '../api'
import { fmt2, fmtAmount, fmtPctSigned, pctCellStyle } from '../format'
import { enabledIndices } from '../indexIndicators'
import { useMarketStore } from '../stores/market'
import LoadingState from '../components/LoadingState.vue'
import type { Bar } from '../types'
import { createSeqGuard } from '../utils/asyncGuard'

const marketStore = useMarketStore()

// 指数清单取自「指数设置」页配置（与看板指数条同一份）。
const indices = computed(() =>
  enabledIndices(marketStore.market).map((x) => ({
    market: x.market,
    code: x.code,
    name: x.name,
  })),
)

const activeIdx = ref(0)
const barsByIndex = new Map<string, Bar[]>()

watch(
  () => marketStore.market,
  () => {
    activeIdx.value = 0
    barsByIndex.clear()
    loadIndex(0)
  },
)

type DailyPoint = { date: string; pct: number | null; close: number; amount: number }

const loading = ref(false)
const error = ref('')
const bars = ref<Bar[]>([])
const lastUpdate = ref('')

// 序号守卫：指数 chip 与「重试」按钮均可连点，A 股走 /bars/index、港美股走
// /bars，两条路径耗时不同，慢的旧指数会覆盖新的（页头标签已切成新的，
// 热力图却是别的指数）。
const indexGuard = createSeqGuard()

async function loadIndex(idx: number) {
  const meta = indices.value[idx]
  if (!meta) return
  // 无论命中缓存还是回源，都要先领取新序号：让仍在飞的旧指数请求立即失效。
  // 否则「切到已缓存指数（直接 return）→ 旧请求随后返回」会把旧数据盖上来。
  const my = indexGuard.next()
  const key = `${meta.market}${meta.code}`
  const cached = barsByIndex.get(key)
  if (cached) {
    bars.value = cached
    error.value = '' // 其他指数的失败/空数据提示不带到已缓存的指数上
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    // A 股指数走 /bars/index；港美股指数/ETF 走通用 /bars（网关分流）
    const data = marketStore.isAShareMode
      ? await fetchIndexBars(meta.market, meta.code, 550) // ≈2.2 年
      : await fetchBars(meta.market, meta.code, 'DAY', undefined, undefined)
    if (indexGuard.stale(my)) return
    if (data.length === 0) {
      // 空数据不入缓存：否则"重试"命中缓存直接 return，永远无法重新请求
      error.value = `${meta.name} 日K返回空`
      return
    }
    barsByIndex.set(key, data)
    bars.value = data
    lastUpdate.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch (e) {
    if (indexGuard.stale(my)) return
    error.value = formatError(e)
  } finally {
    if (!indexGuard.stale(my)) loading.value = false
  }
}

function onIndexChange(idx: number) {
  activeIdx.value = idx
  loadIndex(idx)
}

/** 全序列逐日涨跌幅（首日无前收 → null；跨年由上一年末收盘提供基准） */
const daily = computed<DailyPoint[]>(() => {
  const out: DailyPoint[] = []
  let prev: number | null = null
  for (const b of bars.value) {
    const close = b.close
    out.push({
      date: b.datetime.slice(0, 10),
      pct: prev !== null && prev > 0 ? (close / prev - 1) * 100 : null,
      close,
      amount: Number(b.amount ?? 0),
    })
    prev = close
  }
  return out
})

const years = computed(() => {
  const set = new Set<number>()
  for (const p of daily.value) set.add(Number(p.date.slice(0, 4)))
  return [...set].sort((a, b) => b - a) // 新年份在前
})

const activeYear = ref<number>(new Date().getFullYear())

watch(years, (ys) => {
  if (ys.length > 0 && !ys.includes(activeYear.value)) activeYear.value = ys[0]
})

const yearPoints = computed(() =>
  daily.value.filter((p) => Number(p.date.slice(0, 4)) === activeYear.value),
)

/** 年内统计：红绿天数、最大连涨/连跌 */
const yearStats = computed(() => {
  const pts = yearPoints.value
  if (pts.length === 0) return null
  const up = pts.filter((p) => (p.pct ?? 0) > 0).length
  const down = pts.filter((p) => (p.pct ?? 0) < 0).length
  let maxUpStreak = 0
  let maxDownStreak = 0
  let cu = 0
  let cd = 0
  for (const p of pts) {
    if ((p.pct ?? 0) > 0) cu += 1
    else cu = 0
    if ((p.pct ?? 0) < 0) cd += 1
    else cd = 0
    maxUpStreak = Math.max(maxUpStreak, cu)
    maxDownStreak = Math.max(maxDownStreak, cd)
  }
  return { up, down, maxUpStreak, maxDownStreak }
})

/** 年涨幅：上年末收盘为基准（取全序列中年内首日的前一根） */
const yearPct = computed(() => {
  const firstPos = daily.value.findIndex(
    (p) => Number(p.date.slice(0, 4)) === activeYear.value,
  )
  if (firstPos <= 0) return null
  const base = daily.value[firstPos - 1].close
  const lastPt = daily.value[firstPos + yearPoints.value.length - 1]
  if (!lastPt || base <= 0) return null
  return (lastPt.close / base - 1) * 100
})

/** 按月分组的渲染模型：12 个月块，各含交易日格与月涨幅（上月末收盘为基准） */
const months = computed(() => {
  const byMonth: DailyPoint[][] = Array.from({ length: 12 }, () => [])
  for (const p of yearPoints.value) byMonth[Number(p.date.slice(5, 7)) - 1].push(p)
  return byMonth.map((pts, i) => {
    let pct: number | null = null
    if (pts.length > 0) {
      const pos = daily.value.findIndex((p) => p.date === pts[0].date)
      if (pos > 0) pct = (pts[pts.length - 1].close / daily.value[pos - 1].close - 1) * 100
    }
    return { month: i + 1, days: pts, pct }
  })
})

// ── 方框大小编码成交额：年内四分位分 4 档（相对口径，跨指数/年份自归一） ─────

const SIZE_STEPS = [18, 22, 26, 30]

const amountTiers = computed(() => {
  const sorted = yearPoints.value
    .filter((p) => p.amount > 0)
    .map((p) => p.amount)
    .sort((a, b) => a - b)
  const map = new Map<string, number>()
  const q = (t: number) => (sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(t * sorted.length))] : 0)
  const cuts = [q(0.25), q(0.5), q(0.75)]
  for (const p of yearPoints.value) {
    const tier =
      p.amount <= 0 || sorted.length === 0
        ? 0
        : p.amount <= cuts[0]
          ? 0
          : p.amount <= cuts[1]
            ? 1
            : p.amount <= cuts[2]
              ? 2
              : 3
    map.set(p.date, tier)
  }
  return map
})

function daySize(p: DailyPoint): number {
  return SIZE_STEPS[amountTiers.value.get(p.date) ?? 0]
}

// ── 浮动 tooltip：跟随鼠标展示当日涨跌幅 / 收盘 / 成交额 ────────────────────

const tip = ref<{ x: number; y: number; lines: Array<{ t: string; cls?: string }> } | null>(null)

function showTip(e: MouseEvent, p: DailyPoint) {
  tip.value = {
    x: e.clientX,
    y: e.clientY,
    lines: [
      { t: p.date },
      { t: `收盘 ${fmt2(p.close)}` },
      { t: fmtPctSigned(p.pct), cls: (p.pct ?? 0) > 0 ? 'up' : (p.pct ?? 0) < 0 ? 'down' : 'flat' },
      { t: `成交 ${fmtAmount(p.amount)}` },
    ],
  }
}

function hideTip() {
  tip.value = null
}

function cellTitle(p: DailyPoint): string {
  return `${p.date}\n收 ${fmt2(p.close)} · ${fmtPctSigned(p.pct)}`
}

onMounted(() => loadIndex(activeIdx.value))
</script>

<template>
  <div class="calendar-view">
    <div class="view-head">
      <h2>大盘日历</h2>
      <span class="dim head-sub">全年红绿一眼扫完 · 红涨绿跌</span>
      <span v-if="lastUpdate" class="dim head-sub">更新于 {{ lastUpdate }}</span>
    </div>

    <div class="toolbar">
      <span class="seg">
        <button
          v-for="(m, i) in indices"
          :key="m.code"
          :class="{ on: activeIdx === i }"
          :disabled="loading"
          @click="onIndexChange(i)"
        >
          {{ m.name }}
        </button>
      </span>
      <span class="seg">
        <button v-for="y in years" :key="y" :class="{ on: activeYear === y }" @click="activeYear = y">
          {{ y }}年
        </button>
      </span>
      <span class="tb-spacer"></span>
      <div class="legend">
        <span class="lg-title">色阶</span>
        <i class="sw u1"></i><i class="sw u2"></i><i class="sw u3"></i>
        <span>涨</span>
        <i class="sw d1"></i><i class="sw d2"></i><i class="sw d3"></i>
        <span>跌（越深幅度越大）</span>
        <span class="lg-sep">|</span>
        <span>框越大 = 当日成交额越高（年内相对分档）</span>
        <span class="lg-sep">|</span>
        <span>悬停看当日详情</span>
      </div>
    </div>

    <div v-if="error" class="err card">
      加载失败：{{ error }}
      <button :disabled="loading" @click="onIndexChange(activeIdx)">重试</button>
    </div>
    <LoadingState v-else-if="loading" label="指数日K加载中…" hint="拉取约一年的日线与成交额" />

    <template v-else>
      <!-- 年度统计条 -->
      <div class="stat-strip">
        <div class="stat-card card">
          <div class="stat-title">{{ activeYear }}年涨幅</div>
          <div class="stat-main mono" :class="yearPct === null ? 'flat' : yearPct > 0 ? 'up' : 'down'">
            {{ fmtPctSigned(yearPct) }}
          </div>
        </div>
        <div class="stat-card card">
          <div class="stat-title">上涨 / 下跌天数</div>
          <div class="stat-main">
            <span class="up">{{ yearStats?.up ?? '-' }}</span>
            <span class="dim"> / </span>
            <span class="down">{{ yearStats?.down ?? '-' }}</span>
          </div>
        </div>
        <div class="stat-card card">
          <div class="stat-title">最长连涨</div>
          <div class="stat-main">{{ yearStats?.maxUpStreak ?? '-' }} <span class="unit">天</span></div>
        </div>
        <div class="stat-card card">
          <div class="stat-title">最长连跌</div>
          <div class="stat-main">{{ yearStats?.maxDownStreak ?? '-' }} <span class="unit">天</span></div>
        </div>
      </div>

      <!-- 12 个月块日历 -->
      <div class="cal-grid">
        <div v-for="m in months" :key="m.month" class="month-block card">
          <div class="m-head">
            <span class="m-name">{{ m.month }}月</span>
            <span
              v-if="m.pct !== null"
              class="m-pct mono"
              :class="m.pct > 0 ? 'up' : m.pct < 0 ? 'down' : 'flat'"
            >
              {{ fmtPctSigned(m.pct) }}
            </span>
          </div>
          <div class="m-days">
            <div
              v-for="p in m.days"
              :key="p.date"
              class="day-cell mono"
              :style="{ ...pctCellStyle(p.pct), width: daySize(p) + 'px', height: daySize(p) + 'px' }"
              :title="cellTitle(p)"
              @mouseenter="showTip($event, p)"
              @mousemove="showTip($event, p)"
              @mouseleave="hideTip"
            >
              {{ Number(p.date.slice(8, 10)) }}
            </div>
          </div>
        </div>
      </div>

      <!-- 浮动 tooltip -->
      <div
        v-if="tip"
        class="float-tip"
        :style="{ left: tip.x + 14 + 'px', top: tip.y + 14 + 'px' }"
      >
        <div v-for="(l, i) in tip.lines" :key="i" class="ft-line" :class="l.cls">{{ l.t }}</div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.calendar-view {
  height: 100%;
  overflow-y: auto;
  padding: var(--page-pad);
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}
.view-head,
.toolbar,
.stat-strip,
.err,
.loading {
  flex-shrink: 0;
}
.view-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.view-head h2 {
  font-size: 17px;
  font-weight: 700;
}
.head-sub {
  font-size: 12px;
}
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.seg {
  display: inline-flex;
}
.seg button {
  border-radius: 0;
  font-size: 12px;
  padding: 4px 12px;
}
.seg button:first-child {
  border-radius: var(--radius) 0 0 var(--radius);
}
.seg button:last-child {
  border-radius: 0 var(--radius) var(--radius) 0;
  margin-left: -1px;
}
.seg button.on {
  border-color: var(--accent);
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
  position: relative;
  z-index: 1;
}
.tb-spacer {
  flex: 1;
}
.legend {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--text-muted);
}
.lg-title {
  color: var(--text-dim);
}
.sw {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: var(--radius-xs);
  margin: 0 1px;
}
.sw.u1 {
  background: color-mix(in srgb, var(--up) 26%, transparent);
}
.sw.u2 {
  background: color-mix(in srgb, var(--up) 50%, transparent);
}
.sw.u3 {
  background: color-mix(in srgb, var(--up) 82%, transparent);
}
.sw.d1 {
  background: color-mix(in srgb, var(--down) 26%, transparent);
}
.sw.d2 {
  background: color-mix(in srgb, var(--down) 50%, transparent);
}
.sw.d3 {
  background: color-mix(in srgb, var(--down) 82%, transparent);
}
.err {
  color: var(--up);
  display: flex;
  align-items: center;
  gap: 10px;
}
.loading {
  padding: 40px 0;
  text-align: center;
  color: var(--text-dim);
}
.stat-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}
.stat-card {
  padding: 10px 14px;
}
.stat-title {
  font-size: 11.5px;
  color: var(--text-muted);
  margin-bottom: 4px;
}
.stat-main {
  font-size: 17px;
  font-weight: 700;
}
.unit {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}
.cal-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 10px;
  padding-bottom: 20px;
}
.month-block {
  padding: 10px 12px;
}
.m-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}
.m-name {
  font-size: 12.5px;
  font-weight: 700;
}
.m-pct {
  font-size: 12px;
}
.m-days {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  align-items: center;
  min-height: 30px;
}
.day-cell {
  border-radius: var(--radius-xs);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 9.5px;
  cursor: default;
  transition: width 0.15s, height 0.15s;
}
.day-cell:hover {
  filter: brightness(1.3);
  outline: 1px solid var(--accent);
}
/* 浮动 tooltip（跟随鼠标；fixed 定位不受滚动容器裁剪） */
.float-tip {
  position: fixed;
  z-index: 1000;
  pointer-events: none;
  background: color-mix(in srgb, var(--bg-elevated) 96%, transparent);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 7px 10px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--text);
  box-shadow: 0 4px 16px var(--shadow);
  white-space: nowrap;
}
.ft-line.up {
  color: var(--up);
  font-weight: 700;
}
.ft-line.down {
  color: var(--down);
  font-weight: 700;
}
.ft-line.flat {
  color: var(--text-muted);
}
@media (max-width: 1024px) {
  .calendar-view {
    padding: var(--sp-3);
  }
  .view-head {
    flex-wrap: wrap;
  }
  .legend {
    flex-basis: 100%;
    flex-wrap: wrap;
    margin-top: 2px;
  }
  .tb-spacer {
    display: none;
  }
  .stat-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .cal-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
