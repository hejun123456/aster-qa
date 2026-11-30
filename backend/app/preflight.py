"""执行前预检：把「点了执行才失败」的问题提前说清楚。"""

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .api.task_common import resolve_run_groups
from .browser_proxy import resolve_browser_proxy
from .config import get_settings
from .environments import EnvironmentResolutionError, resolve_run_environments
from .modelconfig import missing_fields
from .models import (
    EnvironmentProbe,
    Project,
    ProjectEnvironment,
    ProjectModelConfig,
    ProjectModelHealth,
    TestTask,
    WorkerHeartbeat,
)
from .quota import project_month_usage

_PROBE_TIMEOUT = 5.0
# 执行器探活要起浏览器，留给它和 worker 轮询的时间。内网门户首屏可能十几秒
# （有一个 35MB 的前端包），所以按「慢页面」给预算。
_EXECUTOR_PROBE_WAIT = 30.0
# 这么久之内探过的结果直接复用：探活循环每 5 分钟一轮，预检通常不用等
_PROBE_FRESH_SECONDS = 600


def _check(
    key: str,
    ok: bool,
    message: str,
    *,
    severity: str = "error",
    overridable: bool = False,
    project_id=None,
    project_name: str | None = None,
) -> dict:
    return {
        "key": key,
        "ok": ok,
        "severity": "ok" if ok else severity,
        "message": message,
        "overridable": overridable,
        "project_id": str(project_id) if project_id else None,
        "project_name": project_name,
    }


def summarize_checks(checks: list[dict]) -> bool:
    """只有「不可覆盖的 error」才阻断执行。"""
    return not any(
        (not c["ok"]) and c["severity"] == "error" and not c["overridable"]
        for c in checks
    )


async def _probe_url(client: httpx.AsyncClient, url: str | None) -> tuple[bool, str]:
    if not url:
        return False, "没有配置被测地址"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False, "被测地址必须是 http/https URL"
    try:
        # 任何 HTTP 状态都算可达：401/404 说明服务在，只是路径/鉴权不同
        await client.get(url)
        return True, "被测地址可访问"
    except (httpx.HTTPError, OSError) as exc:
        if parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
            return (
                False,
                (
                    "平台侧无法访问 localhost（执行器若使用 host 网络仍可能可达）："
                    f"{type(exc).__name__}"
                ),
            )
        return False, f"被测地址不可访问：{type(exc).__name__}"


def probe_reusable(
    row: EnvironmentProbe | None, url: str, fresh_after: datetime
) -> bool:
    """同一个地址、最近探过、已有结论 —— 预检直接复用，不重复排队。"""
    return bool(
        row is not None
        and row.finished_at is not None
        and row.finished_at >= fresh_after
        and row.url == url
    )


