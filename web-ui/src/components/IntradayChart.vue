<script setup lang="ts">
// 分时图（ECharts）：价格线 + 渐变面积 + 均价线 + 昨收基准虚线 + 成交量副图。
// 单日模式：y 轴围绕昨收对称（分时图惯例）。
// 多日模式（dayMarks 提供每天起始索引）：y 轴自适应全段，天与天之间
// markLine 竖分隔，x 轴只在每天首点显示日期（借鉴多日分时惯例）。

import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import echarts, {
  chartAccent,
  chartAxisColor,
  chartDown,
  chartText,
  chartUp,
  chartWarn,
  initChart,
  useChartRedraw,
} from '../echarts-setup'
import { withAlpha } from '../theme'
import { fmt2, fmtVol } from '../format'
import { pickHourTicks, toHhmm } from '../market'
import type { MinutePoint } from '../types'

const props = defineProps<{
  points: MinutePoint[]
  preClose?: number | null
  /** 多日模式：每天起始索引 + 日期标签。 */
  dayMarks?: Array<{ start: number; date: string }>
  /** 成交量单位：A 股=手（万手/亿手），港美股=股（万股/亿股）。 */
  volUnitShares?: boolean
  /** 图表高度（CSS 长度）。默认 440px 适合弹窗整页；嵌在面板里时传更小的值。 */
  height?: string
}>()

const container = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null
/** 上次渲染时的容器宽度：刻度数依赖它，宽度没变就不必重算 option。 */
let laidOutWidth = -1

const isMultiDay = () => (props.dayMarks?.length ?? 0) > 1

function render() {
  if (!container.value) return
  if (props.points.length === 0) return
  chart ??= initChart(container.value)
  chart.setOption(buildOption(), true)
  laidOutWidth = container.value.clientWidth
}

