<script setup lang="ts">
// 数据窗口徽标：标明「这一页算出来的结论，基于哪一段行情」。
//
// 三种状态，一个组件表达完：
//   正常   : 数据至 2026-12-08
//   已过期 : 数据至 2026-12-08 · 输入已变  ← 跑完之后又改了日期/K线
//   无日期 : 未记录数据区间               ← 行情没有日期字段时，如实说明，不编造
//
// 最后一态最容易被做错：静默不显示会让用户以为功能坏了，编一个日期更是害人。
// 这里选择「明说没有」，并在 title 里给出原因。
//
// ⚠ 全站唯一实现，勿复制。新增吃行情的页面请复用本组件，
//   并先读约定: docs/web-data-window.md（冻结时机 / 过期判定 / 不编造日期）。
import { computed } from "vue"

const props = defineProps<{
  /** 数据起止（起~止 或 单日期），如 2026-09-01~2026-12-08 */
  coverage?: string | null
  /** 根数说明，如 1287 根 */
  bars?: string | null
  /** 当前输入是否已偏离这份结果所用的数据（true = 结果可能过期） */
  stale?: boolean
  /** coverage 为空时是否仍要显示（显示为「未记录数据区间」） */
  showWhenEmpty?: boolean
  /** 数据来源一句话 */
  source?: string
}>()

const range = computed(() => props.coverage?.trim() || "")
/** 展示用的截止日：区间取右端，单日期就原样显示。 */
const lastDate = computed(() => {
  const r = range.value
  if (!r) return ""
  return r.includes("~") ? r.split("~")[1] : r
})

const visible = computed(() => !!range.value || !!props.showWhenEmpty)

const title = computed(() => {
  const parts = [props.source ?? "行情来自通达信协议实时取数（不读本地 vipdoc）"]
  if (range.value) {
    parts.push("本次数据区间：" + range.value)
  } else {
    parts.push("这份结果没有可识别的日期字段（例如手工构造的 K 线），因此不显示数据区间——不编造日期。")
  }
  if (props.bars) parts.push("样本：" + props.bars)
  if (props.stale) {
    parts.push("当前输入已与这份结果所用的数据不一致，结果可能过期，请重新运行。")
  }
  return parts.join("\n")
})
</script>

<template>
  <span v-if="visible" class="data-window" :class="{ stale }" :title="title">
    <i class="dw-dot" />
    <template v-if="range">数据至 {{ lastDate }}</template>
    <template v-else>未记录数据区间</template>
    <span v-if="bars && range" class="dw-bars">· {{ bars }}</span>
    <span v-if="stale" class="dw-stale">· 输入已变</span>
  </span>
</template>

<style scoped>
/* 中性色：只陈述事实；过期态才转橙提醒（那是需要用户动作的状态） */
.data-window {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--bg-hover);
  color: var(--text-muted);
  font-size: var(--fs-xs);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.data-window.stale {
  color: var(--warn);
  border-color: var(--warn-line);
  background: var(--warn-soft);
}
.dw-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}
.data-window.stale .dw-dot {
  background: var(--warn);
}
.dw-bars,
.dw-stale {
  color: var(--text-dim);
}
.data-window.stale .dw-stale {
  color: var(--warn);
}
</style>