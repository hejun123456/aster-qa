"""执行器与队列状态（只读，管理员可见）。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import func, select

from .. import runner as runner_mod
from ..config import get_settings
from ..deps import CurrentUser, DbSession, require_people_admin
from ..models import AppSetting, Project, Run, TestTask, WorkerHeartbeat
from ..schemas import RunProgressOut, WorkerOut, WorkerRunOut, WorkerStatusOut

router = APIRouter(tags=["workers"])

_OCCUPYING = ("preparing", "running", "parsing")
_TERMINAL = ("succeeded", "failed", "cancelled", "timed_out")


@router.get("/api/workers/status", response_model=WorkerStatusOut)
async def worker_status(user: CurrentUser, db: DbSession) -> WorkerStatusOut:
    await require_people_admin(db, user)
    settings = get_settings()
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=settings.worker_stale_seconds)

    rows = list(
        (
            await db.execute(
                select(WorkerHeartbeat).order_by(WorkerHeartbeat.heartbeat_at.desc())
            )
        ).scalars()
    )
    active_by_owner = {
        owner: count
        for owner, count in (
            await db.execute(
                select(Run.owner_worker_id, func.count(Run.id))
                .where(Run.status.in_(_OCCUPYING), Run.owner_worker_id.is_not(None))
                .group_by(Run.owner_worker_id)
            )
        ).all()
    }
    # 每个执行器手上具体是哪些 run；进度从 operations.jsonl 的流水推（用例粒度）
    runs_by_owner: dict[str, list[WorkerRunOut]] = {}
    for run, task_name, project_name in (
        await db.execute(
            select(Run, TestTask.name, Project.name)
            .outerjoin(TestTask, TestTask.id == Run.task_id)
            .outerjoin(Project, Project.id == Run.project_id)
            .where(Run.status.in_(_OCCUPYING), Run.owner_worker_id.is_not(None))
            .order_by(Run.started_at)
        )
    ).all():
        progress = RunProgressOut()
        if run.result_dir:
            progress = RunProgressOut(
                **runner_mod.read_progress(Path(run.result_dir), 0)
            )
        runs_by_owner.setdefault(run.owner_worker_id or "", []).append(
            WorkerRunOut(
                id=run.id,
                task_id=run.task_id,
                task_name=task_name,
                batch_id=run.batch_id,
                project_id=run.project_id,
                project_name=project_name,
                status=run.status,
                started_at=run.started_at,
                case_count=len(run.case_ids or []) or (1 if run.is_debug else 0),
                progress=progress,
            )
        )
    workers = [
        WorkerOut(
            id=row.id,
            hostname=row.hostname,
            pid=row.pid,
            slots=row.slots,
            started_at=row.started_at,
            heartbeat_at=row.heartbeat_at,
            age_seconds=max(0, int((now - row.heartbeat_at).total_seconds())),
            active_runs=active_by_owner.get(row.id, 0),
            runs=runs_by_owner.get(row.id, []),
        )
        for row in rows
        if row.heartbeat_at >= cutoff
    ]

    queued = int(
        (await db.execute(select(func.count(Run.id)).where(Run.status == "queued"))).scalar()
        or 0
    )
    active = int(
        (
            await db.execute(
                select(func.count(Run.id)).where(Run.status.in_(_OCCUPYING))
            )
        ).scalar()
        or 0
    )
    oldest = (
        await db.execute(
            select(func.min(Run.created_at)).where(Run.status == "queued")
        )
    ).scalar()
    avg_duration = (
        await db.execute(
            select(func.avg(Run.duration_ms)).where(
                Run.status.in_(_TERMINAL), Run.duration_ms.is_not(None)
            )
        )
    ).scalar()
    setting = await db.get(AppSetting, 1)

    return WorkerStatusOut(
        workers=workers,
        stale_workers=sum(1 for row in rows if row.heartbeat_at < cutoff),
        queued_runs=queued,
        active_runs=active,
        max_concurrent_runs=int(setting.max_concurrent_runs) if setting else 4,
        worker_stale_seconds=settings.worker_stale_seconds,
        avg_duration_ms=int(avg_duration) if avg_duration is not None else None,
        oldest_queue_seconds=(
            max(0, int((now - oldest).total_seconds())) if oldest else None
        ),
    )
