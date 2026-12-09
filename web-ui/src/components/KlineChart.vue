<script setup lang="ts">
// K线主图 + 买卖点标注（ECharts candlestick + markPoint）。
// 核心难点：把 trades 的 datetime 对齐到 K线时间轴——按 datetime 字符串建 index map。

import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import echarts, {
  chartAxisColor,
  chartDown,
  chartKlineColors,
  chartUp,
  initChart,
  useChartRedraw,
} from '../echarts-setup'
import { fmt2, fmtAmount, fmtVol } from '../format'
import type { Bar, Trade } from '../types'

const props = defineProps<{
  bars: Bar[]
  trades: Trade[]
}>()

const container = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

function render() {
  if (!container.value || props.bars.length === 0) return
  chart ??= initChart(container.value)
  chart.setOption(buildOption(), true)
}

/** 构建 ECharts 配置。trades 的 datetime 对齐到 K线 index。 */
function buildOption(): echarts.EChartsCoreOption {
  // 用完整 datetime 做 index key（避免分钟线 slice(0,10) 把同日 bar 折叠）。
  // datetime 已由 api.ts 归一化为 "YYYY-MM-DDTHH:MM:SS" 格式。
  const keys = props.bars.map((b) => b.datetime)
  const keyIndex = new Map<string, number>()
  keys.forEach((k, i) => keyIndex.set(k, i))

  // x 轴显示：日线只显示日期 YYYY-MM-DD，分钟线显示 MM-DD HH:mm。
  // 判断分钟线：datetime 有非零时分秒（日线归一化后是 T00:00:00）。
  // 不能用 length > 10 判断——日线带 T00:00:00 后缀长度也是 19。
  const isIntraday = keys.some((k) => {
    const time = k.slice(11, 19) // HH:MM:SS 部分
    return time && time !== '00:00:00'
  })
  const dates = keys.map((k) => (isIntraday ? k.replace('T', ' ').slice(5, 16) : k.slice(0, 10)))

  const ohlc = props.bars.map((b) => [b.open, b.close, b.low, b.high])
  const vols = props.bars.map((b) => ({
    value: b.vol,
    itemStyle: { color: b.close >= b.open ? chartUp() : chartDown() },
  }))
  const colors = chartKlineColors()
  const start = Math.max(0, 100 - (120 / props.bars.length) * 100)

  // 买卖点 markPoint：按 trade.datetime 查 K线 index，price 定位 y 轴。
  // 注意：回测引擎的 trades datetime 目前是日线精度（YYYY-MM-DDT00:00:00），
  // 分钟线回测时可能无法精确对齐到具体分钟 bar——这是引擎层限制，前端做容错。
  const markPoints: Array<{
    name: string
    coord: [number, number]
    itemStyle: { color: string }
    symbol: string
    symbolSize: number
  }> = []
  for (const t of props.trades) {
    if (t.rejected) continue
    // 归一化 trade datetime 与 bar key 同格式
    const tKey = t.datetime.slice(0, 19).replace(' ', 'T')
    let idx = keyIndex.get(tKey)
    if (idx === undefined) {
      // 引擎 trade 精度不足（日线回测分钟线场景）：退回按日期首根 bar 匹配
      const dayPrefix = tKey.slice(0, 10)
      idx = keys.findIndex((k) => k.startsWith(dayPrefix))
      if (idx === -1) continue
    }
    const isBuy = t.direction === 'BUY'
    markPoints.push({
      name: t.direction,
      coord: [idx, t.price],
      itemStyle: { color: isBuy ? chartUp() : chartDown() },
      symbol: isBuy ? 'triangle' : 'pin',
      symbolSize: 14,
    })
  }

  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      formatter: (params: unknown) => {
        const arr = params as Array<{ dataIndex: number }>
        if (!arr.length) return ''
        const i = arr[0].dataIndex
        const b = props.bars[i]
        if (!b) return ''
        const key = keys[i]
        const intraday = key.length > 13 && key.slice(11, 16) !== '00:00'
        const headDate = intraday ? key.slice(0, 16).replace('T', ' ') : key.slice(0, 10)
        const prevClose = i > 0 ? props.bars[i - 1].close : b.open
        const pct = prevClose > 0 ? (b.close / prevClose - 1) * 100 : null
        const color = b.close >= b.open ? chartUp() : chartDown()
        const pctText = pct === null ? '-' : `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`
        return [
          `<b>${headDate}</b>`,
          `开 <span style="color:${color}">${fmt2(b.open)}</span>　高 <span style="color:${color}">${fmt2(b.high)}</span>`,
          `低 <span style="color:${color}">${fmt2(b.low)}</span>　收 <b style="color:${color}">${fmt2(b.close)}</b>`,
          `涨跌 <b style="color:${color}">${pctText}</b>　量 ${fmtVol(b.vol)}　额 ${fmtAmount(b.amount)}`,
        ].join('<br/>')
      },
    },
    legend: { data: ['K线', '成交量'], top: 0 },
    grid: [
      { left: 56, right: 16, top: 24, height: '58%' },
      { left: 56, right: 16, top: '74%', height: '14%' },
    ],
    xAxis: [
      {
        type: 'category',
        gridIndex: 0,
        data: dates,
        boundaryGap: true,
        axisLine: { onZero: false },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
      },
      {
        type: 'category',
        gridIndex: 1,
        data: dates,
        boundaryGap: true,
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: {
          color: colors.muted,
          fontSize: 10,
          hideOverlap: true,
          formatter: (v: string) => v,
        },
      },
    ],
    yAxis: [
      {
        gridIndex: 0,
        scale: true,
        splitLine: { lineStyle: { color: chartAxisColor(), opacity: 0.65 } },
        axisLabel: { color: colors.muted, fontSize: 10, formatter: (v: number) => fmt2(v) },
      },
      { gridIndex: 1, axisLabel: { show: false }, splitLine: { show: false } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], bottom: 6, height: 14, start, end: 100 },
    ],
    series: [
      {
        name: 'K线',
        type: 'candlestick',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: ohlc,
        itemStyle: {
          color: 'transparent',
          color0: chartDown(),
          borderColor: chartUp(),
          borderColor0: chartDown(),
        },
        markPoint: {
          data: markPoints,
          label: { show: false },
        },
      },
      {
        name: '成交量',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: vols,
        barWidth: '60%',
      },
    ],
  }
}

function resize() {
  chart?.resize()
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
watch(() => [props.bars, props.trades], render)
</script>

<template>
  <div ref="container" class="kline-chart"></div>
</template>

<style scoped>
.kline-chart {
  width: 100%;
  height: 420px;
}

@media (max-width: 900px) {
  .kline-chart {
    height: 360px;
  }
}

@media (max-width: 640px) {
  .kline-chart {
    height: 300px;
  }
}
</style>
