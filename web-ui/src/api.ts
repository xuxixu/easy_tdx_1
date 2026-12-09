// 后端 API 封装。统一 fetch + 错误处理，返回类型化结果。
// 开发期通过 vite proxy 走 /api（同源），生产期由 FastAPI 同源托管。

import type {
  ApiError,
  AppMeta,
  BacktestRequest,
  BacktestResult,
  Bar,
  BoardFundDay,
  BoardOverviewResp,
  BoardRow,
  Category,
  CcpmProductsResponse,
  CcpmRankResponse,
  DataFrameResponse,
  FormulaValidateResponse,
  FutuConfigUpdate,
  FutuStatus,
  FutuTestResult,
  HotspotCorrelationResp,
  HotspotResp,
  KlineOptionRequest,
  KlineOptionResponse,
  LimitUpEcologyResp,
  LimitUpHistoryRow,
  LlmChatResponse,
  LlmChatContext,
  LlmHistoryResponse,
  LlmConfigResponse,
  LlmConfigUpdate,
  LlmTestResult,
  MarketSessionInfo,
  MarketStat,
  MinutePoint,
  MultiStrategyBacktestRequest,
  OptimizeAllBacktestRequest,
  OptimizeBacktestRequest,
  PortfolioBacktestRequest,
  RankRow,
  SavedStrategy,
  SavedStrategyCreate,
  SavedStrategyListResponse,
  SecurityQuote,
  SentimentHistoryResp,
  SentimentTodayResp,
  ServerHostInfo,
  ServerHostListResponse,
  ServerSwitchResult,
  SignalScanRequest,
  SignalScanResult,
  StrategiesResponse,
  TaskListResponse,
  TaskState,
  TaskSubmitResponse,
  WatchlistResponse,
  WatchlistReturnsResponse,
} from './types'

const BASE = '/api/v1'

/**
 * 可被 AbortSignal 中断的等待。
 *
 * 本模块由 `src/__tests__/api.test.ts` 通过 Node 的类型剥离直接加载，因此
 * 这里不引入 `./utils/asyncGuard`（Node 的 ESM 解析要求显式扩展名，无扩展名
 * 相对导入会 ERR_MODULE_NOT_FOUND）。逻辑与 asyncGuard.sleep 一致。
 */
