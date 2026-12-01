import json

from app.url_probe import describe, parse_output, retryable


def _line(**kwargs) -> bytes:
    return (json.dumps(kwargs, ensure_ascii=False) + "\n").encode()


def test_parse_output_reads_last_json_line():
    out = b"some noise\n" + _line(ok=True, status=200, title="x", bodyLen=12)
    assert parse_output(out)["status"] == 200


def test_parse_output_without_json_is_a_failure():
    assert parse_output(b"boom")["ok"] is False


def test_page_with_text_is_ok():
    ok, message = describe({"ok": True, "status": 200, "title": "登录", "bodyLen": 120})
    assert ok
    assert "登录" in message


def test_blank_page_is_not_ok():
    # 门户脚本 404 时 index 仍是 200，但正文一直是空的
    ok, message = describe({"ok": True, "status": 200, "title": "", "bodyLen": 0})
    assert not ok
    assert "正文为空" in message


def test_http_error_is_not_ok():
    ok, message = describe({"ok": True, "status": 500, "title": "", "bodyLen": 10})
    assert not ok
    assert "500" in message


def test_browser_error_is_not_ok():
    ok, message = describe({"ok": False, "error": "Timeout 6000ms exceeded."})
    assert not ok
    assert "Timeout" in message


def test_fast_network_errors_are_retried():
    for code in (
        "ERR_EMPTY_RESPONSE",
        "ERR_CONNECTION_CLOSED",
        "ERR_CONNECTION_RESET",
        "ERR_NETWORK_CHANGED",
    ):
        assert retryable({"ok": False, "error": f"page.goto: net::{code} at ..."})


def test_timeouts_are_retried():
    # Chromium 经 VPN 代理偶发挂住，超时也值得再试一次
    assert retryable({"ok": False, "error": "page.goto: Timeout 30000ms exceeded."})
    assert retryable({"ok": False, "error": "浏览器超时（40 秒）"})


def test_executor_errors_are_not_retried():
    assert not retryable({"ok": False, "error": "执行器缺少 probe-url.mjs"})
    assert not retryable({"ok": False, "error": "无法启动执行器浏览器：x"})


def test_success_is_not_retried():
    assert not retryable({"ok": True, "status": 200, "bodyLen": 10})