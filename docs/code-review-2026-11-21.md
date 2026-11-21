# easy-tdx 全仓代码复审（2026-11-21）

> 范围：296 个 Python 文件、140 个前端源文件、139 个测试文件。
> 方法：全仓静态扫描 + 关键链路人工复核 + ruff / mypy / pytest / TypeScript / E2E / 三市场按钮巡检。

## 结论

本轮未发现新的阻断性缺陷。修复了 2 项真实安全风险和 5 项健壮性问题；现有传输层、实时订阅、SSE 清理与 SQLite 连接关闭逻辑均已复核通过。

## 已修复

| 严重度 | 问题 | 处理 |
|---|---|---|
| 高 | CORS 对任意 Origin 开放，本地无鉴权 API 可被恶意网页读取/调用 | 默认仅允许 localhost/127.0.0.1/::1，新增 `EASY_TDX_CORS_ORIGINS` 白名单 |
| 高 | 自定义指标名/板块名进入 ECharts HTML tooltip，存在注入风险 | 新增 `escapeHtml`，覆盖 K 线、热点相关性、参数热力图 |
| 中 | `LONGCROSS` 把当前 bar 计入“前 N 期低于”，导致条件互斥、可能永不触发 | 改为只检查当前 bar 前的 N 根，并补算子测试 |
| 中 | 推送配置非原子写入，LLM/推送密钥文件权限未收紧 | 原子替换 + POSIX `0600` |
| 中 | SQLite 并发写可能立即 `database is locked` | 统一设置 `busy_timeout=5000` |
| 中 | 雷达手动重建任务未保留强引用 | 保存任务引用并在 stop 时取消回收 |
| 中 | 策略库单条 JSON 损坏会导致整表读取失败 | JSON 字段按类型降级为默认值 |
| 低 | 实时策略 `emit_signal` fire-and-forget 任务可能被 GC | 保留任务集合并记录发布异常 |
| 低 | 自选加入返回时间与落库时间可能不一致 | 复用同一时间戳 |

## 残余风险

| 严重度 | 位置 | 说明 |
|---|---|---|
| 中 | `web-ui/src/api.ts` | 多数 `fetch` 未设置默认超时；后端卡死时部分页面可能长时间等待 |
| 中 | 多个 Vue view | 部分 `localStorage` 直接读写未包裹异常；隐私模式/受限 iframe 下可能中断页面初始化 |
| 中 | mock E2E | 港美股 board 端点仍依赖真实 MAC Ex 连接；离线环境可能降级为 503 |
| 低 | CLI/factor/warehouse | 仍有少量 `except Exception: pass`，多为可选输出/清理路径，建议逐步补充 debug 日志 |
| 低 | 历史领域指标 | `RET`、`BIAS`、`DMI` 已复核修复；其余 TA 指标仍建议按领域基准数据做专项对拍 |

## 验证

- `ruff check src tests`：通过
- `ruff format --check src tests`：通过
- `mypy src`：296 个源文件通过
- `pytest`：2128 通过，2 跳过
- 前端单测：93 通过
- Playwright E2E：16 通过
- 三市场 760px 按钮/导航巡检：A 799、HK 802、US 800 次点击，0 JS 异常、0 HTTP 失败、0 空白页、0 点击失败
