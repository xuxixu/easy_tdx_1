# easy-tdx

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/easy-tdx.svg)](https://pypi.org/project/easy-tdx/)
[![GitHub Repo stars](https://img.shields.io/github/stars/xuxixu/easy_tdx_1?style=social)](https://github.com/xuxixu/easy_tdx_1)
[![GitHub last commit](https://img.shields.io/github/last-commit/xuxixu/easy_tdx_1)](https://github.com/xuxixu/easy_tdx_1)
[![Checked with mypy](http://www.mypy-lang.org/static/mypy_badge.svg)](http://www.mypy-lang.org/)
[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/xuxixu/easy_tdx_1)

<!-- <img src="./docs/top_img.png" alt="头部宣传图" /> -->

## Star History

<a href="https://www.star-history.com/?repos=xuxixu%2Feasy_tdx_1&type=timeline&legend=bottom-right">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=xuxixu/easy_tdx_1&type=timeline&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=xuxixu/easy_tdx_1&type=timeline&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=xuxixu/easy_tdx_1&type=timeline&legend=top-left" />
 </picture>
</a>

它是一个完全免费、无需注册、无需 API Key、纯开源的量化工具箱，覆盖 **A 股 / 港股 / 美股**：对通达信网络协议净室实现（不依赖通达信客户端，也能直接读写本地数据文件），一行命令即可拉取 K 线、报价、板块、资金流、分时、逐笔成交；Python API / CLI / Web API 三通道，输出 JSON 天然喂给 AI Agent。

## 四大能力

### 🖥️ 行情终端（Web UI）

`easy-tdx serve` 一条命令，浏览器秒变专业看盘终端，全部板块级数据由协议直连、不花一分钱：

- **市场看板**：五大指数实时推送（SSE）、全市场涨跌统计、四维情绪雷达、涨停雷达、两市异动雷达、全市场涨跌分布
- **行业总览 / 概念总览**：全部板块一屏尽览（一级行业/二级行业/概念），热力图 + 表格双视图、板块广度统计与涨跌幅分布、涨幅/跌幅/涨速异动三榜、翻红/翻绿轮动时间线，点击板块下钻分时/日K + 成分股涨跌榜
- **自选行情**：全表 SSE 实时刷新、行内迷你分时；**龙头池**：159 只核心龙头一键扫描
- **多市场切换**：顶栏一键在 **A 股 / 港股 / 美股** 间切换，各市场独立指数条（含纳斯达克100 真指数）、独立交易时段（含美股夏令时）判定；港美股走扩展行情协议（个股五档盘口 + 分钟 K + 榜单翻页），标的搜索由服务端索引提供；港股指数分时原生，15 分钟～4 小时分钟 K 由当日分时聚合
- **美股观测雷达**（`/us-radar`）：20 多个区一屏复盘美股——每日三板斧 · 指数走势、大盘环境、板块 / 细分板块轮动、涨跌驱动归因、题材趋势、拥挤度、基本面质地、国会山持仓、左侧雷达 · 回踩支撑、兑现 / 风控信号、焦点个股、期权结构、量能异动、新闻实质判断、周期复盘 · 回测、自选总表。数据由本地管线（[src/easy_tdx/radar](./src/easy_tdx/radar)）从免费源实算成一份快照，**取不到源的区如实标注「缺源 + 原因」而不编数据**
- **美股期权**（`/us-options`）：期权链结构的成交量口径——到期月切换、行权价筛选、PCR（量）与最密集行权价；当前为示例数据并在页头标注（后端暂无期权链数据源）
- **大盘日历 / 指数设置**：指数日 K、涨跌统计与自定义指数组合
- **期货持仓排名**：中金所每日成交/持仓前 20 名会员一键采集（含新手科普）

  <img src="./docs/web-ui-page-qh.png" width="860" alt="期货持仓排名页：品种/日期选择、主力合约页签、三组排名并排" />

- **个股详情弹窗**：五档盘口 + 1/3/5 日分时 + 带 MA/BOLL/MACD/KDJ/RSI 的日 K，一键加自选、一键全策略寻优（A 股 / 港股 / 美股通用；美股指数分时以对应 ETF 代理并在界面明示）

<img src="./docs/web-ui-page-4.png" alt="行情终端 Web UI：市场看板 / 行业概念总览 / 自选行情 / 个股与板块详情" />

<p align="center">
  <img src="./docs/web-ui-page-hy1.png" alt="行业总览热力图" /><br>
  <sub>行业总览（一级行业 128 个板块）：热力图红涨绿跌、顶部板块广度统计 + 涨跌幅分布直方图，右栏涨幅 / 跌幅 / 异动涨速 Top10 与翻红翻绿时间线</sub>
</p>

| 行业总览 · 按 20 日涨幅排序（多周期轮动一览） | 概念总览 · 269 个概念板块（支持搜索过滤） |
|:---:|:---:|
| <img src="./docs/web-ui-page-hy2.png" /> <br><sub>切 3日/5日/20日/YTD 排序，哪些行业在走中期趋势一眼可见</sub> | <img src="./docs/web-ui-page-gn1.png" /> <br><sub>按名称/代码实时过滤，单击板块下钻分时/日K + 成分股涨跌榜</sub> |

### 📊 回测工作台（Web UI + 回测引擎）

浏览器里选标的、挑策略、调参数，全程零代码；也可以走 CLI / Python API：

- **回测引擎**：内置 54 个策略（覆盖全部 50 个注册指标），`init()/next()` 两函数写自定义策略，订单撮合/费率/滑点/移动止损齐备，引擎行为由黄金测试锁定
- **防过拟合验证链**：Walk-Forward 样本外验证（逐窗独立开仓）、训练/验证/测试三段适配性体检、0-100 综合评分、多 seed 晋级门槛、买入持有基准对比（α/β/信息比率/跟踪误差）
- **25 项绩效指标 + S/A/B/C/D 评级**：SQN、Ulcer、95% VaR/CVaR、最大连胜/连亏……评级不看收益率，只看风险调整后的持有体验
- **组合与寻优**：多标的组合回测、多策略资金分仓、参数网格寻优（单策略/一键全策略）、策略库 SQLite 持久化、策略选股全市场扫描
- **策略类型自定义**：在 Web UI 里新增/删除自定义策略类型并落库，内置策略可直接作为基底继承
- **信号雷达**：全市场（或指定标的）跑内置/已保存策略，扫出近期买卖信号；结果可一键推送
- **通达信公式**：不会 Python 也能玩——粘贴公式（`买入: CROSS(MA(C,5), MA(C,20));`）即可计算/选股/回测，30+ 函数白名单向量化求值，无未来数据
- **AI 解读**：配置你自己的模型（DeepSeek / 通义千问 / 智谱 GLM / Kimi / OpenAI / Claude / Ollama 本地免 Key 等 9 家 Provider），一键把整份回测报告变成「老手朋友」口吻的大白话 + 改进建议 + 信心分；解读历史自动归档、一键复现
- **信号推送**：Server酱 / WXPush / 百度云 / MobPush / 通用 Webhook 五种通道，填 key 即用，可直接推到企业微信机器人、钉钉、Bark

<img src="./docs/web-ui-page-5.png" alt="回测报告：评级徽章、25 项绩效指标与 AI 解读" />

勾选「附加分析」，回测报告自动附带**防过拟合验证链**（下图为布林带突破策略在 SH601088 六年半日线上的实拍）：

<p align="center">
  <img src="./docs/web-hc-01.png" alt="回测主视图：K线买卖点与净值回撤" /><br>
  <sub>单标的回测：K 线买卖点 + 净值曲线与回撤；左侧勾选「附加分析」— Walk-Forward 样本外验证（窗口数可调）与一条龙评估随回测自动运行</sub>
</p>

<p align="center">
  <img src="./docs/web-hc-02.png" alt="评级与 Walk-Forward 样本外验证" /><br>
  <sub>S/A/B/C/D 评级（卡玛/利润因子/回撤/胜率/夏普/波动率六维权重条）+ Walk-Forward 逐窗收益柱状图：盈利窗占比 7/8、每窗独立开仓——「回测好」升级为「样本外也好」</sub>
</p>

| 一条龙评估：综合分 + 高适配 + 基准对比 + 25 项绩效 | 成交记录明细 |
|:---:|:---:|
| <img src="./docs/web-hc-03.png" /> <br><sub>综合分 86.2/100 · 高适配徽标 · α/β/信息比率/跟踪误差 · 60/20/20 三段适配性体检 8/8 通过；25 项指标含 Ulcer / VaR / CVaR / SQN / 最大连胜连亏</sub> | <img src="./docs/web-hc-04.png" /> <br><sub>逐笔买卖的价格 / 手数 / 盈亏全列出，可直接跟单复盘</sub> |

### 🔬 数据与指标

- **50 个技术指标**（[TA-Lib](https://ta-lib.org/) 内核 + 自建中式指标层）：MACD/KDJ/RSI/BOLL/DMI/ATR 到捉妖大师（ZHUOYAO）、30 日乖离率信号（BIAS_SIGNAL），支持自定义参数与分钟线
- **缠论分析**：K线合并 → 分型 → 笔 → 中枢 → 线段 → 买卖点 → 背驰，一键出结果，支持多级别联立
- **因子与组合**：19 个内置因子、IC/分层/衰减分析、4 种组合优化器 + 再平衡引擎、TWAP/VWAP 执行仿真与方根冲击滑点
- **数据底座**：本地 K 线仓库（DuckDB 增量同步 + 临时 bar 状态机 + 健康自检）、通达信本地文件离线读写、财报三表 / 通达信 F10 / 巨潮公告 / 新浪财经

### 🤖 AI Agent 友好

所有 CLI 默认输出 JSON（`--table` 切表格）；`easy-tdx serve` 一键起 REST + WebSocket 服务，浏览器打开 `/docs` 就是交互式 API 文档——Claude Code、OpenClaw 等 Agent 直接吃。

<img src="./docs/cli-page-1.png" alt="CLI JSON 输出示例" />

## 30 秒上手

```bash
pip install easy-tdx
easy-tdx ping                                   # 服务器测速
easy-tdx kline SH 600519 --count 10 --table     # K 线
easy-tdx serve                                  # 行情终端 + 回测工作台（浏览器自动打开）
```

**你不懂 TCP 协议？不用。**
**你不会写量化框架？不用。**
**你想回测验证策略？自带引擎，不用。**
**你不想给任何平台付一分钱？完全不用。**

`pip install easy-tdx`，30秒后——你屏幕上的数据，和机构看到的**是同一份**。

📖 **文档**：[GitHub Wiki](https://github.com/xuxixu/easy_tdx_1/wiki)（各模块指南） ·
[回测系统完全上手手册](./docs/回测系统完全上手手册.html)（零基础图文，13 章） ·
[docs/](./docs) 目录（策略开发手册 / 量化指南 / API 字段参考）

---

**为什么做这个？**

金融数据的获取门槛，从来不该是散户亏钱的理由。  
当量化基金用程序化交易像割草一样收割市场时，普通人至少应该**有权利拿一样的武器**。

这不是一个帮你“赚钱”的工具。  
这是让你**不再裸奔**的工具。

**MIT 协议，代码全开源。**  
随便用，随便改，随便分发。  
**数据面前，人人平等。**


## 项目架构

<img src="./docs/easy-tdx-architecture.png" alt="easy-tdx 七层架构总览：接口 → 服务 → 领域 → 持久 → 网关 → 协议 → 外部源" />

七层分层，请求自上而下、数据（pandas DataFrame）自下而上：**用户接口层**（Web UI / CLI / Python API / 桌面 EXE）→ **Web 服务层**（FastAPI + SSE 实时推送 + 异步任务）→ **领域层**（回测 / 指标 / 缠论 / 因子 / 选股 / 组合，纯计算零网络）→ **数据持久层**（DuckDB K 线仓库 + 通达信本地 vipdoc 文件）→ **客户端网关层**（8 个客户端 + 健康分 / 故障转移）→ **协议层**（通达信二进制协议编解码）→ **外部数据源**（通达信服务器 / 中金所 / 新浪 / 巨潮 / LLM）。

🖼️ 交互版架构图（38 模块职责详情）+ 源码树 + 分层要点：[docs/architecture.md](./docs/architecture.md) · [architecture.html](./docs/architecture.html)

---

## 模块深度解析

> 源码共 **296 个 Python 文件**，分布在 30 个目录。以下按七层架构逐层拆解每个模块的职责与设计要点（含从源码中读到的数据口径修正与设计决策）。

### ① 入口与接口层

| 模块 | 职责 |
|------|------|
| `src/easy_tdx/__main__.py` | `python -m easy_tdx` / PyInstaller EXE 统一入口。三种形态：开发态直接 `serve`；打包态双击由 uvicorn 后台线程 + 主线程 `pystray` 托盘托管；`multiprocessing` spawn 子进程通过 `_is_multiprocessing_child()` 拦截，防止子进程重复拉起服务。stdout/stderr 重定向到 `~/.easy_tdx/easy_tdx_runtime.log` |
| `src/easy_tdx/tray.py` | Windows 系统托盘：后台启停服务、打开浏览器、退出 |
| `src/easy_tdx/cli/` | Click 命令组，`cmd_*.py` 共 29 个命令模块 + `conn.py`（连接工厂）/ `parsers.py`（市场/板块/排序参数解析）/ `output.py`（JSON / 表格 / CSV 三格式，tabulate 缺失时回退手写表格）。所有命令默认 JSON，`--table` 切表格，`--output` 指定格式 |
| `_editable_guard.py` / `_mini_racer_guard.py` | 打包/可编辑安装守卫，防止开发态与安装态资源冲突 |

### ② 客户端网关层（多协议栈）

| 模块 | 职责 |
|------|------|
| `client.py` | 高层行情 API：`TdxClient`（同步）/ `AsyncTdxClient`（异步）。方法覆盖 K 线 / 指数 K 线 / 分时 / 历史分时 / 逐笔 / 历史逐笔 / 除权除息 / 财务 / 涨跌停价 / 全量证券列表。`_execute` 实现**两阶段韧性**：同主机 `_RETRY_DELAYS` 指数退避 4 次 + 跨主机故障转移（`select_best_host_sync`，预算 `_FAILOVER_BUDGET_SEC=8.0`）；成功/失败回写健康分。证券列表本地缓存 `~/.easy_tdx/cache/security_list_all.json`（`_CACHE_MAX_AGE=86400`）。资金流按单笔额度分档（super > 1e6 / large > 2e5 / medium > 4e4 / small） |
| `unified.py` | `UnifiedTdxClient` 统一入口，按市场代理 `AsyncMacClient` / `AsyncMacExClient` |
| `transport/sync.py` | `TdxConnection`：socket 帧收发 + 心跳保活（`_DEFAULT_HEARTBEAT_INTERVAL=15.0`、`_MAX_CONSECUTIVE_HEARTBEATS=20`）。`ping_host` / `ping_all` / `ping_mac_all` 并发测延迟 |
| `transport/async_.py` | `AsyncTdxConnection`：asyncio + `_io_lock` 串行化读写；**新式握手**（0x000d 命令、payload 0x01、随机 msg_id）——2026-09 起主站拒绝旧固定 msg_id 握手（有响应但后续数据全空包），随机 msg_id 是本连接"新式客户端"标记，心跳复用 |
| `mac/` | MAC 行情协议栈（新版协议）：`client.py`（`MacClient` / `AsyncMacClient`）、`enums.py`（Period/Adjust/Category/ExMarket/SortType）、`models.py`（MacBar/MacTick/BoardInfo）、`adjust.py` / `qfq_check.py` 复权处理、`commands/` 19 个命令（板块列表/成分股/集合竞价/资金流/所属板块/异动/分时图/K线偏移/图表采样/文件查询等，均为 `build_request` + `parse_response` 无 IO） |
| `ex/` | 扩展市场协议栈（港股 / 美股 / 期货 / 期权，端口 7727）：`client.py` / `mac_client.py`（`AsyncMacExClient` 是美股唯一可用栈——美股 `ExMarket.US_STOCK=74` 只能走 0x122F MAC 协议）、`commands/` 11 个命令（登录/握手/市场列表/标的列表/标的报价/报价榜/K线/分时/逐笔/范围历史 K 线）、`transport/` 同步+异步连接、`_hk_transaction.py` 港股逐笔 |
| `_reconnect.py` / `_health.py` | 跨主机故障转移、最佳主机选择（同步+异步）、健康分记录与衰减 |
| `config.py` | 配置优先级：环境变量 > `~/.easy_tdx/config.json` > 内嵌默认值。4 套主机池（known / calc / mac / ex / mac_ex，源 `data/hosts.json`，`EASY_TDX_HOSTS_FILE` 可替换），端口 7709，超时 15s。`get_best_host` 防跨协议污染；`save_best_*` 分协议持久化；`_valid_host` 仅接受纯 IP / 域名（≤253 字符，拒绝空白、scheme、路径、端口、凭据）；`add_custom_host` / `remove_custom_host` / `set_known_hosts` |
| `markets.py` / `us_session.py` | 市场枚举与交易时段判定（含美股夏令时） |

### ③ 协议层（编解码，零 IO）

| 模块 | 职责 |
|------|------|
| `commands/base.py` | `BaseCommand[T]` 抽象基类：`build_request() -> bytes` + `parse_response(body: bytes) -> T`，**不含任何 IO**。IO 由 transport 层负责：发包 → 收帧头 → 收 body → 解压 → 回调 `parse_response` |
| `commands/` | 14 个标准协议命令：`setup.py`（握手）/ `security_bars.py`（K线）/ `security_quotes.py`（快照）/ `security_list.py` / `security_count.py` / `minute_time.py` / `transaction.py` / `xdxr_info.py` / `finance_info.py` / `company_info.py` / `report_file.py` / `block_info.py` 等 |
| `commands/security_bars.py` | K 线命令（40 字节请求包，`struct '<HIHHHH6sHHHHIIH'`）。价格差分还原（open/close/high/low 以 `pre_diff_base` 链式还原）。**vol 语义修正（issue #64，2026-09 实测对照新浪/东财）**：周/月/季/年线服务端 f1 返回真实成交量/100，解析层 ×100 还原；指数分钟线 f1 实为 amount/100、真实成交量不在报文中，vol 置 `NaN` 而非拿成交额冒充。`GetIndexBarsCmd` 每条记录多跳 4 字节（上涨+下跌家数）。解析失败丢弃残缺记录返回前 N 条，供上层故障转移识别 |
| `codec/frame.py` | 响应帧头 16 字节（`HEADER_SIZE=16`，格式 `'<IIIHH'`：magic=7654321/0x0074CBB1、ZipFlag bit4 压缩标记、SeqID/Method、zipsize/unzipsize），zlib 解压。**magic 不符抛 `TdxConnectionError` 触发重连**，绝不静默返回错误数据 |
| `codec/price_rules.py` | A 股价格限制引擎。`get_no_limit_window_days`：北交所（43/83/87/92）上市首日 1 天、沪深主板/创业板/科创板 5 天。`compute_price_limits`：默认 10%、ST 5%、科创 688/创业板 300/301 20%、北交所 30%、指数/板块无限制；`_round_price = round(p + 0.00001, 2)` |
| `codec/` 其余 | `price.py` / `volume.py` / `datetime_.py` / `block.py` / `financial.py` / `industry.py`（tdxhy.cfg）/ `bitmap.py` / `mac_frame.py`（MAC 帧），全部纯函数、可离线单测 |
| `_binary.py` | 底层 `unpack_from` 等二进制工具 |

### ④ 数据持久层与外部数据源

| 模块 | 职责 |
|------|------|
| `offline/` | 通达信本地 vipdoc 文件读写：`paths.py`（路径发现）/ `finders.py`（.day/.lc1 文件定位）/ `daily_bar.py` / `min_bar.py` / `block.py` / `gbbq.py`（除权除息）/ `history_financial.py` / `ex_daily_bar.py`，以及 `write_daily.py` / `write_min_bar.py` / `write_ex_daily.py` 写入侧 |
| `warehouse/` | `store.py` / `sync.py`：DuckDB K 线仓库，增量同步 + 临时 bar 状态机 + 健康自检 |
| `futu/` | 富途桌面端 HTTP WebAPI（港美股**首选**数据源，需本机富途客户端开启「外部接口 → HTTP」）：`client.py`（`FutuClient`：history-kline / security-snapshot / get-rt / get-ticker / get-sub-info，标准库 urllib，Bearer AppKey）/ `models.py`（桌面端字段 → 网关统一列契约）/ `config.py`（`FutuConfig` + 环境变量解析）。取数优先级：富途 → TDX MAC 扩展栈（端口 7727），富途异常/空表自动回落 |
| `sources/` | 免费数据源兜底与增强：`ak_index.py`（akshare 美股 .DJI/.IXIC/.INX 与港股 HSI/HSCEI/HSTECH 真指数全历史日 K）、`em_index.py` / `qq_index.py` / `us_hk_snapshot.py`（腾讯快照）、`baostock.py`（通达信全部路径失败时的最后兜底，仅日/周/月线，`EASY_TDX_BAOSTOCK=0` 可关） |
| `cninfo/` | 巨潮公告检索客户端 + 模型 |
| `sina/` | 新浪财经数据源客户端 + 模型 |
| `ccpm/` | 中金所每日成交/持仓前 20 名会员采集客户端 + 模型 |

### ⑤ 领域层（纯计算，零网络）

| 模块 | 职责 |
|------|------|
| `ta/` | 技术指标引擎（50 个指标）。`core.py`：0/1 级公式原语，**语义基准是通达信方言而非 TA-Lib 方言**——委托 TA-Lib 的 MA/WMA/STD/AVEDEV/EMA（口径与主流看盘软件逐位一致），自建中国式 SMA(`alpha=M/N`)/DMA/REF/HHV/LLV/CROSS/BARSLAST 等序列与条件算子（TA-Lib 无对应）；EMA 采用 TA-Lib 原生口径（前 N-1 根 NaN，避免未收敛均线参与信号）。`talib_ind.py`：TA-Lib 原生指标适配。`chinese.py`：中式指标（BIAS/XSII/捉妖 ZHUOYAO 等） |
| `chanlun/` | 缠论分析 13 文件：`kline_merge.py`（包含处理）→ `fractal.py`（分型）→ `bi.py`（笔）→ `xd.py`（线段）→ `zs.py` / `zsd.py`（中枢）→ `mmd.py`（买卖点）→ `beichi.py`（背驰）→ `macd.py` → `multi_level.py`（多级别联立）→ `analyser.py`（总控）。`types.py` 定义 Kline/CLKline/FX(DING/DI)/BI/XD/ZS/MMD(BUY_1/2/3、SELL_1/2/3)/BC 等纯 dataclass |
| `factor/` | 因子引擎：`base.py`（`Factor` 抽象基类 name/category/description/inputs/compute(df)->pd.Series + `FACTORY_REGISTRY` + `register_factor` 装饰器）、`engine.py`（截面计算）、`analysis.py`（IC/分层/衰减分析）、`transform.py`（预处理管道）。`builtin/` 7 类 19 个内置因子：momentum / quality / value / volatility / volume / technical / chanlun |
| `portfolio/` | 组合管理：`optimizer.py`（4 种优化器）、`risk.py`（风险模型）、`rebalance.py`（再平衡引擎）、`types.py` |
| `backtest/` | 回测引擎（最丰富，30+ 文件）。`engine.py`：事件驱动 `BacktestEngine`，`run()` 走 信号生成 → `orders.py` 订单撮合 → `execution.py` 执行仿真 → `PortfolioTracker` → `performance.py` 绩效分析；`signal_path` 支持 `auto`/`vector`/`loop`（向量化路径按 entry|exit 候选事件 bar 循环，买入 `shares = int(cash/(price*(1+commission))/100)*100`）；`reject_policy` 为 `reduce`/`skip`。`strategy.py`：`Strategy` 基类（`init()` 注册指标 / `next()` 生成信号）+ `StrategyDataProxy`——`_SeriesAccessor` 相对索引（`[0]` 当前、`[-1]` 前一根），**正索引返回 `NaN` 以杜绝前视偏差**（旧版静默返回未来数据，已修正）；`I(func)` 注册指标自动解包，`buy()`/`sell()` 支持 stop_loss/take_profit/trail_stop，`entry_exit_masks()` 向量化快速路径。`types.py`：`Signal` / `Trade` / `Position` / `BacktestResult`（to_dict/to_json）。其余：`fees.py`（佣金/印花税/最低佣金）/ `slippage.py`（方根冲击）/ `performance.py`（25 项指标）/ `grading.py`（S/A/B/C/D 评级）/ `walkforward.py`（Walk-Forward 样本外验证）/ `validation.py`（训练/验证/测试三段体检）/ `scoring.py` + `fitness.py`（0-100 评分与适配度）/ `optimizer.py`（网格寻优）/ `benchmark.py`（α/β/IR/TE）/ `attribution.py`（归因）/ `multi_strategy_engine.py` + `combo.py` + `rotation.py`（多策略分仓/轮动）/ `indicator_cache.py`（指标缓存）/ `dsl.py` + `formula_strategy.py`（通达信公式回测）/ `strategies/`（`builtin.py` 54 内置策略 + `presets.py` + `registry.py`）/ `cli.py`（backtest/optimize/portfolio/strategies 命令） |
| `screen/` | 选股：`scanner.py`（`SignalScanner`，零网络读本地 .day，串行 30-60s、并发 4-8 倍）、`ranker.py`（`SignalRanker`）、`strength.py`（`StrengthRanker` 按 5/20/60 日涨幅加权）、`limitup.py`（涨停生态）、`universe.py`（`all`/`sh`/`sz`/`core` 159 龙头）、`cli.py`（scan/rank/strength） |
| `formula.py` / `indicator.py` / `kline_option.py` | 通达信公式引擎（30+ 函数白名单，向量化求值，无未来数据）/ 50 指标注册表 / K 线期权链 |
| `realtime/` | `engine.py` / `feed.py` 实时轮询与推送；`session.py` A 股交易时段判断（`SHANGHAI_TZ=UTC+8` 固定偏移不依赖 IANA tzdata；窗口 `09:15~11:30:30` 与 `13:00~15:05:00`，周六周日 False；`is_trading_time()` / `session_info()` 供前端刷新门控） |
| `radar/` | 美股观测雷达本地管线：`bars.py` / `indicators.py` / `signals.py` / `universe.py` / `build.py`——从免费源实算成一份快照，取不到源的区如实标注「缺源 + 原因」而不编数据 |

### ⑥ Web 服务层

| 模块 | 职责 |
|------|------|
| `web/app.py` | FastAPI 应用工厂：生命周期内初始化 `app.state` 共享客户端（tdx_client / mac_client / ex_client / mac_ex_client / gateway / futu_client），挂载全部路由，SSE 实时推送，CORS 关闭 `allow_credentials` |
| `web/routers/` | 29 个路由模块：`market.py` / `bars.py` / `block.py` / `board_mac.py` / `chart.py` / `ex_market.py` / `mac_data.py` / `mac_quotes.py` / `overseas.py` / `server.py` / `sina.py` / `announcement.py` / `finance.py` / `ccpm.py` / `indicator.py` / `formula.py` / `chanlun.py` / `backtest.py` / `strategies.py` / `strategy_types.py` / `llm.py` / `push.py` / `realtime.py` / `stream.py` / `watchlist.py` / `us_radar.py` 等。`market.py` 内涨停生态缓存 60s、历史缓存 600s，`_MAX_CACHE_ENTRIES=16` 防用户可控键无限增长；`bars.py` 按市场分流——A 股 MAC 优先 → 标准 TdxClient → baostock 兜底（`source='baostock'`），港美股走 MAC 扩展栈；MIN_120/MIN_240 由 60M 重采样合成；`_attach_derived` 附带 pre_close/change/change_pct/amplitude_pct。**资金流口径与东财/同花顺「主力净流入」不可比（issue #55）** |
| `web/routers/futu.py` + `web/futu_runtime.py` | 富途桌面端接入配置：`GET /api/v1/futu/status`（状态，AppKey 打码）/ `PUT /api/v1/futu/config`（保存并**热更新**客户端，无需重启）/ `POST /api/v1/futu/test`（查询订阅额度，验证连接与 AppKey，不耗 K 线额度）。配置落 `~/.easy_tdx/settings.db` 的 `futu.*` 键，环境变量 `EASY_TDX_FUTU_*` 优先 |
| `web/deps.py` | 依赖注入：`get_client` / `get_mac_client` / `get_mac_client_optional` / `get_ex_client` / `get_mac_ex_client` / `get_gateway`。刻意对可选客户端返回 `None` 而非抛错——避免「A 股可用但扩展栈未初始化」被误判为 503 |
| `web/schemas.py` / `backtest_schemas.py` / `convert.py` | Pydantic 请求/响应模型（DataFrame 转 records 等）/ 参数转换 |
| `web/market_gateway.py` | 统一取数网关，按市场自动分流到对应协议栈 |
| `web/realtime_hub.py` / `quote_streamer.py` / `task_runner.py` / `task_store.py` | SSE 推送中枢 / 报价流 / 异步任务执行与持久化 |
| `web/*_store.py` | SQLite 持久化：`strategy_store.py`（策略库）/ `custom_strategy_store.py` / `watchlist_store.py` / `sentiment_store.py` / `llm_history_store.py` / `app_settings_store.py`（KV 设置）/ `_sqlite.py`（底层连接） |
| `web/push.py` / `radar_rebuilder.py` / `sentiment_sampler.py` / `signal_scan.py` / `symbol_index.py` / `overseas_rank.py` / `returns.py` / `errors.py` / `e2e_mock.py` | 信号推送（5 通道）/ 雷达快照重建 / 情绪采样 / 信号扫描 / 标的搜索索引 / 海外排名 / 收益计算 / 错误映射 / E2E Mock |
| `ai/llm.py` | LLM Provider 抽象层：DeepSeek / 通义千问 / 智谱 GLM / Kimi / OpenAI / Claude / Ollama 本地免 Key 等 9 家，供 AI 解读调用 |

### ⑦ 前端与测试资产

| 模块 | 职责 |
|------|------|
| `web-ui/` | Vue 3 + TypeScript + Vite + ECharts 行情终端与回测工作台。`src/components/` 组件、`src/views/` 页面、`src/grading/` 评级可视化、`e2e/` Playwright 端到端测试（`.results/.last-run.json`）。构建产物 `web-ui/dist/` 由 hatchling force-include 打进 wheel |
| `tests/` + `tests/fixtures/` | pytest 测试套件（覆盖率门槛 60%），fixtures 中的协议 hex dump 作为测试镜像，协议层可完全离线单测 |

### 关键设计决策速览

1. **协议层零 IO**：`commands/` + `codec/` 只做编解码，可用 hex dump 完全离线单测；IO 集中在 transport 层——这是可测性的根基。
2. **领域层零网络**：回测 / 指标 / 缠论 / 因子 / 选股 / 组合纯计算，不依赖任何客户端。
3. **数据口径以实测为准**：K 线成交量语义修正（issue #64）、资金流口径不可比（issue #55）、MA/EMA 对齐 TA-Lib 原生口径，均以对照新浪/东财/同花顺的实测结论落地，而非沿用 pytdx 旧行为。
4. **前视偏差防护**：策略数据访问器正索引返回 `NaN`，将"未来数据不可用"做成 API 硬约束。
5. **连接韧性**：同主机指数退避 + 跨主机故障转移 + 健康分衰减 + 心跳保活 + 新式握手，应对主站策略变化。
6. **本机自用安全模型**：服务默认仅监听回环地址，不内置鉴权；所有写操作（删策略、改 api_key、增删服务器）对能访问端口者开放，切勿暴露公网。

## 安装

环境要求：Python **>= 3.14**（本地开发基线 3.14.10，`pyproject.toml` 已声明）；前端开发另需 Node.js **26** / npm 12（仅构建 `web-ui` 时需要，运行后端不依赖 Node）。

```bash
pip install easy-tdx                # 自动注册 easy-tdx CLI 命令
pip install -e ".[dev]"             # 开发模式（测试 / 静态检查工具链）
pip install -e ".[web]"             # Web API 模式（FastAPI + Uvicorn）
```

可选依赖分组：`warehouse`（DuckDB 本地 K 线仓库）、`baostock`（通达信全部路径失败时的最后一级兜底数据源，仅日/周/月线，`EASY_TDX_BAOSTOCK=0` 可关闭）、`akshare`（美股 `.DJI/.IXIC/.INX` 与港股 `HSI/HSCEI/HSTECH` 的真指数全历史日 K，不装则指数 K 线回落到腾讯快照、实时报价不受影响，`EASY_TDX_AKSHARE=0` 可关闭）、`science`（scipy，部分统计指标）、`web`（FastAPI + Uvicorn）、`packaging`（PyInstaller 打包 EXE）。开发环境初始化（uv）与完整开发流程见 [docs/development.md](./docs/development.md)。

## Web UI 零代码使用

`easy-tdx serve` 一条命令启动行情终端 + 回测工作台，浏览器自动打开 `http://localhost:8000`；不想装 Python 可下载 Windows 单文件 EXE 双击使用。页面操作手册见 [docs/web-ui.md](./docs/web-ui.md)。

左侧「系统」分组里可完成全部配置：**服务器设置**（候选行情服务器增删、测速、热切换，无需重启）、**指数设置**、**推送设置**、**AI 设置**。

> ⚠️ **安全说明**：本服务定位**本机自用**，默认仅监听回环地址，且**不内置鉴权**。所有写操作（删除策略、修改 AI api_key、增删服务器等）都可被能访问该端口的程序调用；请勿直接暴露到公网或不可信内网。CORS 已按规范关闭 `allow_credentials`（本应用不使用 Cookie/会话）。推送 webhook 地址仅允许 `http/https` 且不跟随重定向，避免被用于探测本地文件。

## 文档导航

**快速入口**：[GitHub Wiki](https://github.com/xuxixu/easy_tdx_1/wiki) · [回测系统完全上手手册](./docs/回测系统完全上手手册.html)（零基础图文，13 章）· [交互式架构图](./docs/architecture.html)

| 域 | 文档 | 说明 |
|----|------|------|
| CLI | [cli.md](./docs/cli.md) | 全部命令速查表 + 按域导航 |
| CLI | [cli-market.md](./docs/cli-market.md) | 报价 / K线 / 分时 / 板块 / 资金 / 中金所 / 扩展市场 |
| CLI | [cli-finance.md](./docs/cli-finance.md) | 巨潮公告检索 / 财报三表 / 通达信 F10 |
| CLI | [cli-indicators.md](./docs/cli-indicators.md) | 50 个技术指标 / 通达信公式 / 口径变更说明 |
| CLI | [cli-backtest.md](./docs/cli-backtest.md) | backtest / optimize / portfolio / run-all |
| CLI | [cli-screen.md](./docs/cli-screen.md) | 全市场选股扫描 / 强势股排名 |
| 教程 | [chanlun.md](./docs/chanlun.md) | 缠论分析（CLI + Python） |
| 教程 | [data-local.md](./docs/data-local.md) | 本地数据：DuckDB 仓库 / vipdoc 离线读写 |
| Web | [web-api.md](./docs/web-api.md) | REST + WebSocket + SSE 端点与示例 |
| Web | [web-ui.md](./docs/web-ui.md) | 行情终端与回测工作台操作手册 |
| Web | [web-data-window.md](./docs/web-data-window.md) | 前端「数据窗口」标注约定：冻结时机 / 过期提示 / 不编造日期 |
| Web | [packaging.md](./docs/packaging.md) | Windows EXE 打包与分发 |
| Python | [python-api.md](./docs/python-api.md) | 教程：连接 / 行情 / 指标 / 缠论 / 公告 / 财报 / 实时轮询 |
| Python | [api_reference.md](./docs/api_reference.md) | 参考：客户端方法速查 |
| Python | [field_mapping.md](./docs/field_mapping.md) | 参考：数据模型与枚举字段对照 |
| 回测 | [backtest_usage.md](./docs/backtest_usage.md) | 引擎使用手册（策略 / 配置 / 结果） |
| 回测 | [backtest-examples.md](./docs/backtest-examples.md) | 完整示例集 + 注意事项 |
| 量化 | [quantitative-guide.md](./docs/quantitative-guide.md) | 因子引擎与组合管理 |
| 量化 | [quantitative-advanced.md](./docs/quantitative-advanced.md) | 滑点 / 执行仿真 / 归因 / 完整工作流 |
| 指标 | [indicator-zhuoyao.md](./docs/indicator-zhuoyao.md) | 捉妖大师信号详解 |
| 指标 | [indicator-bias-signal.md](./docs/indicator-bias-signal.md) | 30 日乖离率信号详解 |
| 开发者 | [architecture.md](./docs/architecture.md) | 七层架构 / 源码树 / 分层要点 |
| 开发者 | [development.md](./docs/development.md) | 环境 / 测试 / CI / 发布流程 / 文档规范 |
| 开发者 | [code-review.md](./docs/code-review.md) | 全仓代码审查报告（2026-10-12）：数据管线 / 回测 / Web / 指标 |
| 开发者 | [CODE_REVIEW_2026-10-18.md](./docs/CODE_REVIEW_2026-10-18.md) | 全仓代码审查报告 · 第三轮（2026-10-18，含回归验证） |
| 协议 | [protocol-reverse-engineering.md](./docs/protocol-reverse-engineering.md) | 通达信协议逆向过程 |
| 协议 | [protocol-unknown-fields.md](./docs/protocol-unknown-fields.md) | 未知字段研究日志（活文档） |

> 📦 历史归档（均已实施/规划完成，供追溯）：board-overview-design、hotspot-rolling-design、market-insights-roadmap、upgrade-plan-2026H2（见 docs/ 目录）与 docs/superpowers/（计划存档）。
>
> 完整文档索引（分类目录 + 归档标注）见 [docs/index.md](./docs/index.md)。

## 致谢

- [pytdx](https://github.com/rainx/pytdx) -- 离线数据读取模块借鉴自 pytdx 项目，感谢 rainx 及所有贡献者
- [xmtdx](https://github.com/minionszyw/xmtdx) -- 本项目初始原型
- [mootdx](https://github.com/mootdx/mootdx) -- 工程化封装参考
- [TA-Lib](https://ta-lib.org/) -- 技术分析指标库（指标引擎内核）；TA-Lib 未覆盖的中式指标由项目按通达信公式自建

详见 [NOTICE](NOTICE) 和 [LICENSE](LICENSE)。

## 更新日志

完整版本变更记录请查看 [CHANGELOG.md](CHANGELOG.md)。

## 免责声明

本工具仅供学习和技术研究使用，不构成任何投资建议。使用者应自行承担投资决策的全部风险。
作者不对因使用本工具导致的任何直接或间接损失负责。
