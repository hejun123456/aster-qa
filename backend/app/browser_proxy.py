"""浏览器出口代理。

代理地址属于部署信息（哪台机器上的哪个 VPN 口），客户既不知道也不该配；
部署时用 BROWSER_PROXY_ROUTES 按目标主机声明。环境表上的 proxy_url 只是
历史/特例覆盖，界面上不再暴露。
"""

import fnmatch
from urllib.parse import urlparse

from .config import get_settings


def parse_routes(raw: str) -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    for item in raw.split(","):
        pattern, _, proxy = item.partition("=")
        pattern, proxy = pattern.strip(), proxy.strip()
        if pattern and proxy:
            routes.append((pattern, proxy))
    return routes


def resolve_browser_proxy(
    url: str | None, override: str | None = None, *, routes: str | None = None
) -> str | None:
    """按被测地址的主机找对应出口；环境上的覆盖值优先。"""
    if override:
        return override
    host = urlparse(url or "").hostname
    if not host:
        return None
    raw = get_settings().browser_proxy_routes if routes is None else routes
    for pattern, proxy in parse_routes(raw):
        if fnmatch.fnmatch(host, pattern):
            return proxy
    return None