from datetime import UTC, datetime, timedelta

from app.models import EnvironmentProbe
from app.preflight import probe_reusable

NOW = datetime(2026, 11, 30, 4, 0, tzinfo=UTC)
FRESH_AFTER = NOW - timedelta(minutes=10)
URL = "http://10.128.18.201/OSPPortal/admin.htm"


def _probe(url: str = URL, minutes_ago: int = 1) -> EnvironmentProbe:
    return EnvironmentProbe(
        environment_id=None, url=url, finished_at=NOW - timedelta(minutes=minutes_ago)
    )


def test_recent_probe_for_same_url_is_reused():
    assert probe_reusable(_probe(), URL, FRESH_AFTER)


def test_stale_probe_is_not_reused():
    assert not probe_reusable(_probe(minutes_ago=30), URL, FRESH_AFTER)


def test_probe_for_another_url_is_not_reused():
    assert not probe_reusable(_probe(url="http://old/"), URL, FRESH_AFTER)


def test_missing_probe_is_not_reused():
    assert not probe_reusable(None, URL, FRESH_AFTER)