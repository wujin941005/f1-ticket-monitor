#!/usr/bin/env python3
"""
久事 F1 上海大奖赛 回流票监控机器人

Usage:
    uv run monitor.py --bark YOUR_KEY            # Bark 推送监控
    uv run monitor.py --bark YOUR_KEY -i 15      # 每15秒检查
    uv run monitor.py --proxy http://user:pass@host:port  # 走代理
    uv run monitor.py --once                     # 只查一次
"""

import argparse
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import quote

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── 2026 F1 中国大奖赛 · 上海国际赛车场 · 3月13-15日 ──────────
# show_dynamic_data API 是公开的，返回看台级别的售票状态
# 每个看台下有多个场次（三日票/周五/周六/周日），ON_SALE 表示至少有一个场次有票
F1_SHOWS = {
    "A看台": "693133c84996310001244e59",
    "B看台": "693132f64996310001244995",
    "H看台": "6931529204da960001255be6",
    "K看台": "693152ad04da960001255d56",
}

API_BASE = "https://ztmen.jussyun.com/cyy_gatewayapi/show/pub/v3/show_dynamic_data"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "terminal-src": "WEB",
    "src": "WEB",
    "x-requested-with": "XMLHttpRequest",
    "Referer": "https://ztmen.jussyun.com/",
}

STATUS_TEXT = {
    "LACK_OF_TICKET": "🔴 售罄",
    "ON_SALE": "🟢 有票",
    "NOT_YET_ON_SALE": "⚪ 未开售",
    "SALE_END": "⚫ 已结束",
}

# 连续错误超过此值时，通过 Bark 报警
ERROR_ALERT_THRESHOLD = 5

# 复用连接，避免每次请求都建 TCP/TLS 握手
session = requests.Session()
session.headers.update(HEADERS)
session.verify = False

log = logging.getLogger("f1")


