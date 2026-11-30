from datetime import UTC, datetime, timedelta

from app.recovery import owner_is_stale

CUTOFF = datetime(2026, 11, 27, 6, 0, tzinfo=UTC)


def test_owner_with_fresh_heartbeat_is_not_stale():
    assert not owner_is_stale(
        owner_worker_id="w1",
        owner_alive=True,
        started_at=CUTOFF - timedelta(hours=1),
        cutoff=CUTOFF,
    )


def test_owner_without_heartbeat_is_stale():
    assert owner_is_stale(
        owner_worker_id="w1",
        owner_alive=False,
        started_at=CUTOFF + timedelta(seconds=10),
        cutoff=CUTOFF,
    )


def test_legacy_run_without_owner_uses_started_at():
    assert not owner_is_stale(
        owner_worker_id=None,
        owner_alive=False,
        started_at=CUTOFF + timedelta(seconds=10),
        cutoff=CUTOFF,
    )
    assert owner_is_stale(
        owner_worker_id=None,
        owner_alive=False,
        started_at=CUTOFF - timedelta(seconds=1),
        cutoff=CUTOFF,
    )
    assert owner_is_stale(
        owner_worker_id=None, owner_alive=False, started_at=None, cutoff=CUTOFF
    )