function sleepAbortable(ms: number, signal?: AbortSignal): Promise<boolean> {
  return new Promise((resolve) => {
    if (signal?.aborted) {
      resolve(true)
      return
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve(false)
    }, ms)
    function onAbort() {
      clearTimeout(timer)
      resolve(true)
    }
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/** 把未知错误格式化为用户可读的消息（网络错误给友好提示）。 */
export function formatError(e: unknown): string {
  if (e instanceof TypeError && e.message.includes('fetch')) {
    return '网络错误：无法连接后端服务，请确认 easy-tdx serve 已启动'
  }
  return e instanceof Error ? e.message : String(e)
}

/** 把 Response 解析为 ApiError 抛出（后端统一错误格式 {error, detail}）。 */
async function throwError(resp: Response): Promise<never> {
  let detail = `${resp.status} ${resp.statusText}`
  try {
    const body = (await resp.json()) as ApiError
    if (body?.detail) {
      // Pydantic 校验失败（422）时 detail 是数组而非字符串，直接赋值会显示 [object Object]
      detail =
        typeof body.detail === 'string'
          ? body.detail
          : Array.isArray(body.detail)
            ? body.detail
                .map((d) => (d as { msg?: string }).msg ?? JSON.stringify(d))
                .join('；')
            : JSON.stringify(body.detail)
    }
  } catch {
    // 非 JSON 错误体，用 statusText
  }
  throw new Error(detail)
}

/** 枚举预置策略 + 参数 schema。 */
export async function fetchStrategies(): Promise<StrategiesResponse> {
  const resp = await fetch(`${BASE}/backtest/strategies`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as StrategiesResponse
}

/**
 * 按标的取 K 线行情（OHLCV）。
 *
 * 后端 /bars 单次最多 800 根。当 startDate 到 endDate 跨度超过 800 根时，
 * 自动分页拉取（start=0, 800, 1600...）拼接，直到覆盖 startDate 或达上限。
 * 可选 startDate/endDate 对结果做闭区间过滤（ISO 日期字符串，如 "2024-01-01"）。
 */
const MAX_PAGES = 12 // 翻页上限：12 × 800 = 9600 根，覆盖上证指数全部历史（1990-12 上市）

export async function fetchBars(
  market: string,
  code: string,
  category: Category,
  startDate?: string,
  endDate?: string,
  count = 800,
): Promise<Bar[]> {
  const perPage = Math.min(Math.max(count || 800, 1), 800)
  let allBars: Bar[] = []
  for (let page = 0; page < MAX_PAGES; page++) {
    const params = new URLSearchParams({
      market,
      code,
      category,
      count: String(perPage),
      start: String(page * perPage),
    })
    const resp = await fetch(`${BASE}/bars?${params}`)
    if (!resp.ok) await throwError(resp)
    const body = (await resp.json()) as { data: Record<string, unknown>[] }
    const pageBars = body.data.map((row) => normalizeBar(row))
    if (pageBars.length === 0) break // 无更多数据

    allBars = allBars.concat(pageBars)

    // 若已覆盖到 startDate（本页最早一根 ≤ startDate），停止翻页。
    // 页内升序：首根才是本页最早（此前取末根=最新根，判断恒假，每个带
    // startDate 的请求都多翻一页）
    if (startDate && pageBars.length > 0) {
      const oldest = pageBars[0].datetime.slice(0, 10)
      if (oldest <= startDate) break
    }
    // 不足单页说明已到数据起点
    if (pageBars.length < perPage) break
  }

    // 按日期范围过滤（闭区间）
    let bars = allBars
    if (startDate) bars = bars.filter((b) => b.datetime.slice(0, 10) >= startDate)
    if (endDate) bars = bars.filter((b) => b.datetime.slice(0, 10) <= endDate)
    // 翻页拼接后按时间正序排序：每页内部是正序，但页间是逆序
    // （page1=最新段，page2=更旧段），concat 后需排序保证整体正序，
    // 否则引擎/图表只正确处理第一页的数据。
    bars.sort((a, b) => a.datetime.localeCompare(b.datetime))
    return bars
}

/** 把后端 bars 的单条记录归一化为统一 Bar（datetime 字段）。 */
function normalizeBar(row: Record<string, unknown>): Bar {
  const raw = (row.datetime ?? row.date) as string | undefined
  if (!raw) throw new Error('行情数据缺少 datetime/date 字段')
  return {
    datetime: raw.slice(0, 19).replace(' ', 'T'),
    open: Number(row.open),
    high: Number(row.high),
    low: Number(row.low),
    close: Number(row.close),
    vol: Number(row.vol),
    amount: Number(row.amount),
    // 数据源透传（tdx/ak/sina/qq），K线面板据此展示实时/延时/快照徽标
    source: typeof row.source === 'string' ? row.source : undefined,
  }
}

/** 同步回测（内联 OHLCV，快速）。 */
export async function runBacktest(req: BacktestRequest): Promise<BacktestResult> {
  const resp = await fetch(`${BASE}/backtest/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as BacktestResult
}

/** 提交后台回测任务，返回 task_id。 */
export async function submitBacktestTask(req: BacktestRequest): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交 Walk-Forward 样本外验证后台任务（v1.27，n_windows 默认 7）。 */
export async function submitWalkforwardTask(
  req: BacktestRequest,
  nWindows = 7,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/wf/run/async?n_windows=${nWindows}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交一条龙评估后台任务（回测+WF+适配性+评分+基准对比，v1.27）。 */
export async function submitEvaluateTask(
  req: BacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/evaluate/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交组合回测后台任务，返回 task_id。 */
export async function submitPortfolioTask(
  req: PortfolioBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/portfolio/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交组合级 Walk-Forward 样本外验证后台任务（n_windows 默认 7）。 */
export async function submitPortfolioWalkforwardTask(
  req: PortfolioBacktestRequest,
  nWindows = 7,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/portfolio/wf/run/async?n_windows=${nWindows}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交组合级一条龙评估后台任务（组合回测+WF+适配性+评分+基准对比）。 */
export async function submitPortfolioEvaluateTask(
  req: PortfolioBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/portfolio/evaluate/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交多策略组合回测后台任务（资金分仓），返回 task_id。 */
export async function submitMultiStrategyTask(
  req: MultiStrategyBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/multi-strategy/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交多策略组合级 Walk-Forward 样本外验证后台任务（n_windows 默认 7）。 */
export async function submitMultiStrategyWalkforwardTask(
  req: MultiStrategyBacktestRequest,
  nWindows = 7,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/multi-strategy/wf/run/async?n_windows=${nWindows}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交多策略组合级一条龙评估后台任务（组合回测+WF+适配性+评分+基准对比）。 */
export async function submitMultiStrategyEvaluateTask(
  req: MultiStrategyBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/multi-strategy/evaluate/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交参数网格寻优后台任务，返回 task_id。 */
export async function submitOptimizeTask(
  req: OptimizeBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/optimize/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 提交「一键寻优所有策略」后台任务，返回 task_id。 */
export async function submitOptimizeAllTask(
  req: OptimizeAllBacktestRequest,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/optimize-all/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 查询后台任务状态（轮询用）。 */
export async function fetchTask(taskId: string, signal?: AbortSignal): Promise<TaskState> {
  const resp = await fetch(`${BASE}/backtest/tasks/${taskId}`, { signal })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskState
}

/** 列出最近任务摘要（供对比页选择）。 */
export async function fetchTaskList(limit = 20): Promise<TaskListResponse> {
  const resp = await fetch(`${BASE}/backtest/tasks?limit=${limit}`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskListResponse
}

/** 删除一个已终态的后台任务（运行中 409 拒绝）。 */
export async function deleteTask(taskId: string): Promise<{ ok: boolean; task_id: string }> {
  const resp = await fetch(`${BASE}/backtest/tasks/${taskId}`, { method: 'DELETE' })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as { ok: boolean; task_id: string }
}

/**
 * 提交后台任务并轮询直到 done/failed。
 * @param req 回测请求
 * @param onPoll 每次轮询回调（可选，用于更新 UI 进度）
 * @param intervalMs 轮询间隔（默认 300ms）
 * @param timeoutMs 总超时（默认 120s）
 */
export async function runBacktestWithPolling(
  req: BacktestRequest,
  onPoll?: (state: TaskState) => void,
  intervalMs = 300,
  timeoutMs = 120_000,
): Promise<TaskState> {
  const { task_id } = await submitBacktestTask(req)
  const start = Date.now()
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const state = await fetchTask(task_id)
    onPoll?.(state)
    if (state.status === 'done' || state.status === 'failed') return state
    if (Date.now() - start > timeoutMs) {
      throw new Error(`回测任务超时（${timeoutMs / 1000}s）`)
    }
    await new Promise((r) => setTimeout(r, intervalMs))
  }
}

// ── 策略库（已保存策略）──────────────────────────────────────────────────────

/** 提交「信号雷达」一键扫描后台任务，返回 task_id。 */
export async function submitSignalScanTask(
  req: SignalScanRequest = {},
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/backtest/signal-scan/run/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/**
 * 提交信号扫描并轮询直到 done/failed。
 *
 * 与 runBacktestWithPolling 的区别：扫描要在请求内逐标的取行情（提交本身
 * 就可能耗时数十秒），且标的较多时总时长可能超过 2 分钟，故默认 300s 超时。
 */
export async function runSignalScanWithPolling(
  req: SignalScanRequest = {},
  onPoll?: (state: TaskState) => void,
  intervalMs = 500,
  timeoutMs = 300_000,
  signal?: AbortSignal,
): Promise<TaskState> {
  const { task_id } = await submitSignalScanTask(req)
  const start = Date.now()
  // eslint-disable-next-line no-constant-condition
  while (true) {
    // 支持调用方中止：扫描可能耗时数分钟，组件卸载后必须能停掉轮询，
    // 否则会持续打 HTTP 并往已卸载组件的 ref 里写结果。
    if (signal?.aborted) throw new DOMException('信号扫描已取消', 'AbortError')
    const state = await fetchTask(task_id)
    onPoll?.(state)
    if (state.status === 'done' || state.status === 'failed') return state
    if (Date.now() - start > timeoutMs) {
      throw new Error(`信号扫描超时（${timeoutMs / 1000}s），可稍后重试或减小窗口`)
    }
    await new Promise((r) => setTimeout(r, intervalMs))
    if (signal?.aborted) throw new DOMException('信号扫描已取消', 'AbortError')
  }
}

/** 断言任务结果为信号扫描结果（类型收窄用）。 */
export function asSignalScanResult(state: TaskState): SignalScanResult {
  if (state.status === 'failed') throw new Error(state.error || '信号扫描失败')
  const result = state.result as SignalScanResult | null
  if (!result || !Array.isArray(result.rows)) {
    throw new Error('信号扫描结果格式异常（缺少 rows）')
  }
  return result
}

/** 列出全部已保存策略（按创建时间倒序）。 */
export async function fetchSavedStrategies(): Promise<SavedStrategyListResponse> {
  const resp = await fetch(`${BASE}/strategies`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as SavedStrategyListResponse
}

/** 查看单条已保存策略。 */
export async function fetchSavedStrategy(id: string): Promise<SavedStrategy> {
  const resp = await fetch(`${BASE}/strategies/${id}`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as SavedStrategy
}

/** 保存一条策略（含当时的标的上下文与成绩快照）。 */
export async function saveStrategy(req: SavedStrategyCreate): Promise<SavedStrategy> {
  const resp = await fetch(`${BASE}/strategies`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as SavedStrategy
}

/** 删除一条已保存策略。 */
export async function deleteSavedStrategy(id: string): Promise<void> {
  const resp = await fetch(`${BASE}/strategies/${id}`, { method: 'DELETE' })
  if (!resp.ok) await throwError(resp)
}

/** 部分更新一条已保存策略（名称 / 策略类型 / 参数 / 备注 / 标签 / 上下文）。 */
export async function updateSavedStrategy(
  id: string,
  patch: Record<string, unknown>,
): Promise<SavedStrategy> {
  const resp = await fetch(`${BASE}/strategies/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as SavedStrategy
}

// ── 服务器设置 ──────────────────────────────────────────────────────────────

/** 列出所有候选通达信服务器 + 当前使用的 host（不含延迟，需点测速）。 */
export async function fetchServerHosts(): Promise<ServerHostListResponse> {
  const resp = await fetch(`${BASE}/server/hosts`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as ServerHostListResponse
}

/** 并发测速全部（或指定）host，返回延迟和可达性。 */
export async function testServerHosts(hosts?: string[]): Promise<ServerHostInfo[]> {
  const resp = await fetch(`${BASE}/server/test`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hosts: hosts ?? null }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as ServerHostInfo[]
}

/** 切换到指定 host（热重连，无需重启服务）。 */
export async function switchServerHost(host: string): Promise<ServerSwitchResult> {
  const resp = await fetch(`${BASE}/server/switch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ host }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as ServerSwitchResult
}

/** 应用元信息（版本号，品牌区展示）。失败返回空串，由调用方决定是否显示。 */
export async function fetchMeta(): Promise<AppMeta> {
  try {
    const resp = await fetch(`${BASE}/meta`)
    if (!resp.ok) return { version: '' }
    return (await resp.json()) as AppMeta
  } catch {
    return { version: '' }
  }
}

// ── 港股 / 美股（扩展市场）────────────────────────────────────────────────────

/** 一个港美股标的（自带市场标识）。 */
export interface OverseasSymbol {
  symbol: string
  market: string
  code: string
  name: string
  /** 通达信扩展市场 int（港股 31/48/49/27/98，美股 74）。 */
  ex_market: number
  /** 子市场中文名，如「主板」「创业板」；美股为空串。 */
  sub_market: string
  category: number
}

export interface OverseasMeta {
  default_market: string
  markets: Record<string, MarketMetaRow>
  ex_markets: Record<string, { value: number; label: string }[]>
}

export interface MarketMetaRow {
  label: string
  currency: string
  currency_label: string
  available: boolean
  symbol_count?: number | null
  unavailable_reason?: string
}

/** 拉取全市场元信息（顶栏市场切换器渲染用）。失败抛错，由调用方兜底。 */
export async function fetchOverseasMeta(): Promise<OverseasMeta> {
  const resp = await fetch(`${BASE}/overseas/meta`)
  if (!resp.ok) throw new Error(`市场元信息不可用 (HTTP ${resp.status})`)
  return (await resp.json()) as OverseasMeta
}

/**
 * 搜索港股 / 美股标的。
 *
 * 走服务端索引（`~/.easy_tdx/cache/`，12h TTL），不是全量拉回来在前端过滤——
 * 美股 1.3 万只每次输入都拉一遍会把服务器打爆。
 */
export async function searchOverseasSymbols(
  market: string,
  keyword: string,
  limit = 30,
): Promise<{ market: string; label: string; total: number; count: number; data: OverseasSymbol[] }> {
  const qs = new URLSearchParams({ market, limit: String(limit) })
  if (keyword) qs.set('keyword', keyword)
  const resp = await fetch(`${BASE}/overseas/symbols?${qs}`)
  if (!resp.ok) throw new Error(`标的搜索失败 (HTTP ${resp.status})`)
  return (await resp.json()) as {
    market: string
    label: string
    total: number
    count: number
    data: OverseasSymbol[]
  }
}

/** 一只榜单行（自带市场标识）。 */
export interface RankEntry {
  market: string
  code: string
  name: string
  close: number | null
  pre_close: number | null
  change_pct: number | null
  amount: number | null
  vol: number | null
  ex_market: number
}

export interface OverseasRank {
  status: 'building' | 'ready'
  progress?: string
  market?: string
  label?: string
  total?: number
  up?: number
  down?: number
  flat?: number
  gainers?: RankEntry[]
  losers?: RankEntry[]
  by_amount?: RankEntry[]
  /** 成交量 Top30（v1.33+，老后端缺省，前端判空降级）。 */
  by_vol?: RankEntry[]
  /** 全市场涨跌分布（22 桶，与 A 股看板 BUCKETS 同口径；老后端缺省）。 */
  dist_counts?: number[]
  dist_total?: number
  dist_gt5?: number
  dist_lt5?: number
}

/**
 * 港股 / 美股全市场榜单。
 *
 * 后端全量翻页港股约 20 秒、美股约 70 秒，首次返回 building，
 * 调用方轮询直到 ready（快照缓存 5 分钟）。
 */
export async function fetchOverseasRank(market: string): Promise<OverseasRank> {
  const resp = await fetch(`${BASE}/overseas/rank?${new URLSearchParams({ market })}`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as OverseasRank
}

// ── 行情终端 ────────────────────────────────────────────────────────────────

/** 批量拉实时五档（REST 一次性；持续刷新走 SSE，见 stores/quotes.ts）。
 *  注意：后端路由是 POST /quotes（market router 挂在 /api/v1 前缀下）。 */
export async function fetchQuotes(symbols: Array<{ market: string; code: string }>): Promise<SecurityQuote[]> {
  const resp = await fetch(`${BASE}/quotes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ stocks: symbols }),
  })
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  return body.data.map(normalizeQuote)
}

/** 后端 quotes 行 → SecurityQuote（补 symbol 键；数值列容错 null）。 */
function normalizeQuote(row: Record<string, unknown>): SecurityQuote {
  const market = marketToken(String(row.market ?? ''))
  const code = String(row.code ?? '')
  const num = (v: unknown): number | null => {
    const n = Number(v)
    return v == null || Number.isNaN(n) ? null : n
  }
  const q = { ...row } as Record<string, unknown>
  q.market = market
  q.symbol = `${market}${code}`
  // 扩展市场（港美股）报价列叫 close，标准协议叫 price——统一成 price，
  // 否则自选页/个股弹窗的现价整列显示 "-"。
  if (q.price == null && q.close != null) q.price = q.close
  for (const k of Object.keys(q)) {
    if (k === 'symbol' || k === 'market' || k === 'code' || k === 'server_time') continue
    q[k] = num(q[k])
  }
  return q as unknown as SecurityQuote
}

/**
 * market 原始值 → 前端市场令牌。
 *
 * 后端三条协议栈的 market 列口径不一：标准协议是 Market 枚举名（SH），
 * 扩展市场是 int（74=美股，31/48/49/27/98=港股，0/1/2=A股），
 * 板块接口是 70（港美股板块）或 1（A股板块）。
 * 不归一的话美股 symbol 会拼成 "74AAPL"，自选页按 "USAAPL" 查不到，
 * 现价整列显示 "-"。
 */
export function marketToken(raw: string): string {
  const s = raw.trim().toUpperCase()
  if (s === '74') return 'US'
  if (s === '31' || s === '48' || s === '49' || s === '27' || s === '98') return 'HK'
  if (s === '0') return 'SZ'
  if (s === '1') return 'SH'
  if (s === '2') return 'BJ'
  // "Market.SH" 这类枚举字符串只取冒号/点后的名字
  const base = s.split('.').pop() ?? s
  return base === 'SH' || base === 'SZ' || base === 'BJ' || base === 'HK' || base === 'US'
    ? base
    : s
}

/** 全市场涨跌统计（涨/跌/平/涨停/跌停家数 + 总成交）。 */
export async function fetchMarketStat(): Promise<MarketStat> {
  const resp = await fetch(`${BASE}/market/stat`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  const row = body.data[0] ?? {}
  const num = (v: unknown): number => Number(v ?? 0)
  return {
    up_count: num(row.up_count),
    down_count: num(row.down_count),
    neutral_count: num(row.neutral_count),
    suspended_count: num(row.suspended_count),
    total_count: num(row.total_count),
    total_amount: num(row.total_amount),
    total_volume: num(row.total_volume),
    total_market_cap: num(row.total_market_cap),
    limit_up_count: num(row.limit_up_count),
    limit_down_count: num(row.limit_down_count),
  }
}

/**
 * 分时（价格 + 每分钟量）。
 *
 * `date`（YYYYMMDD）仅对外盘生效：美股盘前当天只有 1 根残留快照时，传上一
 * 交易日可取回完整分时用于兜底展示。不传 = 取当日（现状）。
 */
export async function fetchMinute(
  market: string,
  code: string,
  date?: number,
): Promise<MinutePoint[]> {
  const params = new URLSearchParams({ market, code })
  if (date !== undefined) params.set('date', String(date))
  const resp = await fetch(`${BASE}/minute?${params}`)
  if (!resp.ok) await throwError(resp)
  return toMinutePoints((await resp.json()) as DataFrameResponse)
}

/** 历史某日分时（date: YYYYMMDD 整数，如 20260829）。 */
export async function fetchHistoryMinute(
  market: string,
  code: string,
  date: number,
): Promise<MinutePoint[]> {
  const params = new URLSearchParams({ market, code, date: String(date) })
  const resp = await fetch(`${BASE}/minute/history?${params}`)
  if (!resp.ok) await throwError(resp)
  return toMinutePoints((await resp.json()) as DataFrameResponse)
}

/**
 * 可选数值列：缺列/空串/NaN 一律返回 undefined。
 *
 * 不补 0——均价、昨收补成 0 会被下游当成"真实值 0"（均价线贴地、y 轴基准塌到 0），
 * 比缺值更误导；缺值让调用方走自己的兜底（本地算均价 / 取首价当基准）。
 */
function optNum(v: unknown): number | undefined {
  if (v === null || v === undefined || v === '') return undefined
  const n = Number(v)
  return Number.isFinite(n) ? n : undefined
}

/** /minute 与 /minute/history 的 data[] 同形，统一归一（少一处映射就少一处漂移）。 */
function toMinutePoints(body: DataFrameResponse): MinutePoint[] {
  return body.data.map((row) => ({
    datetime: String(row.datetime ?? ''),
    price: Number(row.price ?? 0),
    vol: Number(row.vol ?? 0),
    avg_price: optNum(row.avg_price),
    pre_close: optNum(row.pre_close),
  }))
}

/**
 * 分时序列自带的昨收（取屏幕上第一个有效值）。
 *
 * 美股/港股 /minute 的行内已含 pre_close，且与分时点**同量级**——用它当 y 轴对称
 * 基准，就不必再为这一件事多打一次 /quotes（尤其是 ETF 代理渲染指数分时的场景）。
 */
export function firstPreClose(points: MinutePoint[]): number | null {
  for (const p of points) {
    if (p.pre_close !== undefined && p.pre_close > 0) return p.pre_close
  }
  return null
}

/** 指数日 K（/bars/index；指数代码在个股接口可能返回空，用它兜底）。 */
export async function fetchIndexBars(
  market: string,
  code: string,
  count = 250,
  category = 'DAY',
): Promise<Bar[]> {
  const params = new URLSearchParams({ market, code, category, count: String(count) })
  const resp = await fetch(`${BASE}/bars/index?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  return body.data.map((row) => ({
    datetime: String(row.datetime ?? row.date ?? '').slice(0, 19).replace(' ', 'T'),
    open: Number(row.open),
    high: Number(row.high),
    low: Number(row.low),
    close: Number(row.close),
    vol: Number(row.vol),
    amount: Number(row.amount ?? 0),
  }))
}

/** 板块列表（MAC 协议；CHANGE_PCT 排序时涨跌幅 = price/pre_close - 1 自行计算）。 */
export async function fetchBoards(boardType = 'HY', count = 60): Promise<BoardRow[]> {
  const params = new URLSearchParams({ board_type: boardType, count: String(count) })
  const resp = await fetch(`${BASE}/board-mac/list?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  return body.data.map((row) => {
    const r = { ...row }
    const price = Number(r.price ?? 0)
    const pre = Number(r.pre_close ?? 0)
    r.change_pct = pre > 0 ? (price / pre - 1) * 100 : Number(r.change_pct ?? 0)
    return r as BoardRow
  })
}

/** 板块总览（服务端一次归并当日涨跌幅 + 涨速 + 多周期涨幅，15s 缓存）。
 *  当日涨跌幅后端已按 price/pre_close-1 计算；未请求/缺失的周期指标为 null。 */
export async function fetchBoardOverview(
  boardType: string,
  metrics = 'SPEED,CHANGE_3D,CHANGE_5D,CHANGE_20D,YTD',
): Promise<BoardOverviewResp> {
  const params = new URLSearchParams({ board_type: boardType, metrics })
  const resp = await fetch(`${BASE}/board-mac/overview?${params}`)
  if (!resp.ok) await throwError(resp)
  // 后端 DictResponse 包装为 {data: {...}}，这里解包
  const body = (await resp.json()) as { data: BoardOverviewResp }
  return body.data
}

/** 市场热点滚动（交易日×板块涨跌矩阵 + 每日排名）。
 *  首次请求某板块类型时后端后台构建，返回 status=building（附 progress），
 *  前端 ~1s 轮询直至 ready；构建失败 status=error 稳定返回，retry=true 重建。 */
export async function fetchBoardHotspot(
  boardType: string,
  days: number,
  mode: 'top' | 'bottom',
  perDay = 5,
  retry = false,
): Promise<HotspotResp> {
  const params = new URLSearchParams({
    board_type: boardType,
    days: String(days),
    mode,
    per_day: String(perDay),
  })
  if (retry) params.set('retry', 'true')
  const resp = await fetch(`${BASE}/board-mac/hotspot?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: HotspotResp }
  return body.data
}

/** 排行榜（MAC 排行行情）。
 *  MAC 协议价格列是 close（无 price/change_pct），这里统一归一化为
 *  price/change_pct，渲染端不再做多候选探测。sortBy 对应后端 SortType。 */
export async function fetchRankList(
  sortOrder: 'DESC' | 'ASC',
  count = 20,
  sortBy = 'CHANGE_PCT',
): Promise<RankRow[]> {
  const params = new URLSearchParams({
    category: 'A',
    sort_type: sortBy,
    sort_order: sortOrder,
    count: String(count),
  })
  const resp = await fetch(`${BASE}/mac/quote-list?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  return body.data.map((row) => {
    const close = Number(row.close ?? row.price ?? 0)
    const pre = Number(row.pre_close ?? 0)
    const r = { ...row } as Record<string, unknown>
    r.price = close
    r.change_pct = pre > 0 ? (close / pre - 1) * 100 : 0
    // 与 fetchBoardMembers 同口径：MAC 协议 market 1=SH / 2=BJ / 其余 SZ
    const m = Number(row.market)
    r.market = m === 1 ? 'SH' : m === 2 ? 'BJ' : 'SZ'
    return r as RankRow
  })
}

/** 查询证券中文名称（MAC 协议个股快照；BJ 市场可能不支持，失败返回空）。 */
export async function fetchSymbolName(market: string, code: string): Promise<string> {
  try {
    const params = new URLSearchParams({ market, code })
    const resp = await fetch(`${BASE}/mac/symbol-info?${params}`)
    if (!resp.ok) return ''
    const body = (await resp.json()) as DataFrameResponse
    return String(body.data[0]?.name ?? '')
  } catch {
    return ''
  }
}

/** 板块成分股（MAC 协议；按涨跌幅排序，列与排行行情同构，做同款归一化）。
 *  count 缺省 1000 覆盖最大概念板块（后端单页 80 自动翻页拉满）。 */
export async function fetchBoardMembers(
  boardSymbol: string,
  count = 1000,
  sortOrder: 'DESC' | 'ASC' = 'DESC',
): Promise<RankRow[]> {
  const params = new URLSearchParams({
    board_symbol: boardSymbol,
    count: String(count),
    sort_type: 'CHANGE_PCT',
    sort_order: sortOrder,
  })
  const resp = await fetch(`${BASE}/board-mac/members?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as DataFrameResponse
  // 港美股板块（HK/US 开头）走 7727 扩展栈：成员 market 列是扩展市场 int
  //（74=美股，31/48/49/27/98=港股），必须按扩展口径归一；按 A 股口径
  //（1=SH/2=BJ/其余SZ）会把全部外盘成员误标成 SZ，点开就是 A 股报错。
  const isExBoard = /^(HK|US)/i.test(boardSymbol.trim())
  return body.data.map((row) => {
    const close = Number(row.close ?? row.price ?? 0)
    const pre = Number(row.pre_close ?? 0)
    const r = { ...row } as Record<string, unknown>
    r.price = close
    r.change_pct = pre > 0 ? (close / pre - 1) * 100 : 0
    r.market = isExBoard ? marketToken(String(row.market ?? '')) : numberMarket(row.market)
    return r as RankRow
  })
}

/** MAC 排行 market int → A 股市场（1=SH / 2=BJ / 其余 SZ）。 */
function numberMarket(v: unknown): string {
  const m = Number(v)
  return m === 1 ? 'SH' : m === 2 ? 'BJ' : 'SZ'
}

// ── 自选 ────────────────────────────────────────────────────────────────────

/** 列出全部自选。 */
export async function fetchWatchlist(): Promise<WatchlistResponse> {
  const resp = await fetch(`${BASE}/watchlist`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as WatchlistResponse
}

/** 近 3/5/10 交易日涨跌幅的锚点收盘价（前端用实时价现算涨跌幅，后端只给锚点）。 */
export async function fetchWatchlistReturns(): Promise<WatchlistReturnsResponse> {
  const resp = await fetch(`${BASE}/watchlist/returns`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as WatchlistReturnsResponse
}

/** 加入自选（幂等）。 */
export async function addWatchItem(market: string, code: string, name = ''): Promise<void> {
  const resp = await fetch(`${BASE}/watchlist`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ market, code, name }),
  })
  if (!resp.ok) await throwError(resp)
}

/** 移除自选。 */
export async function removeWatchItem(market: string, code: string): Promise<void> {
  const resp = await fetch(`${BASE}/watchlist/${market}/${code}`, { method: 'DELETE' })
  if (!resp.ok) await throwError(resp)
}

// ── 交易时段（Dashboard 自动刷新门控） ──────────────────────────────────────

/** 服务器侧交易时段判断（前端本地判断为主，本接口用于校准展示）。 */
export async function fetchMarketSession(): Promise<MarketSessionInfo> {
  const resp = await fetch(`${BASE}/market/session`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as MarketSessionInfo
}

// ── LLM 配置与对话（AI 设置页 / AI 解读直连） ───────────────────────────────

/** 当前 LLM 配置（key 脱敏）+ Provider 预设表。 */
export async function fetchLlmConfig(): Promise<LlmConfigResponse> {
  const resp = await fetch(`${BASE}/llm/config`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as LlmConfigResponse
}

/** 保存 LLM 配置（写入 ~/.easy_tdx/llm.json，与手工编辑同一份文件）。 */
export async function saveLlmConfig(req: LlmConfigUpdate): Promise<LlmConfigResponse> {
  const resp = await fetch(`${BASE}/llm/config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  await resp.json() // 丢弃 PUT 响应体，统一以 GET 回读为准（providers/missing 同步刷新）
  return fetchLlmConfig()
}

/** 连通性测试（用已保存配置或请求体临时配置发一句 ping）。 */
export async function testLlm(override?: LlmConfigUpdate): Promise<LlmTestResult> {
  const resp = await fetch(`${BASE}/llm/test`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(override ?? null),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as LlmTestResult
}

/** 一轮 LLM 对话（如把 AI 解读 Prompt 直接发给已配置的模型）。 */
export async function chatLlm(
  prompt: string,
  systemPrompt?: string | null,
): Promise<LlmChatResponse> {
  const resp = await fetch(`${BASE}/llm/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, system_prompt: systemPrompt ?? null }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as LlmChatResponse
}

/** 提交 AI 解读后台任务（长耗时模型调用不占 HTTP 连接），返回 task_id。 */
export async function submitLlmChatTask(
  prompt: string,
  context?: LlmChatContext | null,
  systemPrompt?: string | null,
  signal?: AbortSignal,
): Promise<TaskSubmitResponse> {
  const resp = await fetch(`${BASE}/llm/chat/async`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt, system_prompt: systemPrompt ?? null, context: context ?? null }),
    signal,
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskSubmitResponse
}

/** 查询 AI 解读任务状态（轮询用）。 */
export async function fetchLlmChatTask(taskId: string, signal?: AbortSignal): Promise<TaskState> {
  const resp = await fetch(`${BASE}/llm/chat/tasks/${taskId}`, { signal })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as TaskState
}

/**
 * 提交 AI 解读并轮询直到 done/failed。
 *
 * 大报告解读 1-3 分钟属正常：轮询间隔放宽到 1.5s（回测是 0.3s），
 * 前端上限 20 分钟兜底（后端 LLM 读超时最大 600s，正常应先于此前返回）。
 *
 * @param signal 可选中止信号：弹窗等调用方卸载时 abort，循环立即以
 *               name='AbortError' 的错误退出，不再继续轮询。
 */
export async function runLlmChatWithPolling(
  prompt: string,
  context?: LlmChatContext | null,
  onPoll?: (state: TaskState) => void,
  intervalMs = 1_500,
  timeoutMs = 20 * 60_000,
  signal?: AbortSignal,
): Promise<TaskState> {
  if (signal?.aborted) throw abortError()
  // signal 必须下发给两次真实网络请求：此前只在 sleep 边界检查，若 abort 正好
  // 发生在文档卸载、而某次 fetch 悬挂，则要等它返回才退出（网络卡住时窗口不可控）。
  const { task_id } = await submitLlmChatTask(prompt, context, undefined, signal)
  const start = Date.now()
  // eslint-disable-next-line no-constant-condition
  while (true) {
    if (signal?.aborted) throw abortError()
    const state = await fetchLlmChatTask(task_id, signal)
    if (signal?.aborted) throw abortError()
    onPoll?.(state)
    if (state.status === 'done' || state.status === 'failed') return state
    if (Date.now() - start > timeoutMs) {
      throw new Error(`AI 解读任务超时（${timeoutMs / 1000}s），任务仍在后台运行，可稍后重试`)
    }
    // 等待段同样可中断，否则 abort 后仍要等满一个 interval
    if (await sleepAbortable(intervalMs, signal)) throw abortError()
  }
}

/** 构造与 fetch 中止一致的 AbortError（便于调用方按 name 识别并静默）。 */
function abortError(): Error {
  return new DOMException('AI 解读已取消', 'AbortError')
}

// ── AI 解读历史 ──────────────────────────────────────────────────────────────

/** 列出 AI 解读历史（时间倒序，含 Prompt/正文/策略上下文）。 */
export async function fetchLlmHistory(limit = 50): Promise<LlmHistoryResponse> {
  const resp = await fetch(`${BASE}/llm/history?limit=${limit}`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as LlmHistoryResponse
}

/** 删除一条历史记录。 */
export async function deleteLlmHistory(id: number): Promise<void> {
  const resp = await fetch(`${BASE}/llm/history/${id}`, { method: 'DELETE' })
  if (!resp.ok) await throwError(resp)
}

/** 清空全部历史。 */
export async function clearLlmHistory(): Promise<number> {
  const resp = await fetch(`${BASE}/llm/history`, { method: 'DELETE' })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()).deleted as number
}

/** 读取本地 vipdoc 路径设置（stored=已保存；resolved=当前自动检测生效值）。 */
export async function fetchVipdocSetting(): Promise<{ stored: string | null; resolved: string | null }> {
  const resp = await fetch(`${BASE}/settings/vipdoc`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as { stored: string | null; resolved: string | null }
}

/** vipdoc 日线库保鲜状态（收盘后自动增量刷新的最近结果）。 */
export interface VipdocRefreshState {
  enabled: boolean
  running: boolean
  last_run_at: number
  last_expected: number
  last_refreshed: number
  last_up_to_date: number
  last_failed: number
  last_seconds: number
  last_error: string
  runs: number
  failures: Array<{ code: string; reason: string }>
}

export interface VipdocRefreshStatus {
  vipdoc: string | null
  /** 当前应达到的最新交易日（YYYYMMDD） */
  expected_date: number
  /** 抽查样本（沪市蓝筹）文件里的最新日期 */
  sample_latest_date: number | null
  /** 数据是否已追平当前交易日 */
  fresh: boolean
  state: VipdocRefreshState | null
}

/** 读取 vipdoc 保鲜状态（数据新不新鲜、上次刷新补了多少只）。 */
export async function fetchVipdocRefreshStatus(): Promise<VipdocRefreshStatus> {
  const resp = await fetch(`${BASE}/settings/vipdoc/refresh`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as VipdocRefreshStatus
}

/** 保存/清除本地 vipdoc 路径设置（空串 = 恢复自动检测；服务端随之清空涨停缓存）。 */
export async function saveVipdocSetting(path: string): Promise<{ stored: string; resolved: string | null }> {
  const resp = await fetch(`${BASE}/settings/vipdoc`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as { stored: string; resolved: string | null }
}

/** 涨停生态（连板天梯/炸板/跌停，本地 vipdoc 离线回算，服务端缓存 60s）。
 *  data_date 为 vipdoc 数据日期；name 字段需前端经 fetchSymbolName 补齐。 */
export async function fetchLimitUpEcology(): Promise<LimitUpEcologyResp> {
  const resp = await fetch(`${BASE}/limitup-ecology`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: LimitUpEcologyResp }
  return body.data
}

/** 热点板块相关性矩阵（复用热点历史缓存；未构建时返回 building/error）。 */
export async function fetchHotspotCorrelation(
  boardType: string,
  days: number,
  perDay = 5,
): Promise<HotspotCorrelationResp> {
  const params = new URLSearchParams({
    board_type: boardType,
    days: String(days),
    per_day: String(perDay),
  })
  const resp = await fetch(`${BASE}/board-mac/hotspot-correlation?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: HotspotCorrelationResp }
  return body.data
}

/** 行业主力净流入逐日排行（FundFlowSampler 每交易日 14:45 后采样，需积累）。 */
export async function fetchBoardFundHistory(days = 15): Promise<BoardFundDay[]> {
  const params = new URLSearchParams({ days: String(days) })
  const resp = await fetch(`${BASE}/market/board-fund/history?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: { count: number; days: BoardFundDay[] } }
  return body.data.days
}

/** 当日情绪分钟曲线（采样器逐分钟落库；date=0 表示尚无采样）。 */
export async function fetchSentimentToday(): Promise<SentimentTodayResp> {
  const resp = await fetch(`${BASE}/market/sentiment/today`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: SentimentTodayResp }
  return body.data
}

/** 逐日情绪聚合（收盘快照上涨占比 + 涨跌停家数，依赖采样积累）。 */
export async function fetchSentimentHistory(days = 60): Promise<SentimentHistoryResp> {
  const params = new URLSearchParams({ days: String(days) })
  const resp = await fetch(`${BASE}/market/sentiment/history?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: SentimentHistoryResp }
  return body.data
}

/** 涨停/跌停家数逐日历史（vipdoc 离线回补，服务端缓存 10 分钟）。 */
export async function fetchLimitUpHistory(days = 60): Promise<LimitUpHistoryRow[]> {
  const params = new URLSearchParams({ days: String(days) })
  const resp = await fetch(`${BASE}/market/limitup-history?${params}`)
  if (!resp.ok) await throwError(resp)
  const body = (await resp.json()) as { data: { count: number; days: LimitUpHistoryRow[] } }
  return body.data.days
}

/** 中金所成交持仓排名：品种列表（含科普元数据）。 */
export async function fetchCcpmProducts(): Promise<CcpmProductsResponse> {
  const resp = await fetch(`${BASE}/ccpm/products`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as CcpmProductsResponse
}

/** 中金所成交持仓排名：按品种 + 交易日抓取（date 缺省自动回溯最近有数据的交易日）。 */
export async function fetchCcpmRank(product: string, date?: string): Promise<CcpmRankResponse> {
  const params = new URLSearchParams()
  params.set('product', product)
  if (date) params.set('date', date)
  const resp = await fetch(`${BASE}/ccpm/rank?${params.toString()}`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as CcpmRankResponse
}

// ── 自定义策略类型（/strategy-types CRUD，基于内置策略的命名预设包） ────────

import type {
  CustomStrategyTypeCreate,
  CustomStrategyTypeDeleteResult,
  CustomStrategyTypeSaveResult,
  CustomStrategyTypeUpdate,
} from './types'

/** 新增自定义策略类型（label + 基准内置策略 + 默认参数 + 预设网格）。 */
export async function createCustomType(
  req: CustomStrategyTypeCreate,
): Promise<CustomStrategyTypeSaveResult> {
  const resp = await fetch(`${BASE}/strategy-types`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as CustomStrategyTypeSaveResult
}

/** 编辑自定义策略类型（可换基准，注册表键不变）。 */
export async function updateCustomType(
  name: string,
  req: CustomStrategyTypeUpdate,
): Promise<CustomStrategyTypeSaveResult> {
  const resp = await fetch(`${BASE}/strategy-types/${encodeURIComponent(name)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as CustomStrategyTypeSaveResult
}

/** 删除自定义策略类型（返回引用计数；内置类型 400 拒绝）。 */
export async function deleteCustomType(name: string): Promise<CustomStrategyTypeDeleteResult> {
  const resp = await fetch(`${BASE}/strategy-types/${encodeURIComponent(name)}`, {
    method: 'DELETE',
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as CustomStrategyTypeDeleteResult
}

// ── 自定义策略类型存储记录（含基准名，编辑表单用） ────────────────────────────

import type { CustomStrategyType } from './types'

/** 列出全部自定义类型存储记录。 */
export async function fetchCustomTypes(): Promise<{ items: CustomStrategyType[]; count: number }> {
  const resp = await fetch(`${BASE}/strategy-types`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as { items: CustomStrategyType[]; count: number }
}

// ── 服务器增删改 ────────────────────────────────────────────────────────────

import type {
  PushConfigResponse,
  PushSendResult,
} from './types'

/** 新增一台候选服务器（去重追加，持久化）。 */
export async function addServerHost(host: string): Promise<ServerHostListResponse> {
  const resp = await fetch(`${BASE}/server/hosts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ host }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as ServerHostListResponse
}

/** 删除一台候选服务器（至少保留 1 台）。 */
export async function removeServerHost(host: string): Promise<ServerHostListResponse> {
  const resp = await fetch(`${BASE}/server/hosts/${encodeURIComponent(host)}`, {
    method: 'DELETE',
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as ServerHostListResponse
}

// ── 富途桌面端 WebAPI（港美股首选源） ────────────────────────────────────────

/** 富途接入状态（AppKey 打码）。 */
export async function fetchFutuStatus(): Promise<FutuStatus> {
  const resp = await fetch(`${BASE}/futu/status`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as FutuStatus
}

/** 保存富途配置并热更新客户端。 */
export async function saveFutuConfig(req: FutuConfigUpdate): Promise<FutuStatus> {
  const resp = await fetch(`${BASE}/futu/config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as FutuStatus
}

/** 查询订阅额度，验证桌面端是否可达、AppKey 是否通过校验。 */
export async function testFutu(): Promise<FutuTestResult> {
  const resp = await fetch(`${BASE}/futu/test`, { method: 'POST' })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as FutuTestResult
}

// ── 推送服务（买卖信号 key-only 推送） ───────────────────────────────────────

export interface PushChannelUpdate {
  provider: string
  key: string
  endpoint: string
  enabled: boolean
}

/** 当前推送配置（key 脱敏）+ 通道表。 */
export async function fetchPushConfig(): Promise<PushConfigResponse> {
  const resp = await fetch(`${BASE}/push/config`)
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as PushConfigResponse
}

/** 保存推送通道配置（空 key/脱敏串回传 = 不修改已存 key）。 */
export async function savePushConfig(channels: PushChannelUpdate[]): Promise<PushConfigResponse> {
  const resp = await fetch(`${BASE}/push/config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ channels }),
  })
  if (!resp.ok) await throwError(resp)
  await resp.json() // 丢弃 PUT 体，统一 GET 回读（脱敏 key 同步刷新）
  return fetchPushConfig()
}

/** 发一条测试消息，验证通道可达性。 */
export async function testPush(): Promise<PushSendResult> {
  const resp = await fetch(`${BASE}/push/test`, { method: 'POST' })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as PushSendResult
}

/** 把信号雷达的买入/卖出信号推送出去（标题自动汇总）。 */
export async function sendSignalPush(
  rows: Array<Record<string, unknown>>,
  windowBars: number,
): Promise<PushSendResult & { title: string; content: string }> {
  const resp = await fetch(`${BASE}/push/send-signal`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rows, window_bars: windowBars }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as PushSendResult & { title: string; content: string }
}

// ── 通达信公式 ──────────────────────────────────────────────────────────────

/** 校验公式语法（无需行情）：返回信号/数值输出归类或错误信息。 */
export async function validateFormula(text: string): Promise<FormulaValidateResponse> {
  const resp = await fetch(`${BASE}/formula/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as FormulaValidateResponse
}

/** 服务端组装 K 线图 option（pyecharts）：K 线 + 指标条目发过去，拿回完整 option。 */
export async function fetchKlineOption(
  req: KlineOptionRequest,
  signal?: AbortSignal,
): Promise<KlineOptionResponse> {
  const resp = await fetch(`${BASE}/chart/kline-option`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
    signal,
  })
  if (!resp.ok) await throwError(resp)
  return (await resp.json()) as KlineOptionResponse
}
