from app.browser_proxy import (
    list_proxy_options,
    parse_options,
    parse_routes,
    resolve_browser_proxy,
)

ROUTES = (
    "10.128.18.201=http://127.0.0.1:8889, *.corp.example =http://127.0.0.1:8890"
)

OPTIONS = (
    "sinopharm:国药司库:http://127.0.0.1:8889,"
    "cnpc:CNPC:socks5://u:p@127.0.0.1:11081"
)


def test_exact_host_routes_to_proxy():
    proxy = resolve_browser_proxy("http://10.128.18.201/OSPPortal", routes=ROUTES)
    assert proxy == "http://127.0.0.1:8889"


def test_wildcard_host_routes_to_proxy():
    proxy = resolve_browser_proxy("https://a.corp.example/x", routes=ROUTES)
    assert proxy == "http://127.0.0.1:8890"


def test_unmatched_host_goes_direct():
    assert resolve_browser_proxy("https://example.com", routes=ROUTES) is None


def test_environment_override_wins():
    proxy = resolve_browser_proxy(
        "http://10.128.18.201/", "http://other:1", routes=ROUTES
    )
    assert proxy == "http://other:1"


def test_malformed_entries_are_ignored():
    assert parse_routes("bad, =x, host=") == []


def test_vpn_code_override_resolves_to_url():
    proxy = resolve_browser_proxy("http://x/", "vpn:cnpc", options=OPTIONS)
    assert proxy == "socks5://u:p@127.0.0.1:11081"


def test_unknown_vpn_code_goes_direct():
    assert resolve_browser_proxy("http://x/", "vpn:nope", options=OPTIONS) is None


def test_options_only_expose_name():
    assert list_proxy_options(OPTIONS) == [
        {"code": "sinopharm", "name": "国药司库"},
        {"code": "cnpc", "name": "CNPC"},
    ]
    assert parse_options("bad, a::url, b:name:") == []