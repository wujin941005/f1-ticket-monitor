# 🏎️ F1 回流票监控

监控 [久事体育](https://ztmen.jussyun.com/) 2026 F1 中国大奖赛各看台票务状态，发现回流票第一时间通过 [Bark](https://github.com/Finb/Bark) 推送到 iPhone。

## 特性

- 🔍 **轮询公开 API**，检测看台状态从「售罄」变为「有票」时推送
- 📱 **Bark 推送**，`timeSensitive` 穿透专注模式 + 响铃 30 秒
- 🌐 **HTTP 代理支持**，解决国内网络/CDN 限流问题
- 📝 **日志文件**，同时输出到终端和 `monitor.log`
- 🚨 **自监控**，连续 5 轮全部失败时 Bark 报警

## 原理

久事体育售票网站有一个公开的 API：

```
GET /cyy_gatewayapi/show/pub/v3/show_dynamic_data/{show_id}
```

返回看台级别的售票状态（`showDetailStatus`）：

| 状态 | 含义 |
|------|------|
| `LACK_OF_TICKET` | 售罄（补货中） |
| `ON_SALE` | 有票可买 |
| `NOT_YET_ON_SALE` | 未开售 |
| `SALE_END` | 已结束 |

每个看台下面有多个场次（三日票、周五、周六、周日单日票），`ON_SALE` 表示至少有一个场次有票。

## 快速开始

### 1. 安装

需要 Python ≥ 3.12 和 [uv](https://github.com/astral-sh/uv)：

```bash
git clone https://github.com/wujin941005/f1-ticket-monitor.git
cd f1-ticket-monitor
uv sync
```

### 2. 获取 Bark Key

1. 在 iPhone 上安装 [Bark App](https://apps.apple.com/app/bark/id1403753865)
2. 打开 Bark，复制推送 URL，格式为 `https://api.day.app/xxxxxx`
3. `xxxxxx` 就是你的 Bark Key

### 3. 配置

```bash
cp .env.example .env
```

编辑 `.env`，填入你的 Bark Key（代理可选）：

```bash
BARK_KEY=https://api.day.app/your_key_here
# PROXY=http://user:pass@host:port
```

### 4. 运行

```bash
# 快速测试（查一次就退出）
uv run monitor.py --once

# 持续监控（从 .env 读取配置，默认 30 秒间隔）
uv run monitor.py

# 自定义间隔（每 15 秒检查）
uv run monitor.py -i 15

# CLI 参数优先于 .env
uv run monitor.py --bark YOUR_KEY --proxy http://host:port
```

## 后台运行

推荐使用 `tmux` 或 `screen` 保持后台运行：

```bash
# 创建 tmux 会话（配置从 .env 自动读取）
tmux new-session -d -s f1 "cd /path/to/f1-ticket-monitor && uv run monitor.py"

# 查看运行状态
tmux a -t f1        # 进入会话
# Ctrl+B D           # 退出会话（不中断）

# 查看日志
tail -f monitor.log

# 停止监控
tmux kill-session -t f1
```

## 参数说明

| 参数 | 缩写 | 默认值 | 说明 |
|------|------|--------|------|
| `--bark` | `-b` | `.env` 中的 `BARK_KEY` | Bark Key 或完整 URL |
| `--interval` | `-i` | `30` | 轮询间隔（秒） |
| `--proxy` | `-p` | `.env` 中的 `PROXY` | HTTP 代理地址 |
| `--log` | `-l` | `monitor.log` | 日志文件路径 |
| `--once` | — | — | 只查一次就退出 |

CLI 参数优先于 `.env` 环境变量。

## 代理说明

久事体育 CDN 有反扫描机制（`http_anti_scan`），短时间内请求过多可能被临时封 IP。如果遇到 403 错误，可以：

1. **等待几分钟**，限流通常会自动解除
2. **使用 HTTP 代理**，通过 `--proxy` 参数指定

代理格式：
```
http://username:password@host:port
```

**流量消耗极低**：每次请求约 1.5 KB，4 个看台 30 秒间隔跑一天大概 17 MB。

## 监控的看台

默认监控以下看台（可在代码中修改 `F1_SHOWS` 字典）：

| 看台 | 位置 |
|------|------|
| A 看台 | 主看台（正对维修站） |
| B 看台 | T1-T4 弯道区 |
| H 看台 | 大直道尾 |
| K 看台 | T11-T13 弯道区 |

其他可选看台 ID：

| 看台 | Show ID |
|------|---------|
| A 看台-白金 | `6931340104da960001241d03` |
| E 看台 | `693152c604da960001255ee5` |
| 草地 | `693153534996310001259a9f` |

## 推送效果

<img src="assets/bark-notification.png" width="300" alt="Bark 推送通知">

连续 5 轮全部请求失败时，会收到「⚠️ F1 监控异常」告警推送。

## 日志示例

```
2026-03-11 00:01:35  🏎️ 启动！间隔 30s | Bark ✅ | 代理 ✅ proxy.example.com:8080 | 看台 A看台, B看台, H看台, K看台
2026-03-11 00:01:43  #1  🔴 售罄 A看台 | 🔴 售罄 B看台 | 🔴 售罄 H看台 | 🔴 售罄 K看台  [下次 30s]
2026-03-11 00:02:16  #2  🔴 售罄 A看台 | 🟢 有票 B看台 | 🔴 售罄 H看台 | 🔴 售罄 K看台  [🎉 有票！]
2026-03-11 00:02:16  ✅ Bark 已推送
```

## 购票渠道

收到推送后，打开以下任一渠道购票：

- **APP**：下载「久事体育」APP
- **支付宝**：搜索「久事体育」小程序
- **微信**：搜索「久事体育APP」小程序

## License

MIT
