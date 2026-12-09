# 富途桌面端接入（港美股）

港美股取数的**首选**数据源。富途桌面端在「设置 → 外部接口」开启 HTTP 后，
会在本机 `http://127.0.0.1:22222` 提供 REST WebAPI；本项目直接调用它，
不需要 OpenD、私钥或签名。

## 取数优先级

    bars / minute / quotes / transactions
        └── 港股 / 美股
              ├── 1. 富途桌面端 HTTP WebAPI（本页）
              ├── 2. TDX MAC 扩展栈（端口 7727，需要本机通达信或扩展行情服务器）
              └── 3. 免费快照兜底（腾讯 / 东财）

富途返回异常或空表（桌面端未启动、未订阅、限流）时**自动**回落到第 2 步，
用户只是在界面上看到数据源徽标由「富途」变成「实时」。A 股与真指数
（.DJI / HSI 等）不走富途。

## 准备

1. 启动富途桌面端，登录并保持运行；
2. 打开「设置 → 外部接口」，开启「允许外部程序访问」，勾选 **HTTP（WebAPI）**；
3. 如需鉴权，在同一页配置 AppKey；本项目按 `Authorization: Bearer <AppKey>` 发送。

默认地址是 `http://127.0.0.1:22222`。如果端口被占用，桌面端可能改用其它端口，
以「外部接口」页面显示的地址为准，填到 Web 设置里即可。

## 配置方式

### A. Web 设置（推荐，保存即生效）

打开 Web UI 的「服务器设置 → 富途桌面端（港美股）」，填写 AppKey 与 HTTP 地址，
勾选启用并保存；保存后立即重建客户端，无需重启。页面上的「连接自检」会查询
订阅额度（`/api/get-sub-info`），不消耗行情额度。

也可以直接调接口（只改开关时可省略 `app_key` / `base_url`，沿用已保存值）：

    PUT /api/v1/futu/config
    {
      "app_key": "<AppKey，可留空>",
      "base_url": "http://127.0.0.1:22222",
      "enabled": true
    }

    GET  /api/v1/futu/status        // 查看状态（AppKey 打码）
    POST /api/v1/futu/test          // 查询订阅额度，验证连接与 AppKey

配置落 `~/.easy_tdx/settings.db` 的 `futu.*` 键，进程内热更新，不需要重启服务。

### B. 环境变量（优先级更高，适合临时覆盖 / CI）

| 变量 | 说明 |
|------|------|
| `EASY_TDX_FUTU_APP_KEY` | 桌面端「外部接口」AppKey；未启用校验时可不填 |
| `EASY_TDX_FUTU_BASE_URL` | 桌面端 HTTP 地址，默认 `http://127.0.0.1:22222` |
| `EASY_TDX_FUTU_ENABLED` | 0 关闭富途链路 |

## 协议要点

所有接口统一 `POST`，路径 `/api/<接口名>`，请求/响应都是 JSON。响应信封：

    {"ret_type": 0, "ret_msg": "", "err_code": 0, "s2c": {...}}

`ret_type` / `err_code` 非 0 即业务错误；HTTP 401 表示 AppKey 缺失或错误。
没有签名、`X-Timestamp` 或 `X-Nonce`。

## 接口与字段映射

| 用途 | 接口 | 映射到网关契约 |
|------|------|----------------|
| K 线 | `/api/history-kline`（无需订阅） | `date`（日线及以上）/ `datetime`（分钟线）+ open/close/high/low/vol/amount |
| 分时 | `/api/get-rt`（需订阅 SubType=5） | `datetime` + 同套量价列（`price` → close，累计量额差分） |
| 报价 | `/api/security-snapshot`（无需订阅） | code/name/price/pre_close/open/high/low/vol/amount |
| 逐笔 | `/api/get-ticker`（需订阅 SubType=4） | time/price/vol/trade_count/bs_flag（dir 1→0 / 2→1 / 其它→2） |

分时与逐笔由 `FutuClient` 自动订阅一次；订阅额度用尽或桌面端拒绝时，
网关捕获异常并回落 TDX。

## 翻页与时间窗

`/api/history-kline` 从 `begin_time` 向 **新** 翻页，单页上限 1000（客户端取 370）：

* 请求带 `symbol`、`kl_type`、`rehab_type`、`begin_time`、`end_time`、`max_ack_kl_num`；
* 响应 `s2c.next_req_key` 原样放进下一页请求，直到为空；
* 网关先按周期估算覆盖 `start + count` 根的自然日窗口，翻完窗口后再取
  **最新** `start + count` 根，按 TDX 的 `start`（自最新向前偏移）/ `count` 截取；
* 分钟历史不含盘中当日，当日分时走 `/api/get-rt`。

## 已知限制

* 板块指数（HK0285 / US0467 这类）富途不覆盖，仍走 TDX；
* 逐笔没有偏移语义，`start > 0` 的请求直接回落 TDX；
* 快照不含五档盘口，前端按无深度降级展示；
* 历史 K 线有额度限制，复盘/回测建议把取到的数据落本地仓库复用；
* 桌面端未运行或未开启 HTTP 时，全部富途请求失败并自动回落 TDX。
