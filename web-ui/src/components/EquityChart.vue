<script setup lang="ts">
// 净值曲线 + 回撤双轴图（ECharts line）。
// 左轴：净值总额(total)；右轴：回撤百分比(drawdown_pct，取负值向下显示）。

import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import echarts, { chartAccent, chartAxisColor, chartWarn, initChart, useChartRedraw } from '../echarts-setup'
import { withAlpha } from '../theme'
import { fmt2 } from '../format'
import type { EquityPoint } from '../types'

const props = defineProps<{
  equity: EquityPoint[]
}>()

const container = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

function render() {
  if (!container.value || props.equity.length === 0) return
  chart ??= initChart(container.value)
  chart.setOption(buildOption(), true)
}

function buildOption(): echarts.EChartsCoreOption {
  const dates = props.equity.map((e) => e.datetime.slice(0, 10))
  const totals = props.equity.map((e) => e.total)
  // 回撤百分比：后端 drawdown_pct 为正值（如 0.05），显示为 -5% 更直观
  const drawdowns = props.equity.map((e) => -e.drawdown_pct * 100)

  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      valueFormatter: (v: number | string) => fmt2(Number(v)),
    },
    legend: { data: ['净值', '回撤%'], top: 0 },
    grid: { left: '8%', right: '8%', top: 30, bottom: 50 },
    xAxis: {
      type: 'category',
      data: dates,
      boundaryGap: false,
      axisLine: { onZero: false },
      axisLabel: { formatter: (v: string) => v },
    },
    yAxis: [
      {
        type: 'value',
        name: '净值',
        scale: true,
        position: 'left',
        splitLine: { lineStyle: { color: chartAxisColor() } },
        axisLabel: { formatter: (v: number) => fmt2(v) },
      },
      {
        type: 'value',
        name: '回撤%',
        position: 'right',
        splitLine: { show: false },
        axisLabel: { formatter: (v: number) => fmt2(v) },
      },
    ],
    dataZoom: [{ type: 'inside', start: 0, end: 100 }],
    series: [
      {
        name: '净值',
        type: 'line',
        data: totals,
        smooth: false,
        symbol: 'none',
        lineStyle: { width: 1.5, color: chartAccent() },
        areaStyle: { opacity: 0.1 },
      },
      {
        name: '回撤%',
        type: 'line',
        data: drawdowns,
        yAxisIndex: 1,
        symbol: 'none',
        lineStyle: { width: 1, color: chartWarn() },
        areaStyle: { opacity: 0.15, color: withAlpha(chartWarn(), 0.15) },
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
watch(() => props.equity, render)
</script>

<template>
  <div ref="container" class="equity-chart"></div>
</template>

<style scoped>
.equity-chart {
  width: 100%;
  height: 300px;
}
</style>
