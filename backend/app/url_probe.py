"""环境地址探测：由执行器起无头浏览器，回答「这次执行能不能打开被测系统」。

API 跑在 bridge 网络里，走代理/VPN 的内网地址它根本探不到；所以探测任务落到
worker 上执行，结果同时供执行前检查和环境列表的畅通状态使用。
"""

import asyncio
import json
from pathlib import Path

# 内网门户首屏可能要十几秒（见过 35MB 的前端包），脚本内部 goto 给 30 秒、
# 正文最多等 10 秒，这里再留出启动浏览器的余量
PROBE_TIMEOUT_SECONDS = 55.0

# 经 VPN 代理时 Chromium 偶发挂住（实测约 1/8），重试一次比让状态灯红五分钟准确。
# 真正不可达时一轮探活会多花一次超时预算，环境很多时再按环境做并发。
RETRY_DELAY_SECONDS = 1.0


def retryable(result: dict) -> bool:
    if result.get("ok"):
        return False
    error = str(result.get("error") or "")
    # 执行器本身有问题，重试没有意义
    return "缺少 probe-url.mjs" not in error and "无法启动执行器浏览器" not in error


async def run_probe(runner_root: Path, url: str, proxy_url: str | None) -> dict:
    """返回探测结果字典；任何失败都折成 {ok: False, error: ...}，不抛异常。"""
    result = await _run_probe_once(runner_root, url, proxy_url)
    if retryable(result):
        await asyncio.sleep(RETRY_DELAY_SECONDS)
        result = await _run_probe_once(runner_root, url, proxy_url)
    return result


async def _run_probe_once(runner_root: Path, url: str, proxy_url: str | None) -> dict:
    script = runner_root / "scripts" / "probe-url.mjs"
    if not script.exists():
        return {"ok": False, "error": "执行器缺少 probe-url.mjs"}
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(script),
            url,
            proxy_url or "",
            cwd=str(runner_root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(
            proc.communicate(), timeout=PROBE_TIMEOUT_SECONDS
        )
    except TimeoutError:
        if proc is not None:
            proc.kill()
            await proc.wait()
        return {"ok": False, "error": f"浏览器超时（{int(PROBE_TIMEOUT_SECONDS)} 秒）"}
    except OSError as exc:
        return {"ok": False, "error": f"无法启动执行器浏览器：{exc}"}
    return parse_output(stdout)


def parse_output(stdout: bytes) -> dict:
    for line in reversed(stdout.decode(errors="replace").strip().splitlines()):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return {"ok": False, "error": "执行器没有返回探测结果"}


def describe(result: dict) -> tuple[bool, str]:
    """把结果翻译成「能否执行」和一句给人看的话。

    页面 200 不等于能用：脚本 404 时门户会停在加载页，标题和正文都拿不到；
只有标题有值、正文还没渲染的过渡态仍算可打开。
    """
    if not result.get("ok"):
        return False, f"执行器打不开被测地址：{result.get('error') or '未知错误'}"
    status = result.get("status")
    body_len = int(result.get("bodyLen") or 0)
    if status is not None and status >= 400:
        return False, f"执行器打开被测地址返回 HTTP {status}"
    title = (result.get("title") or "").strip()
    if body_len == 0:
        # 登录页/加载过渡页常见「标题有了、正文还没渲染」，这不代表打不开；
        # 标题和正文都空才按白屏处理。
        if title:
            return True, (
                f"执行器可打开「{title}」 · HTTP {status or 200} · 首屏暂无正文"
            )
        return False, (
            f"页面 HTTP {status or 200} 但正文为空（可能脚本或接口加载失败）"
        )
    label = f"「{title}」" if title else ""
    return True, f"执行器打开正常{label} · HTTP {status or 200} · 正文 {body_len} 字"