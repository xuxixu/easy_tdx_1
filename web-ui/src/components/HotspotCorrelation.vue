<script setup lang="ts">
// 热点板块相关性热力图：窗口内活跃板块两两日涨跌幅 Pearson 相关。
// 红 = 同涨同跌（抱团），绿 = 跷跷板（资金轮动换手）。复用热点历史缓存，秒级出图。
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import echarts, { chartDown, chartHeatNeutral, chartUp, initChart, useChartRedraw } from '../echarts-setup'
import { escapeHtml } from '../format'
import { fetchHotspotCorrelation, formatError } from '../api'
import LoadingState from './LoadingState.vue'
import type { HotspotCorrelationResp } from '../types'

const props = defineProps<{
  boardType: 'HY' | 'GN' | 'FG' | 'HK_HY' | 'HK_GN' | 'US_HY' | 'US_GN'
  days: number
  perDay: number
}>()

const resp = ref<HotspotCorrelationResp | null>(null)
const error = ref('')
const loading = ref(false)

let poll: number | null = null
/** 请求序号守卫：await 后比对，过期响应（旧类型/旧窗口）直接丢弃。 */
let loadSeq = 0

function stopPoll() {
  if (poll !== null) {
    window.clearInterval(poll)
    poll = null
  }
}

async function load() {
  const my = ++loadSeq
  error.value = ''
  try {
    const r = await fetchHotspotCorrelation(props.boardType, props.days, props.perDay)
    // 响应已过期：不覆盖新参数的 resp、不重启构建轮询
    if (my !== loadSeq) return
    if (r.status === 'building') {
      resp.value = null
      loading.value = true
      if (poll === null) poll = window.setInterval(load, 1500)
      return
    }
    stopPoll()
    loading.value = false
    if (r.status === 'error') {
      error.value = r.error || '相关性矩阵不可用'
      return
    }
    resp.value = r
    render()
  } catch (e) {
    if (my !== loadSeq) return
    stopPoll()
    loading.value = false
    error.value = formatError(e)
  }
}

// ── 热力图渲染 ────────────────────────────────────────────────────────────────

const container = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null

function render() {
  if (!container.value || !resp.value?.boards || !resp.value.matrix) return
  const boards = resp.value.boards
  const matrix = resp.value.matrix
  const names = boards.map((b) => b.name)
  const data: Array<[number, number, number]> = []
  matrix.forEach((row, i) =>
    row.forEach((v, j) => {
      if (v !== null) data.push([i, j, v])
    }),
  )
  chart ??= initChart(container.value)
  chart.setOption(
    {
      backgroundColor: 'transparent',
      tooltip: {
        formatter: (p: { value: [number, number, number] }) => {
          const [i, j, v] = p.value
          return `${escapeHtml(names[i])} × ${escapeHtml(names[j])}<br/>相关系数 <b>${v.toFixed(2)}</b>`
        },
      },
      grid: { left: 90, top: 10, bottom: 90, right: 20 },
      xAxis: {
        type: 'category',
        data: names,
        axisLabel: { rotate: 45, fontSize: 10, interval: 0 },
      },
      yAxis: { type: 'category', data: names, axisLabel: { fontSize: 10 } },
      visualMap: {
        min: -1,
        max: 1,
        calculable: true,
        orient: 'horizontal',
        left: 'center',
        bottom: 0,
        text: ['同涨同跌', '跷跷板'],
        textStyle: { fontSize: 10 },
        inRange: { color: [chartDown(), chartHeatNeutral(), chartUp()] },
      },
      series: [
        {
          type: 'heatmap',
          data,
          label: { show: boards.length <= 12, fontSize: 9, formatter: (p: { value: [number, number, number] }) => p.value[2].toFixed(1) },
        },
      ],
    },
    true,
  )
}

function onResize() {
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
  load()
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  stopPoll()
  window.removeEventListener('resize', onResize)
  chart?.dispose()
})

watch(
  () => [props.boardType, props.days, props.perDay],
  () => {
    resp.value = null
    load()
  },
)
</script>

<template>
  <div class="corr-wrap card">
    <LoadingState
      v-if="loading"
      label="相关性热力图计算中…"
      hint="等待热点矩阵构建，若行业矩阵已构建则为秒级"
    />
    <div v-else-if="error" class="corr-hint up">{{ error }}</div>
    <div v-else-if="resp && (resp.boards?.length ?? 0) < 2" class="corr-hint dim">窗口内活跃板块不足 2 个，无法计算相关性</div>
    <div v-else ref="container" class="corr-chart"></div>
  </div>
</template>

<style scoped>
.corr-wrap {
  padding: 8px;
}
.corr-chart {
  height: 520px;
}
.corr-hint {
  padding: 40px 0;
  text-align: center;
  font-size: 12px;
}
</style>
