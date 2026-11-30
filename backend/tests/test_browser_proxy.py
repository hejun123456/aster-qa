from app.browser_proxy import parse_routes, resolve_browser_proxy

ROUTES = (
    "10.128.18.201=http://127.0.0.1:8889, *.corp.example =http://127.0.0.1:8890"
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