function buildOption(): echarts.EChartsCoreOption {
  const pts = props.points
  const multi = isMultiDay()
  // 基准（量柱首色与 tooltip 涨跌幅）：单日用昨收，多日用全段首价。
  // 昨收优先取 prop（调用方从 /quotes 拿的实时昨收），prop 缺失时回落到分时行
  // 自带的 pre_close（美股/港股 /minute 已含）——这样调用方即便拿不到报价，
  // 单日图也仍是围绕昨收对称，而不是退化成"以首价为基准"（那会让整条曲线偏色）。
  const embeddedPre = pts.find((p) => p.pre_close !== undefined && p.pre_close > 0)?.pre_close
  const baseRef = props.preClose && props.preClose > 0 ? props.preClose : embeddedPre
  const base = !multi && baseRef ? baseRef : pts[0]?.price ?? 0

  // 时间列统一归一化为 HH:MM：
  // - A 股 /minute 是 "2026-11-06T09:30:00"（带日期）
  // - 港股/美股（tdx 扩展栈）是 "09:30:00"（纯时间，无日期）
  // 旧写法 `slice(11, 16)` 只对前者成立，后者会被切成空串，x 轴刻度全丢。
  const times = pts.map((p) => toHhmm(p.datetime))
  const prices = pts.map((p) => p.price)

  // 均价线：行情源直接给了均价（美股/港股 /minute 的 avg_price = 官方 VWAP）就以它
  // 为准；否则用累计成交额近似 Σ(price×vol)/Σvol 兜底（A 股与指数/快照路径无该列）。
  let cumAmt = 0
  let cumVol = 0
  const avgPrices = pts.map((p) => {
    cumAmt += p.price * Math.max(p.vol, 0)
    cumVol += Math.max(p.vol, 0)
    const computed = cumVol > 0 ? cumAmt / cumVol : p.price
    return p.avg_price !== undefined && p.avg_price > 0 ? p.avg_price : computed
  })

  // y 轴范围
  const hi = Math.max(...prices)
  const lo = Math.min(...prices)
  let yMax: number
  let yMin: number
  if (multi) {
    // 多日：自适应全段，留 8% 余量。此前 `|| hi*0.002` 在整段走平的行情里
    // 会把它当成 pad，比例跟着失真——平盘时最多取现价 0.3% 的视觉余量。
    const span = hi - lo
    const pad = span > 0 ? span * 0.08 : Math.max(hi * 0.003, 1e-9)
    yMax = hi + pad
    yMin = lo - pad
  } else {
    // 单日：严格围绕昨收（base）中心对称。昨收基准线是分时图的语义零点，
    // 它必须在图形垂直正中，涨/跌空间才等比——若只对 [base, hi/lo] 这段做
    // 等量 pad，base 会偏离中线，同幅度的上涨和下跌看起来不一样长。
    // 单侧总幅度 = max(最高偏离, 最低偏离) + 余量，再 base ± 它。
    const upAmp = hi - base
    const dnAmp = base - lo
    const amp = Math.max(upAmp, dnAmp, 0)
    // 余量取最大偏离的 12%，但至少保住现价 0.15% 的视觉厚度——波动小的
    // 高价品种（如 QQQ 单日 ±0.5%）也不会被 pad 吃成一条平线。
    const pad = amp * 0.12 + Math.max(base * 0.0015, 1e-9)
    const half = amp + pad
    yMax = base + half
    yMin = base - half
  }

  // 量柱颜色：与前一分钟价格比较（红涨绿跌），首柱与基准比
  const volColors = pts.map((p, i) => {
    const prev = i > 0 ? pts[i - 1].price : base
    return p.price >= prev ? chartUp() : chartDown()
  })

  // x 轴刻度：
  // - 单日：以「整点」为锚（HH:00），首尾必留。整点刻度天然适配不同市场：
  //   A 股 09:30-14:59 得到 09:30/10:00/11:00/13:00/14:00/14:59；
  //   港股午休 12:00-13:00、美股北京时间 22:30-04:59（跨零点）也成立。
  //   刻度数按容器宽度收：观测雷达的走势卡只有 ~270px，塞 4 个以上
  //   "hh:mm" 就会叠成一团（改前就是这个症状）。取样规则见 pickHourTicks。
  // - 多日：只在每天首点显示 MM-DD；日期按索引取，不能用 times.indexOf，
  //   否则跨日重复的 09:30 会被映射回第一天。
  const markStarts = new Map((props.dayMarks ?? []).map((m) => [m.start, m.date]))
  const plotWidth = Math.max((container.value?.clientWidth ?? 960) - 108, 60)
  // 窄图（观测雷达的走势卡绘图区只有 ~100px）字号降到 9px，否则 5 个字符的
  // "hh:mm" 怎么排都会撞；刻度数由 pickHourTicks 按文字宽度与像素间距决定。
  const tickFontSize = plotWidth < 300 ? 9 : 12
  const singleDayTicks = new Set(
    multi
      ? []
      : pickHourTicks(times, { plotWidth, labelWidth: tickFontSize * 3, maxTicks: 7 }),
  )
  const labelInterval = multi
    ? (index: number) => markStarts.has(index)
    : (index: number) => singleDayTicks.has(index)
  const labelFormatter = multi
    ? (_v: string, index: number) => markStarts.get(index)?.slice(5) ?? ''
    : (v: string) => v

  // tooltip 时间：带日期显示 MM-DD HH:MM，纯时间（港股/美股 tdx 源）只显示 HH:MM。
  const tooltipTime = (dt: string): string => {
    const date = /^(\d{4}-\d{2}-\d{2})/.exec(dt)?.[1]
    const hm = toHhmm(dt) || dt
    return date ? `${date.slice(5)} ${hm}` : hm
  }

  // 成交量格式化：A 股手 / 港美股股
  const fmtVolUnit = (v: number): string => {
    if (!Number.isFinite(v) || v <= 0) return '0'
    if (props.volUnitShares) {
      if (v >= 1e8) return `${(v / 1e8).toFixed(2)}亿股`
      if (v >= 1e4) return `${(v / 1e4).toFixed(2)}万股`
      return String(Math.round(v))
    }
    return fmtVol(v)
  }

  // 每点相对基准的涨跌幅（%）：分时图 hover 的核心信息，主流行情都显示
  const pcts = base > 0 ? pts.map((p) => ((p.price / base - 1) * 100)) : pts.map(() => 0)
  // 右轴涨跌幅刻度：必须与左轴价格共用**同一归一化范围**，否则同一条水平线上
  // 左轴价格和右轴百分比对不上。顶部 yMax 对应的真实百分比就是
  // (yMax-base)/base*100；旧写法 `max|pct_i|` 少了 pad 那一段，右轴被压缩，
  // 除中点外的刻度整体偏移（这正是「分时图比例」问题）。多日右轴不显示，值随意。
  const pctAxisMax = !multi && base > 0 ? ((yMax - base) / base) * 100 : 0.05

  // 多日分隔线 + 单日昨收基准线
  const markLines: Array<Record<string, unknown>> = multi
    ? (props.dayMarks ?? [])
        .filter((m) => m.start > 0)
        .map((m) => ({ xAxis: m.start - 0.5, lineStyle: { color: chartAxisColor(), type: 'dashed', width: 1 } }))
    : [{ yAxis: base, lineStyle: { color: chartText(), type: 'dashed', width: 1 } }]

  return {
    backgroundColor: 'transparent',
    animation: false,
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      formatter: (params: unknown) => {
        const arr = params as Array<{ dataIndex: number }>
        const i = arr[0]?.dataIndex ?? 0
        const p = pts[i]
        if (!p) return ''
        const pct = pcts[i]
        const color = pct >= 0 ? chartUp() : chartDown()
        const pctText = base > 0 ? `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%` : '-'
        return [
          `${tooltipTime(p.datetime)}`,
          `价 <b style="color:${color}">${fmt2(p.price)}</b>`,
          `涨跌 <b style="color:${color}">${pctText}</b>`,
          `均 ${fmt2(avgPrices[i])}`,
          `量 ${fmtVolUnit(p.vol)}`,
        ].join('<br/>')
      },
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 56, right: 52, top: 16, height: '58%' },
      { left: 56, right: 52, top: '74%', height: '20%' },
    ],
    xAxis: [
      {
        type: 'category',
        gridIndex: 0,
        data: times,
        boundaryGap: false,
        axisLabel: { show: false },
        axisTick: { show: false },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: times,
        boundaryGap: false,
        axisTick: { show: false },
        axisLabel: { interval: labelInterval, formatter: labelFormatter, hideOverlap: true, fontSize: tickFontSize },
      },
    ],
    yAxis: [
      {
        gridIndex: 0,
        min: yMin,
        max: yMax,
        axisLabel: { formatter: (v: number) => fmt2(v) },
        splitLine: { lineStyle: { color: chartAxisColor() } },
      },
      // 右轴涨跌幅（与价格轴线性对应，仅单日有意义）
      {
        gridIndex: 0,
        // grid 有两个（主图 + 成交量副图），ECharts 按 gridIndex % 2 推导轴的
        // 默认 position，gridIndex 0 会落成 'left'、正好压在价格轴上——右轴
        // 必须显式声明，否则两个轴叠在左边（grid 右边距就是给它留的位）。
        position: 'right',
        min: -pctAxisMax,
        max: pctAxisMax,
        axisLabel: {
          show: !multi && base > 0,
          formatter: (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`,
          color: chartText(),
          fontSize: 10,
        },
        splitLine: { show: false },
      },
      {
        gridIndex: 1,
        axisLabel: { show: false },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '价格',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: prices,
        showSymbol: false,
        lineStyle: { width: 1.3, color: chartAccent() },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: withAlpha(chartAccent(), 0.25) },
              { offset: 1, color: withAlpha(chartAccent(), 0.02) },
            ],
          },
        },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          data: markLines,
        },
      },
      {
        name: '均价',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: avgPrices,
        showSymbol: false,
        lineStyle: { width: 1, color: chartWarn() },
      },
      {
        name: '成交量',
        type: 'bar',
        xAxisIndex: 1,
        // yAxis 数组顺序：[0]价格(主图) [1]涨跌幅(主图右) [2]成交量(副图)。
        // 这里曾写成 1 —— 插进右轴后 1 变成了涨跌幅轴（量程仅 ±pctAxisMax），
        // 成交量值远超量程被画到图外，副图整块空白；同时 xAxis 属 grid 1 而
        // yAxis 属 grid 0 的错配会让 axisPointer.link 读到不存在的轴而抛错。
        yAxisIndex: 2,
        data: pts.map((p, i) => ({
          value: p.vol,
          itemStyle: { color: volColors[i] },
        })),
        barWidth: '60%',
      },
    ],
  }
}

function resize() {
  const w = container.value?.clientWidth ?? -1
  chart?.resize()
  // 宽度变了 = 能塞下的刻度数变了，必须重算 option（不只是拉伸画布）。
  if (w !== laidOutWidth) render()
}

// 主题切换：ECharts 主题在建图那一刻就定死了，改 CSS 变量对它无效，
// 只能 dispose 后按新主题重建（render 内已改成 initChart + 主题感知）。
useChartRedraw(() => {
  chart?.dispose()
  chart = null
  render()
})

onMounted(() => {
  render()
  window.addEventListener('resize', resize)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
  chart = null
})
// preClose 也要参与重绘：弹窗/面板里分时点常先到、报价后到，若只监听 points，
// 图表会带着「base=首点价」画出并就此定格——昨收基准线不在正中，涨跌不对称
// （正是「分时图比例」问题）。报价到达后必须按 preClose 重画。
watch(() => [props.points, props.dayMarks, props.preClose], render)
</script>

<template>
  <div ref="container" class="intraday-chart" :style="height ? { height } : undefined"></div>
</template>

<style scoped>
.intraday-chart {
  width: 100%;
  height: 440px;
}

@media (max-width: 900px) {
  .intraday-chart {
    height: 360px;
  }
}

@media (max-width: 640px) {
  .intraday-chart {
    height: 300px;
  }
}
</style>
