// DataWindowBadge 的三态文案逻辑（纯计算，不渲染 DOM）。
//
// 重点锁住「宁可没有，不编造」这条底线：没有日期时不能凭空给出一个日期，
// 也不能静默消失——用户会以为功能坏了。
import { strict as assert } from 'node:assert'
import test from 'node:test'

/** 与组件内 lastDate 同逻辑：区间取右端，单日期原样。 */
function lastDateOf(coverage: string | null | undefined): string {
  const r = (coverage ?? '').trim()
  if (!r) return ''
  return r.includes('~') ? r.split('~')[1] : r
}

/** 与组件内 visible 同逻辑。 */
function isVisible(coverage: string | null | undefined, showWhenEmpty: boolean): boolean {
  return !!(coverage ?? '').trim() || showWhenEmpty
}

test('区间取右端作为截止日', () => {
  assert.equal(lastDateOf('2026-09-01~2026-12-08'), '2026-12-08')
})

test('单日期原样显示（信号雷达只给一个日期）', () => {
  assert.equal(lastDateOf('2026-12-08'), '2026-12-08')
})

test('空值不编造日期', () => {
  assert.equal(lastDateOf(''), '')
  assert.equal(lastDateOf(null), '')
  assert.equal(lastDateOf('   '), '')
})

test('无日期时：带 showWhenEmpty 才显示提示，否则整块不出现', () => {
  assert.equal(isVisible('', true), true) // 显示「未记录数据区间」
  assert.equal(isVisible('', false), false) // 没有结果时不显示
})

test('有日期时始终可见（与 showWhenEmpty 无关）', () => {
  assert.equal(isVisible('2026-12-08', false), true)
})