async def _executor_probe_checks(
    db: AsyncSession,
    project_ids: set[uuid.UUID],
    environments: dict,
    project_urls: dict,
    project_names: dict,
) -> list[dict]:
    """被测地址检查：能复用最近的探测结果就复用，否则排给执行器现场探。"""
    early: dict[uuid.UUID, tuple[bool, str]] = {}
    targets: list[tuple[uuid.UUID, ProjectEnvironment, str]] = []
    for project_id in sorted(project_ids, key=str):
        env = environments.get(project_id)
        url = (env.base_url if env is not None else None) or project_urls.get(project_id)
        if not url:
            early[project_id] = (False, "没有配置被测地址")
            continue
        if env is None:
            # 环境解析失败，没有环境记录可挂，只能平台直连，结果仅供参考
            async with httpx.AsyncClient(
                timeout=_PROBE_TIMEOUT, trust_env=False, follow_redirects=False
            ) as client:
                early[project_id] = await _probe_url(client, url)
            continue
        targets.append((project_id, env, url))

    results: dict[uuid.UUID, tuple[bool, str]] = {}
    pending: list[tuple[uuid.UUID, EnvironmentProbe]] = []
    if targets:
        fresh_after = datetime.now(UTC) - timedelta(seconds=_PROBE_FRESH_SECONDS)
        latest = {
            row.environment_id: row
            for row in (
                await db.execute(
                    select(EnvironmentProbe)
                    .where(
                        EnvironmentProbe.environment_id.in_(
                            [env.id for _, env, _ in targets]
                        ),
                        EnvironmentProbe.finished_at.is_not(None),
                    )
                    .distinct(EnvironmentProbe.environment_id)
                    .order_by(
                        EnvironmentProbe.environment_id,
                        EnvironmentProbe.finished_at.desc(),
                    )
                )
            ).scalars()
        }
        for project_id, env, url in targets:
            row = latest.get(env.id)
            if (
                row is not None
                and row.finished_at is not None
                and probe_reusable(row, url, fresh_after)
            ):
                age = int(
                    (datetime.now(UTC) - row.finished_at).total_seconds() // 60
                )
                when = "刚刚" if age < 1 else f"{age} 分钟前"
                results[project_id] = (
                    bool(row.ok),
                    f"{when}的探测结果：{row.message or '没有结论'}",
                )
                continue
            fresh = EnvironmentProbe(
                environment_id=env.id,
                url=url,
                proxy_url=resolve_browser_proxy(url, env.proxy_url),
            )
            db.add(fresh)
            pending.append((project_id, fresh))

    if pending:
        await db.commit()
        remaining = {row.id for _, row in pending}
        deadline = time.monotonic() + _EXECUTOR_PROBE_WAIT
        while remaining and time.monotonic() < deadline:
            await asyncio.sleep(0.4)
            rows = (
                await db.execute(
                    select(EnvironmentProbe)
                    .where(
                        EnvironmentProbe.id.in_(remaining),
                        EnvironmentProbe.finished_at.is_not(None),
                    )
                    # 这些行是本事务里刚插入的，不刷新会一直读到 pending 快照
                    .execution_options(populate_existing=True)
                )
            ).scalars()
            for row in rows:
                remaining.discard(row.id)
        for project_id, row in pending:
            results[project_id] = (
                bool(row.ok),
                row.message
                or f"执行器 {int(_EXECUTOR_PROBE_WAIT)} 秒内没有回报探测结果（可能没有空闲执行器）",
            )

    checks: list[dict] = []
    for project_id in sorted(project_ids, key=str):
        if project_id in early:
            ok, message = early[project_id]
        else:
            ok, message = results.get(project_id, (False, "没有得到探测结果"))
        checks.append(
            _check(
                "base_url",
                ok,
                message,
                severity="warning",
                overridable=True,
                project_id=project_id,
                project_name=project_names.get(project_id),
            )
        )
    return checks


