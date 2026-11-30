"""失联 worker 的执行回收。

worker 启动和每 60 秒巡检会跑，API 的调度循环也会跑：worker 全部卡死时没有进程
能执行这段逻辑，界面上就会留下永远「执行中」的记录。
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, or_, select, update

from .config import get_settings
from .models import Run, WorkerHeartbeat
from .run_dependencies import resolve_run_dependents, sweep_blocked_dependents
from .taskstatus import refresh_task_status

STALE_MESSAGE = "worker 失联，本次执行被中断"
# 只收尾「已经被 worker 领走」的 run；queued 的还没有进程，不算失联
OCCUPYING_STATUSES = ("preparing", "running", "parsing")


def stale_cutoff(stale_seconds: int | None = None) -> datetime:
    seconds = stale_seconds or get_settings().worker_stale_seconds
    return datetime.now(UTC) - timedelta(seconds=seconds)


def owner_is_stale(
    *,
    owner_worker_id: str | None,
    owner_alive: bool,
    started_at: datetime | None,
    cutoff: datetime,
) -> bool:
    """有 owner 看心跳；老数据没有 owner，就看开始时间是否超出失联窗口。"""
    if owner_worker_id is not None:
        return not owner_alive
    return started_at is None or started_at < cutoff


async def recover_stale_runs(db, stale_seconds: int | None = None) -> int:
    """把拥有者已失联的 run 置为失败。返回回收条数。"""
    cutoff = stale_cutoff(stale_seconds)
    alive = select(WorkerHeartbeat.id).where(WorkerHeartbeat.heartbeat_at >= cutoff)
    owned_by_dead = and_(
        Run.owner_worker_id.is_not(None),
        Run.owner_worker_id.notin_(alive),
    )
    legacy_stale = and_(
        Run.owner_worker_id.is_(None),
        or_(Run.started_at.is_(None), Run.started_at < cutoff),
    )
    stuck = list(
        (
            await db.execute(
                select(Run.id).where(
                    Run.status.in_(OCCUPYING_STATUSES),
                    or_(owned_by_dead, legacy_stale),
                )
            )
        ).scalars()
    )

    # 顺手清掉一天前的历史心跳，表不会无限长
    await db.execute(
        delete(WorkerHeartbeat).where(
            WorkerHeartbeat.heartbeat_at < datetime.now(UTC) - timedelta(days=1)
        )
    )
    if not stuck:
        await db.commit()
        return 0

    affected = list(
        (
            await db.execute(select(Run.task_id).where(Run.id.in_(stuck)).distinct())
        ).scalars()
    )
    await db.execute(
        update(Run)
        .where(Run.id.in_(stuck))
        .values(
            status="failed",
            ended_at=datetime.now(UTC),
            error_message=STALE_MESSAGE,
        )
    )
    await sweep_blocked_dependents(db)
    for task_id in affected:
        await refresh_task_status(db, task_id)
    await db.commit()
    return len(stuck)


async def finish_run(db, run: Run, *, message: str) -> None:
    """手动强制结束：落终态、传播阻塞、重算任务状态（调用方负责 commit）。"""
    run.status = "failed"
    run.ended_at = datetime.now(UTC)
    run.error_message = message
    await resolve_run_dependents(db, run)
    await refresh_task_status(db, run.task_id)