def setup_logging(log_file: str | None = None):
    """配置日志：同时输出到终端和日志文件"""
    fmt = logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    log.setLevel(logging.INFO)

    # 终端输出
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    log.addHandler(sh)

    # 文件输出（5MB 轮转，保留 3 个备份）
    if log_file:
        fh = RotatingFileHandler(
            log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(logging.Formatter("%(asctime)s  %(message)s",
                                          datefmt="%Y-%m-%d %H:%M:%S"))
        log.addHandler(fh)


def check_ticket(show_id: str) -> str:
    """返回售票状态字符串"""
    try:
        resp = session.get(
            f"{API_BASE}/{show_id}",
            params={"src": "WEB", "terminalSrc": "WEB", "lang": "zh"},
            timeout=10,
        )
        data = resp.json()
        # 兼容 code="0" 和 statusCode=200 两种格式
        ok = data.get("code") == "0" or data.get("statusCode") == 200
        if ok and data.get("data"):
            return data["data"].get("showDetailStatus", "UNKNOWN")
        log.warning("异常响应: %s", data)
    except requests.exceptions.Timeout:
        log.warning("请求超时: %s", show_id)
    except Exception as e:
        log.warning("请求失败: %s - %s", show_id, e)
    return "ERROR"


def check_all() -> list[tuple[str, str]]:
    """返回 [(看台名, 状态), ...]"""
    return [(name, check_ticket(sid)) for name, sid in F1_SHOWS.items()]


def send_bark(key: str, title: str, body: str, call: bool = False):
    """发送 Bark 推送"""
    base = key.rstrip("/") if key.startswith("http") else f"https://api.day.app/{key}"
    params = {
        "group": "F1票务",
        "level": "timeSensitive",
        "icon": "https://upload.wikimedia.org/wikipedia/commons/thumb/3/33/F1.svg/240px-F1.svg.png",
    }
    if call:
        params["call"] = "1"
    try:
        resp = requests.get(
            f"{base}/{quote(title, safe='')}/{quote(body, safe='')}",
            params=params,
            timeout=10,
        )
        if resp.ok:
            log.info("✅ Bark 已推送")
        else:
            log.warning("⚠️ Bark 推送异常: %s", resp.text)
    except Exception as e:
        log.warning("⚠️ Bark 推送失败: %s", e)


def notify_ticket(key: str, available: list[str]):
    """有票通知（响铃）"""
    body_lines = [f"🟢 {name}" for name in available]
    body_lines.append("")
    body_lines.append("2026 F1 中国大奖赛 · 3月13-15日")
    body_lines.append("📍 上海国际赛车场")
    body_lines.append("👉 快去久事体育抢票！")
    send_bark(key, "🏎️ F1 回流票来了！", "\n".join(body_lines), call=True)


def notify_error(key: str, error_count: int):
    """连续错误报警（不响铃）"""
    send_bark(key, "⚠️ F1 监控异常",
              f"已连续 {error_count} 次请求失败\n请检查网络或代理是否正常")


def display(results: list[tuple[str, str]], count: int, interval: int):
    """输出当前状态（适配后台运行）"""
    has = any(s == "ON_SALE" for _, s in results)

    status_line = " | ".join(
        f"{STATUS_TEXT.get(s, '❓' + s)} {n}" for n, s in results
    )
    suffix = "🎉 有票！" if has else f"下次 {interval}s"
    log.info("#%d  %s  [%s]", count, status_line, suffix)


def load_env():
    """从 .env 文件加载环境变量（不覆盖已有的）"""
    env_file = Path(__file__).parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def main():
    load_env()

    p = argparse.ArgumentParser(description="🏎️ F1 回流票监控")
    p.add_argument("--bark", "-b", default=os.environ.get("BARK_KEY"), help="Bark key 或 URL (或设 BARK_KEY 环境变量)")
    p.add_argument("--interval", "-i", type=int, default=30, help="间隔秒数 (默认30)")
    p.add_argument("--proxy", "-p", default=os.environ.get("PROXY"), help="HTTP 代理 (或设 PROXY 环境变量)")
    p.add_argument("--log", "-l", default="monitor.log", help="日志文件 (默认 monitor.log)")
    p.add_argument("--once", action="store_true", help="只查一次")
    args = p.parse_args()

    setup_logging(None if args.once else args.log)

    if args.proxy:
        session.proxies = {"http": args.proxy, "https": args.proxy}

    if args.once:
        results = check_all()
        display(results, 1, 0)
        available = [n for n, s in results if s == "ON_SALE"]
        if available and args.bark:
            notify_ticket(args.bark, available)
        sys.exit(0 if not available else 2)

    proxy_label = "✅ " + args.proxy.split("@")[-1] if args.proxy else "❌"
    log.info("🏎️ 启动！间隔 %ds | Bark %s | 代理 %s | 看台 %s",
             args.interval, "✅" if args.bark else "❌",
             proxy_label, ", ".join(F1_SHOWS.keys()))

    count = 0
    prev: dict[str, str] = {}
    consecutive_errors = 0
    error_alerted = False

    while True:
        try:
            count += 1
            results = check_all()
            display(results, count, args.interval)

            # 统计本轮错误
            errors = sum(1 for _, s in results if s == "ERROR")
            if errors == len(results):
                consecutive_errors += 1
                # 连续全部失败达到阈值，报警一次
                if consecutive_errors >= ERROR_ALERT_THRESHOLD and not error_alerted:
                    if args.bark:
                        notify_error(args.bark, consecutive_errors)
                    error_alerted = True
            else:
                if error_alerted:
                    log.info("✅ 网络恢复正常")
                consecutive_errors = 0
                error_alerted = False

            # 新出现的有票看台
            newly = [n for n, s in results if s == "ON_SALE" and prev.get(n) != "ON_SALE"]
            if newly and args.bark:
                notify_ticket(args.bark, newly)

            prev = {n: s for n, s in results}
            time.sleep(args.interval)
        except KeyboardInterrupt:
            log.info("👋 拜拜！")
            break
        except Exception as e:
            log.warning("⚠️ %s，重试中...", e)
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