async def run_preflight(
    db: AsyncSession,
    task: TestTask,
    *,
    environment_name: str | None = None,
    environment_code: str | None = None,
) -> dict:
    settings = get_settings()
    project_ids = set(await resolve_run_groups(db, task))
    checks: list[dict] = []
    # 界面选了环境就用它；没选就按任务绑定的编码，展示用任务的名字快照
    requested_name = (environment_name or "").strip() or None
    label = requested_name or task.environment_name or "默认"

    if not project_ids:
        checks.append(_check("cases", False, "任务下没有可执行的用例"))
        return {
            "checks": checks,
            "can_run": False,
            "environment_name": label,
        }

    checks.append(
        _check("cases", True, f"共 {len(project_ids)} 个系统有待执行用例")
    )

    environments = {}
    try:
        environments = await resolve_run_environments(
            db,
            task,
            project_ids,
            environment_name=requested_name,
            environment_code=environment_code,
        )
        if requested_name is None:
            label = next(iter(environments.values())).name
        checks.append(
            _check("environment", True, f"环境「{label}」在所选系统下都存在")
        )
    except EnvironmentResolutionError as exc:
        checks.append(_check("environment", False, str(exc)))

    project_rows = (
        await db.execute(
            select(Project.id, Project.name, Project.base_url).where(
                Project.id.in_(project_ids)
            )
        )
    ).all()
    project_names = {row.id: row.name for row in project_rows}
    # 与执行时一致：环境没配地址就回落到项目地址
    project_urls = {row.id: row.base_url for row in project_rows}

    # 模型配置完整性
    configs: dict = {}
    for project_id in sorted(project_ids, key=str):
        config = await db.get(ProjectModelConfig, project_id)
        configs[project_id] = config
        gaps = missing_fields(config)
        checks.append(
            _check(
                "model_config",
                not gaps,
                "模型配置完整" if not gaps else f"模型配置还差：{'、'.join(gaps)}",
                project_id=project_id,
                project_name=project_names.get(project_id),
            )
        )

    # 模型健康：用最近一次巡检结果，不在这里额外烧 token
    health_rows = {
        row.project_id: row
        for row in (
            await db.execute(
                select(ProjectModelHealth).where(
                    ProjectModelHealth.project_id.in_(project_ids)
                )
            )
        ).scalars()
    }
    fresh_after = datetime.now(UTC) - timedelta(
        seconds=max(60, settings.model_health_interval_seconds) * 2
    )
    for project_id in sorted(project_ids, key=str):
        row = health_rows.get(project_id)
        name = project_names.get(project_id)
        if row is None or row.checked_at < fresh_after:
            checks.append(
                _check(
                    "model_health",
                    False,
                    "还没有近期的模型连通性记录，可先点「测试连接」",
                    severity="warning",
                    project_id=project_id,
                    project_name=name,
                )
            )
        elif row.status == "healthy":
            checks.append(
                _check(
                    "model_health",
                    True,
                    "模型连通正常",
                    project_id=project_id,
                    project_name=name,
                )
            )
        else:
            checks.append(
                _check(
                    "model_health",
                    False,
                    row.message or "模型健康检查未通过",
                    severity="error",
                    overridable=True,
                    project_id=project_id,
                    project_name=name,
                )
            )

    # 额度
    for project_id in sorted(project_ids, key=str):
        config = configs.get(project_id)
        quota = config.token_quota if config else None
        used = await project_month_usage(db, project_id)
        if quota and quota > 0 and used >= quota:
            checks.append(
                _check(
                    "quota",
                    False,
                    f"本月 token 已用尽（{used:,} / {quota:,}）",
                    project_id=project_id,
                    project_name=project_names.get(project_id),
                )
            )
        else:
            checks.append(
                _check(
                    "quota",
                    True,
                    f"本月已用 {used:,} tokens" + (f" / {quota:,}" if quota else "（不限）"),
                    project_id=project_id,
                    project_name=project_names.get(project_id),
                )
            )

    # 执行器在线（被测地址探活要靠它）
    stale_before = datetime.now(UTC) - timedelta(seconds=settings.worker_stale_seconds)
    online = (
        await db.execute(
            select(WorkerHeartbeat.id).where(WorkerHeartbeat.heartbeat_at >= stale_before)
        )
    ).first()
    checks.append(
        _check(
            "worker",
            online is not None,
            "执行器在线" if online is not None else "没有在线的执行器，任务会一直排队",
        )
    )

    # 被测地址：有执行器就让执行器开无头浏览器去探 —— 只有它才走环境代理，
    # 看到的结果才等于执行时看到的；没有执行器才退回平台直连。
    if online is not None:
        checks.extend(
            await _executor_probe_checks(
                db, project_ids, environments, project_urls, project_names
            )
        )
    else:
        async with httpx.AsyncClient(
            timeout=_PROBE_TIMEOUT, trust_env=False, follow_redirects=False
        ) as client:

            async def probe(project_id):
                env = environments.get(project_id)
                url = (env.base_url if env is not None else None) or project_urls.get(
                    project_id
                )
                ok, message = await _probe_url(client, url)
                checks.append(
                    _check(
                        "base_url",
                        ok,
                        message,
                        severity="warning",
                        overridable=True,
                        project_id=project_id,
                        project_name=project_names.get(project_id),
                    )
                )

            await asyncio.gather(*(probe(pid) for pid in sorted(project_ids, key=str)))

    return {
        "checks": checks,
        "can_run": summarize_checks(checks),
        "environment_name": label,
    }
