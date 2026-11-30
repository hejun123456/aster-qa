"""执行队列的消费者。

刻意做成**独立进程**而不是 FastAPI 的 startup 后台任务：`uvicorn --reload` 在代码
变更时会重启进程，正在跑的一次执行（可能几十分钟）会被无声杀掉。

并发模型：
- 每个 worker 进程有多个槽位，一个槽位跑一个 run（一个项目 / 一个浏览器）；
- 全局并发上限 `max_concurrent_runs` 由数据库里的 AppSetting 控制，所有 worker 共享；
- 每个 worker 通过 `worker_heartbeats` 心跳证明自己活着，恢复逻辑只清理失联 worker 的 run，
  不会因为新 worker 启动就误杀其他 worker 正在跑的任务。

    uv run python worker.py
"""

import asyncio
import json
import logging
import os
import shutil
import signal
import socket
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.orm import aliased

from app import url_probe as probe_mod
from app.browser_proxy import resolve_browser_proxy
from app.case_versions import snapshot_case
from app.config import get_settings
from app.datasources import (
    load_environment_data_sources,
    referenced_data_sources,
)
from app.db import SessionLocal, engine
from app.environments import (
    RESERVED_KEYS,
    ensure_default_environment,
    load_environment_variables,
    referenced_variables,
)
from app.modelconfig import missing_fields
from app.models import (
    AppSetting,
    CaseResult,
    EnvironmentProbe,
    Feature,
    Project,
    ProjectEnvironment,
    ProjectFile,
    ProjectModelConfig,
    ProjectSessionConfig,
    ProjectSessionState,
    Run,
    RunBatch,
    RunDependency,
    TaskCase,
    TestCase,
    TestCaseVersion,
    TestTask,
    WorkerHeartbeat,
)
from app.project_files import referenced_file_keys, resolve_storage_path
from app.quality_gate import evaluate_gate
from app.recovery import STALE_MESSAGE, recover_stale_runs
from app.run_dependencies import (
    ensure_flow_result,
    resolve_run_dependents,
    sweep_blocked_dependents,
)
from app.runner import execute as exec_mod
from app.runner import parsers, persist, staging
from app.runner import session as session_mod
from app.taskstatus import ACTIVE_RUN_STATUSES, refresh_task_status
from app.webhook import enqueue

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("worker")

IDLE_POLL_SECONDS = 2.0
# 每个 worker 进程最多开几个槽位（实际能领到多少活还受全局 max_concurrent_runs 限制）
WORKER_CONCURRENCY = max(1, int(os.environ.get("WORKER_CONCURRENCY", "4")))
WORKER_ID = uuid.uuid4().hex
HEARTBEAT_SECONDS = 10
# 超过这个时间没心跳就认为 worker 失联；留出 3 个心跳周期的余量
WORKER_STALE_SECONDS = max(30, int(os.environ.get("WORKER_STALE_SECONDS", "90")))
# 编排节点一个用例一个 run；同一批次里已经检查过会话时，短时间内不再重复跑检查用例
SESSION_CHECK_GRACE_SECONDS = max(
    0, int(os.environ.get("SESSION_CHECK_GRACE_SECONDS", "120"))
)
# 环境列表的畅通状态：这么久没有新结果就再探一次
PROBE_REFRESH_SECONDS = max(60, int(os.environ.get("PROBE_REFRESH_SECONDS", "300")))
# 探测认领后没回写（worker 中途挂了）就允许别人重领
PROBE_CLAIM_STALE_SECONDS = 60
# 认领闸门的 advisory lock key：让「数活跃 run + 认领」在一个锁里完成
CLAIM_LOCK_KEY = 0x4153544551  # "ASTEQ"
_stopping = asyncio.Event()


# 项目级配置 → midscene 环境变量的字段映射
PROJECT_MODEL_ENV_KEYS = {
    "model_name": "MIDSCENE_MODEL_NAME",
    "model_family": "MIDSCENE_MODEL_FAMILY",
    "base_url": "MIDSCENE_MODEL_BASE_URL",
    "api_key": "MIDSCENE_MODEL_API_KEY",
    "init_config_json": "MIDSCENE_MODEL_INIT_CONFIG_JSON",
}


def project_model_overrides(config: ProjectModelConfig | None) -> dict[str, str]:
    """把项目级模型配置转成环境变量。

    逐字段覆盖：只填了模型名的项目会继续沿用全局的 api_key，全部留空就等于没配。
    """
    if config is None:
        return {}
    overrides: dict[str, str] = {}
    for field, env_key in PROJECT_MODEL_ENV_KEYS.items():
        value = getattr(config, field, None)
        if value:
            overrides[env_key] = value
    # 布尔值要单独处理：False 在这条链路上是有意义的取值，不能被 `if value` 当成空跳过
    if config.reasoning_enabled is not None:
        overrides["MIDSCENE_MODEL_REASONING_ENABLED"] = (
            "true" if config.reasoning_enabled else "false"
        )
    return overrides


def _build_env(
    runner_env: dict[str, str],
    staged: staging.StagedRun,
    runner_root: Path,
    project_overrides: dict[str, str] | None = None,
    secret_env: dict[str, str] | None = None,
    project_id: uuid.UUID | None = None,
    cache: bool = True,
    max_download_bytes: int = 50 * 1024 * 1024,
    session_state: Path | None = None,
    session_save_path: Path | None = None,
    data_sources: dict[str, dict] | None = None,
    proxy_url: str | None = None,
) -> dict[str, str]:
    """组装子进程环境。

    顺序很重要，后面的赢：
        父进程环境（node 需要 PATH/HOME）
      → runner/.env（全局默认）
      → 项目级模型配置（本次执行所属项目的覆盖）
      → 环境密钥（YAML 里用 ${{KEY}} 引用）
      → 本次执行的固定值（RUN_DIR / HEADLESS）

    必须显式注入：实测 `midscene-test` 根本不加载 .env，不注入连模型都调不通。
    """
    env = dict(os.environ)
    env.update(runner_env)
    # 执行器/浏览器不需要这些；别把数据库密码和平台签名密钥带进子进程
    for secret_key in (
        "DATABASE_URL",
        "SECRET_KEY",
        "ENVIRONMENT_SECRET_KEY",
        "POSTGRES_PASSWORD",
    ):
        env.pop(secret_key, None)
    env.update(project_overrides or {})
    env.update(secret_env or {})
    # 每个 run 一个独立的 MIDSCENE_RUN_DIR —— log 因此天然只含本次执行，
    # token 统计不需要记 offset、也不用按时间窗猜归属
    env["MIDSCENE_RUN_DIR"] = staging.runner_relative_run_dir(staged)
    # 缓存目录不能跟着 MIDSCENE_RUN_DIR 走，否则每次执行都是冷缓存。
    # 调试试跑可以按次关掉：读不到就既不读旧结果，也不会写坏共享缓存。
    if cache:
        env["QA_CACHE_DIR"] = str(staging.shared_cache_dir(runner_root, project_id))
    else:
        env.pop("QA_CACHE_DIR", None)
    env.setdefault("HEADLESS", "true")
    # 测试文件与下载产物都放在本次 run 的私有目录；路径以 JSON map 交给执行器，
    # YAML 里只出现逻辑 key，不出现宿主机路径。
    env["QA_FILES"] = json.dumps(staged.files, ensure_ascii=False)
    env["QA_FILES_DIR"] = str(staged.files_dir)
    env["QA_DOWNLOADS_DIR"] = str(staged.downloads_dir)
    env["QA_MAX_DOWNLOAD_BYTES"] = str(max_download_bytes)
    if session_state is not None:
        env["QA_SESSION_STATE"] = str(session_state)
    else:
        env.pop("QA_SESSION_STATE", None)
    if session_save_path is not None:
        env["QA_SESSION_SAVE_PATH"] = str(session_save_path)
    else:
        env.pop("QA_SESSION_SAVE_PATH", None)
    # 数据库密码只走子进程环境，不写进生成的 config / YAML / 报告。
    env["QA_DATASOURCES"] = json.dumps(data_sources or {}, ensure_ascii=False)
    # capture 节点把本次 run 的输出写到这个文件；工作进程在子进程结束后读取
    env["QA_FLOW_OUTPUT"] = str(staged.work_dir / "flow-outputs.json")
    if proxy_url:
        env["QA_PROXY_SERVER"] = proxy_url
    else:
        env.pop("QA_PROXY_SERVER", None)

    # 复刻参考实现的做法：每次执行换一个上游会话头，避免所有 run 挤在同一个会话里
    raw = env.get("MIDSCENE_MODEL_INIT_CONFIG_JSON")
    if raw:
        try:
            config = json.loads(raw)
            headers = config.setdefault("defaultHeaders", {})
            headers["x-opencode-session"] = f"ses_{uuid.uuid4().hex[:13]}"
            env["MIDSCENE_MODEL_INIT_CONFIG_JSON"] = json.dumps(config, ensure_ascii=False)
        except (json.JSONDecodeError, AttributeError):
            # 用户手写的 init config 不是合法 JSON，保持原样别搞坏
            log.warning("MIDSCENE_MODEL_INIT_CONFIG_JSON 不是合法 JSON，按原样传递")
    return env


OCCUPYING_STATUSES = ("preparing", "running", "parsing")


async def _global_limit(db) -> int:
    row = await db.get(AppSetting, 1)
    value = row.max_concurrent_runs if row is not None else WORKER_CONCURRENCY
    return max(1, min(32, int(value)))


async def claim_next(db) -> Run | None:
    """取下一个排队中的 run 并占位。

    全局并发闸门用 PostgreSQL advisory lock 串行化「数活跃 run + 认领」，
    否则多个 worker 可能同时读到「还没满」而一起超领。锁随事务提交/回滚释放。
    """
    await db.execute(select(func.pg_advisory_xact_lock(CLAIM_LOCK_KEY)))
    limit = await _global_limit(db)
    active = (
        await db.execute(
            select(func.count(Run.id)).where(Run.status.in_(OCCUPYING_STATUSES))
        )
    ).scalar_one()
    if active >= limit:
        return None

    # 编排 run 必须等所有前置「用例级成功」；进程 succeeded 但用例失败也不算。
    predecessor = aliased(Run)
    not_ready = exists(
        select(1)
        .select_from(RunDependency)
        .join(predecessor, predecessor.id == RunDependency.depends_on_run_id)
        .where(
            RunDependency.run_id == Run.id,
            or_(
                predecessor.status != "succeeded",
                func.coalesce(predecessor.failed, 0) != 0,
                func.coalesce(predecessor.passed, 0) < 1,
            ),
        )
    )
    stmt = (
        select(Run)
        .where(
            Run.status == "queued",
            ~not_ready,
            Run.flow_inputs_ready.is_not(False),
            Run.condition_passed.is_not(False),
        )
        .order_by(Run.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if run is None:
        return None
    run.status = "preparing"
    run.started_at = datetime.now(UTC)
    run.owner_worker_id = WORKER_ID
    # 任务状态是 run 的聚合值：认领时就要跟着变成「执行中」，否则列表里会一直显示
    # 「排队中」直到这次执行彻底结束
    await refresh_task_status(db, run.task_id)
    await db.commit()
    return run


async def collect_cases(db, run: Run) -> list[tuple[uuid.UUID | str, str, str]]:
    """这个 run 实际要执行哪些用例。

    task_cases 是任务创建时的快照（权威），再按 run 所属项目过滤 —— 跨项目回归会拆成
    多个 run，每个 run 只跑自己项目的用例，因为 YAML 里的 gotoUrl/BASE_URL 是项目级的。
    """
    if run.is_debug:
        # 调试试跑：YAML 直接挂在 run 上，没有任务可查。
        # 文件名故意不用 UUID —— 反查不到用例 id，结果落 NULL；随机 UUID 会撞外键。
        return [("debug", "", run.debug_yaml)] if run.debug_yaml else []
    if run.task_id is None:
        return []
    stmt = (
        select(TestCase.id, TestCase.name, TestCase.yaml_content)
        .join(TaskCase, TaskCase.case_id == TestCase.id)
        .join(Feature, Feature.id == TestCase.feature_id)
        .where(TaskCase.task_id == run.task_id, TestCase.is_active.is_(True))
        .order_by(TaskCase.position, TestCase.name)
    )
    if run.project_id is not None:
        stmt = stmt.where(Feature.project_id == run.project_id)
    if run.case_ids is not None:
        # 分片 run 只跑它分到的那批用例；空列表表示这一片没有用例，直接跳过
        case_ids: list[uuid.UUID] = []
        for raw in run.case_ids:
            try:
                case_ids.append(uuid.UUID(str(raw)))
            except (TypeError, ValueError):
                continue
        if not case_ids:
            return []
        stmt = stmt.where(TestCase.id.in_(case_ids))
    return [(row[0], row[1], row[2]) for row in (await db.execute(stmt)).all()]


async def bind_case_versions(
    db, cases: list[tuple[uuid.UUID | str, str, str]]
) -> dict[str, dict]:
    """把这次要执行的用例绑定到版本快照。

    优先用当前内容对应的最新版本；历史用例没有快照时在执行前补一版，
    保证执行记录能回到当时的 YAML，而不是今天的最新版本。
    """
    mapping: dict[str, dict] = {}
    for case_id, _name, yaml_text in cases:
        if not isinstance(case_id, uuid.UUID):
            continue
        case = await db.get(TestCase, case_id)
        if case is None:
            continue
        latest = (
            await db.execute(
                select(TestCaseVersion)
                .where(TestCaseVersion.case_id == case.id)
                .order_by(TestCaseVersion.version_no.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest is not None and latest.yaml_content == yaml_text:
            version = latest
        else:
            version = await snapshot_case(
                db,
                case,
                source="backfill",
                note="执行前自动留档",
                yaml_content=yaml_text,
            )
        mapping[str(case.id)] = {
            "version_id": str(version.id),
            "version_no": version.version_no,
        }
    return mapping


async def _latest_case_version(db, case_id: uuid.UUID) -> TestCaseVersion | None:
    return (
        await db.execute(
            select(TestCaseVersion)
            .where(TestCaseVersion.case_id == case_id)
            .order_by(TestCaseVersion.version_no.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _run_session_case(
    *,
    case: TestCase,
    runner_root: Path,
    runner_env: dict[str, str],
    project_overrides: dict[str, str],
    secret_vars: dict[str, str],
    variables: dict[str, str],
    base_url: str | None,
    project_id: uuid.UUID,
    settings,
    cache: bool,
    session_state: Path | None,
    save_path: Path | None,
    data_sources: dict[str, dict] | None = None,
    proxy_url: str | None = None,
) -> tuple[bool, str | None]:
    """跑一次登录/检查用例，不创建用户可见的 Run。"""
    run_id = uuid.uuid4()
    try:
        staged = staging.stage(
            runner_root=runner_root,
            run_id=run_id,
            cases=[(case.id, case.yaml_content)],
            base_url=base_url,
            retry=0,
            timeout_ms=settings.case_timeout_ms,
            variables=variables,
            files=[],
        )
    except (OSError, ValueError) as exc:
        return False, f"准备会话用例失败：{exc}"

    try:
        outcome = await exec_mod.execute(
            runner_root=runner_root,
            staged=staged,
            env=_build_env(
                runner_env,
                staged,
                runner_root,
                project_overrides,
                secret_vars,
                project_id=project_id,
                cache=cache,
                max_download_bytes=settings.max_download_bytes,
                session_state=session_state,
                session_save_path=save_path,
                data_sources=data_sources,
                proxy_url=proxy_url,
            ),
            timeout_ms=max(settings.case_timeout_ms * 2, 120_000),
        )
        summary = parsers.parse_summary(staged.result_dir)
        status, error = parsers.run_outcome(
            summary, cancelled=outcome.cancelled, timed_out=outcome.timed_out
        )
        if outcome.spawn_error:
            return False, outcome.spawn_error
        if status != "succeeded" or (summary.failed or 0) > 0:
            errors_text = "；".join(summary.errors) if summary.errors else ""
            detail = error or errors_text or "用例未通过"
            tail = (outcome.stdout_tail or "").strip()[-800:]
            return False, f"{detail}" + (f"\n{tail}" if tail else "")
        if (summary.total or 0) < 1:
            return False, "会话用例没有产出结果"
        if save_path is not None and not session_mod.is_readable_storage_state(save_path):
            return False, "登录用例执行了，但没有生成可用的 storageState"
        return True, None
    finally:
        shutil.rmtree(staged.work_dir, ignore_errors=True)


async def prepare_session(
    *,
    db,
    run: Run,
    env_row: ProjectEnvironment,
    runner_root: Path,
    runner_env: dict[str, str],
    project_overrides: dict[str, str],
    secret_vars: dict[str, str],
    plain_vars: dict[str, str],
    base_url: str | None,
    settings,
    cache: bool,
    force_refresh: bool = False,
    data_sources: dict[str, dict] | None = None,
) -> tuple[Path | None, bool, str | None]:
    """确保当前环境有可用会话。返回 (缓存路径, 是否刷新, 错误)。"""
    if run.project_id is None:
        return None, False, None
    config = await db.get(ProjectSessionConfig, env_row.id)
    if config is None or not config.enabled or config.login_case_id is None:
        return None, False, None
    login_case = await db.get(TestCase, config.login_case_id)
    if login_case is None:
        return None, False, "登录会话用例不存在，请重新配置"
    check_case = (
        await db.get(TestCase, config.check_case_id) if config.check_case_id else None
    )
    latest = await _latest_case_version(db, login_case.id)
    version_id = latest.id if latest else None
    url_hash = session_mod.base_url_hash(base_url)
    cache_path = session_mod.storage_state_path(
        runner_root, config.project_id, env_row.id
    )
    storage_path = session_mod.storage_relative_path(config.project_id, env_row.id)

    async def current_state() -> ProjectSessionState | None:
        return (
            await db.execute(
                select(ProjectSessionState).where(
                    ProjectSessionState.project_id == config.project_id,
                    ProjectSessionState.environment_id == env_row.id,
                )
            )
        ).scalar_one_or_none()

    def valid(state: ProjectSessionState | None) -> bool:
        if state is None or not cache_path.is_file():
            return False
        if not session_mod.is_readable_storage_state(cache_path):
            return False
        if state.login_case_id != login_case.id:
            return False
        if state.login_case_version_id != version_id:
            return False
        if state.base_url_hash != url_hash:
            return False
        age = datetime.now(UTC) - state.refreshed_at
        return age.total_seconds() <= config.ttl_seconds

    async def refresh(*, allow_partial: bool) -> tuple[bool, str | None]:
        state = await current_state()
        if state is None:
            state = ProjectSessionState(
                project_id=config.project_id,
                environment_id=env_row.id,
                login_case_id=login_case.id,
                login_case_version_id=version_id,
                storage_path=storage_path,
                base_url_hash=url_hash,
            )
            db.add(state)
        temp = cache_path.with_name(f".storage.{uuid.uuid4().hex}.tmp")
        temp.parent.mkdir(parents=True, exist_ok=True)
        ok, error = await _run_session_case(
            case=login_case,
            runner_root=runner_root,
            runner_env=runner_env,
            project_overrides=project_overrides,
            secret_vars=secret_vars,
            variables=plain_vars,
            base_url=base_url,
            project_id=config.project_id,
            settings=settings,
            cache=cache,
            session_state=None,
            save_path=temp,
            data_sources=data_sources,
            proxy_url=resolve_browser_proxy(base_url, env_row.proxy_url),
        )
        # 登录动作可能已经成功，只是落地页不符合登录用例的最后一条断言（例如门户首页
        # 404）。有检查用例时先保留这份 storageState，交给检查用例判断能否使用。
        if not ok and not session_mod.keep_partial_login_state(
            allow_partial=allow_partial,
            state_readable=session_mod.is_readable_storage_state(temp),
        ):
            temp.unlink(missing_ok=True)
            state.last_error = error
            await db.flush()
            return False, error
        session_mod.install_storage_state(temp, cache_path)
        state.login_case_id = login_case.id
        state.login_case_version_id = version_id
        state.storage_path = storage_path
        state.base_url_hash = url_hash
        state.refreshed_at = datetime.now(UTC)
        state.last_used_at = datetime.now(UTC)
        state.last_checked_at = datetime.now(UTC)
        state.last_error = error
        await db.flush()
        return True, None

    def check_is_fresh(current: ProjectSessionState | None) -> bool:
        if current is None or current.last_checked_at is None:
            return False
        age = datetime.now(UTC) - current.last_checked_at
        return age.total_seconds() <= SESSION_CHECK_GRACE_SECONDS

    async def run_check() -> tuple[bool, str | None]:
        assert check_case is not None
        return await _run_session_case(
            case=check_case,
            runner_root=runner_root,
            runner_env=runner_env,
            project_overrides=project_overrides,
            secret_vars=secret_vars,
            variables=plain_vars,
            base_url=base_url,
            project_id=config.project_id,
            settings=settings,
            cache=cache,
            session_state=cache_path,
            save_path=None,
            data_sources=data_sources,
            proxy_url=resolve_browser_proxy(base_url, env_row.proxy_url),
        )

    state = await current_state()
    if not force_refresh and valid(state):
        if check_case is None:
            if state is not None:
                state.last_used_at = datetime.now(UTC)
                state.last_error = None
                await db.flush()
            return cache_path, False, None
        if check_is_fresh(state):
            if state is not None:
                state.last_used_at = datetime.now(UTC)
                state.last_error = None
                await db.flush()
            return cache_path, False, None
        check_ok, _check_error = await run_check()
        if check_ok:
            if state is not None:
                state.last_used_at = datetime.now(UTC)
                state.last_checked_at = datetime.now(UTC)
                state.last_error = None
                await db.flush()
            return cache_path, False, None
        # 缓存看起来有效，但登录后页面打不开：进入刷新流程

    try:
        async with session_mod.session_lock(runner_root, config.project_id, env_row.id):
            state = await current_state()
            if not force_refresh and valid(state) and check_case is None:
                if state is not None:
                    state.last_used_at = datetime.now(UTC)
                    state.last_error = None
                    await db.flush()
                return cache_path, False, None
            ok, error = await refresh(
                allow_partial=check_case is not None and not force_refresh
            )
            if not ok:
                return None, False, error or "登录会话初始化失败"

            if check_case is not None and not force_refresh:
                check_ok, check_error = await _run_session_case(
                    case=check_case,
                    runner_root=runner_root,
                    runner_env=runner_env,
                    project_overrides=project_overrides,
                    secret_vars=secret_vars,
                    variables=plain_vars,
                    base_url=base_url,
                    project_id=config.project_id,
                    settings=settings,
                    cache=cache,
                    session_state=cache_path,
                    save_path=None,
                    data_sources=data_sources,
                    proxy_url=resolve_browser_proxy(base_url, env_row.proxy_url),
                )
                if not check_ok:
                    ok, error = await refresh(allow_partial=False)
                    if not ok:
                        return None, False, error or "登录会话刷新失败"
                    check_ok, check_error = await _run_session_case(
                        case=check_case,
                        runner_root=runner_root,
                        runner_env=runner_env,
                        project_overrides=project_overrides,
                        secret_vars=secret_vars,
                        variables=plain_vars,
                        base_url=base_url,
                        project_id=config.project_id,
                        settings=settings,
                        cache=cache,
                        session_state=cache_path,
                        save_path=None,
                        data_sources=data_sources,
                    )
                    if not check_ok:
                        return None, False, check_error or "登录会话检查失败"
            state = await current_state()
            if state is not None:
                state.last_used_at = datetime.now(UTC)
                state.last_checked_at = datetime.now(UTC)
                state.last_error = None
                await db.flush()
            return cache_path, True, None
    except OSError as exc:
        return None, False, f"登录会话缓存不可用：{exc}"


async def notify_batch_finished(db, run: Run) -> None:
    """本次 run 收尾后，如果它所属批次的所有 run 都进终态了，就发一次 batch.completed。

    批次状态是**现算的、不落库**（存一份就多一处会不一致的地方），所以「批次完成」
    这个时刻没有别的地方能判定，只能在最后一个 run 收尾时。

    幂等靠 `completed_notified_at` 的**条件更新**认领：worker 已经改成多槽位并行，
    最后两个 run 可能同时看到「所有 run 都终态」，只有一个能把 NULL 写成时间戳，
    另一个 rowcount=0 直接退出 —— 不会重复发 webhook、也不会重复入队 AI 评估。
    """
    if run.batch_id is None:
        return
    statuses = list(
        (await db.execute(select(Run.status).where(Run.batch_id == run.batch_id))).scalars()
    )
    if any(s in ACTIVE_RUN_STATUSES for s in statuses):
        return

    claimed = await db.execute(
        update(RunBatch)
        .where(
            RunBatch.id == run.batch_id,
            RunBatch.completed_notified_at.is_(None),
        )
        .values(completed_notified_at=datetime.now(UTC))
    )
    if claimed.rowcount == 0:
        return

    await enqueue(db, team_id=run.team_id, event="batch.completed", ref_id=run.batch_id)

    # 门禁结果在批次收尾时固化一次，之后任务配置变化不影响历史结论
    batch = await db.get(RunBatch, run.batch_id)
    task = await db.get(TestTask, batch.task_id) if batch and batch.task_id else None
    if batch is not None:
        gate = await evaluate_gate(db, batch, task)
        batch.gate_status = gate["status"]
        batch.gate_detail = gate
        if gate["status"] == "failed":
            await enqueue(
                db, team_id=run.team_id, event="quality_gate.failed", ref_id=batch.id
            )

    # AI 评估入队（不在这里调模型 —— worker 要赶紧去跑下一个任务）
    from app.ai_review import enqueue_batch_check

    await enqueue_batch_check(db, run.batch_id)
    # 先把 webhook / AI 排队的写入落库，再做聚合报告 —— 报告合并要读各 run 的产物，
    # 失败了也只影响展示层，不能回滚前面已经完成的入队
    await db.commit()
    try:
        await _merge_batch_report(run.batch_id)
    except Exception:
        # 聚合报告是展示层增强，任何异常都不能让批次收尾逻辑整体失败
        log.exception("批次聚合报告生成失败（不影响执行结果）")


def _report_json_is_v2(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("version") == 2


async def _merge_batch_report(batch_id: uuid.UUID) -> None:
    """批次收尾后，把这次执行下所有 run 的报告合并成一份任务级聚合报告。

    产物写在第一个 run 的工作目录下（`<work_dir>/batch-report/`），这样已有的
    保留策略和任务删除都会连带清掉它，不需要再维护一套生命周期。
    """
    runner_root = get_settings().runner_path
    script = runner_root / "scripts" / "merge-reports.mjs"
    if not script.exists():
        return

    async with SessionLocal() as db:
        rows = (
            await db.execute(
                select(Run, Project.name)
                .outerjoin(Project, Project.id == Run.project_id)
                .where(Run.batch_id == batch_id)
                .order_by(Run.created_at)
            )
        ).all()

    manifest: list[dict] = []
    host_dir: Path | None = None
    for run, project_name in rows:
        if not run.report_html_path:
            continue
        report = Path(run.report_html_path)
        if not report.exists():
            continue
        manifest.append(
            {
                "runId": str(run.id),
                "projectName": project_name or "",
                "status": run.status,
                "startedAt": run.started_at.isoformat() if run.started_at else None,
                "durationMs": run.duration_ms,
                "shardIndex": run.shard_index,
                "shardCount": run.shard_count,
                "htmlPath": str(report),
            }
        )
        if host_dir is None and run.work_dir:
            host_dir = Path(run.work_dir)

    if not manifest or host_dir is None:
        return
    try:
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(script),
            json.dumps(manifest, ensure_ascii=False),
            str(host_dir),
            cwd=str(runner_root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        log.warning("批次聚合报告生成超时：%s", batch_id)
        return
    except OSError as exc:
        log.warning("批次聚合报告生成失败（无法启动 node）：%s", exc)
        return

    if proc.returncode != 0:
        log.warning(
            "批次聚合报告生成失败（exit=%s）：%s",
            proc.returncode,
            (stderr or b"").decode(errors="replace")[-500:],
        )
        return
    log.info("批次 %s 聚合报告已生成：%s", batch_id, (stdout or b"").decode(errors="replace").strip()[-300:])


async def _render_report_markdown(runner_root: Path, report_path: Path) -> None:
    """把 HTML 报告转成 Markdown + 截图 + v2 结构化数据。

    转换交给执行器自己的 @midscene/core（node 子进程），平台不重复实现解析逻辑。
    失败只记日志 —— API 会把它当成正常降级，前端退回 Markdown。
    """
    if report_path.suffix.lower() != ".html":
        return
    markdown_dir = report_path.parent / "markdown"
    target = markdown_dir / "report.md"
    target_json = markdown_dir / "report.json"
    if target.exists() and _report_json_is_v2(target_json):
        return
    script = runner_root / "scripts" / "report-to-markdown.mjs"
    if not script.exists():
        return

    markdown_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = await asyncio.create_subprocess_exec(
            "node",
            str(script),
            str(report_path),
            str(markdown_dir),
            cwd=str(runner_root),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        log.warning("报告 Markdown 生成超时：%s", report_path)
        return
    except OSError as exc:
        log.warning("报告 Markdown 生成失败（无法启动 node）：%s", exc)
        return

    if proc.returncode != 0 or not target.exists():
        log.warning(
            "报告 Markdown 生成失败（exit=%s）：%s",
            proc.returncode,
            (stderr or b"").decode(errors="replace")[-500:],
        )


async def process(run_id: uuid.UUID) -> None:
    """准备 → 执行 → 落库。

    刻意拆成两段短事务：midscene 一次跑十几分钟，如果把 session 一直开着，
    并发槽位会长时间占着数据库连接（8 个槽位就是 8 条连接全程空等），
    高峰期容易把连接池打满。执行期间不放 session，跑完再开一段收尾。
    """
    settings = get_settings()
    runner_root = settings.runner_path

    # ---------------------------------------------------------------- 准备（短事务）
    async with SessionLocal() as db:
        run = await db.get(Run, run_id)
        if run is None:
            log.error("run %s 不存在", run_id)
            return

        try:
            runner_env = staging.load_runner_env(runner_root)
        except FileNotFoundError as exc:
            await _fail(db, run, str(exc))
            return

        cases = await collect_cases(db, run)
        if not cases:
            await _fail(db, run, "任务下没有可执行的用例")
            return
        env_row = None
        if run.environment_id:
            env_row = await db.get(ProjectEnvironment, run.environment_id)
        if env_row is None and run.project_id:
            env_name = (run.environment_name or "默认").strip() or "默认"
            env_row = (
                await db.execute(
                    select(ProjectEnvironment).where(
                        ProjectEnvironment.project_id == run.project_id,
                        ProjectEnvironment.name == env_name,
                    )
                )
            ).scalar_one_or_none()
            if env_row is None and env_name == "默认":
                env_row = await ensure_default_environment(db, run.project_id)

        session_config = (
            await db.get(ProjectSessionConfig, env_row.id) if env_row is not None else None
        )
        if session_config is not None and session_config.enabled and not run.is_debug:
            excluded = {
                session_config.login_case_id,
                session_config.check_case_id,
            } - {None}
            cases = [case for case in cases if case[0] not in excluded]
            if not cases:
                await _fail(db, run, "任务里只包含登录会话用例，没有可执行的普通用例")
                return
        # 报告里的用例名读脚本内的 name，改名不会自动同步过去，落盘前在这里对齐。
        # 试跑没有 TestCase 可对齐，保持 YAML 里的名字。
        named_cases = (
            [(case_id, "", yaml_text) for case_id, _name, yaml_text in cases]
            if run.is_debug
            else [
                (case_id, case_name, staging.with_case_name(yaml_text, case_name))
                for case_id, case_name, yaml_text in cases
            ]
        )
        # 执行记录要能回到这次真正执行的版本，而不是用例的最新版本。
        # 用已有的映射（恢复/重跑同一 run）或按最终落盘 YAML 现在绑定一次。
        # flow run 在 spawn 时预绑过版本（给阻塞节点用），真正执行时以落盘 YAML 为准重绑。
        if run.case_versions is None or run.run_kind == "flow":
            run.case_versions = await bind_case_versions(db, named_cases)
        cases = [(case_id, yaml_text) for case_id, _name, yaml_text in named_cases]

        project = await db.get(Project, run.project_id) if run.project_id else None
        task = await db.get(TestTask, run.task_id) if run.task_id else None
        retry = task.retry_count if task else 0

        # 模型一律来自项目级配置，没有全局兜底。
        # 入队时已经拦过一道，但配置可能在排队期间被改掉，这里再确认一次 ——
        # 否则会带着空配置去调 midscene，报出一堆看不懂的错。
        model_config = (
            await db.get(ProjectModelConfig, run.project_id) if run.project_id else None
        )
        gaps = missing_fields(model_config)
        if run.project_id is None:
            await _fail(db, run, "执行记录未关联项目，无法确定使用哪个模型")
            return
        if gaps:
            await _fail(
                db,
                run,
                f"项目「{project.name if project else run.project_id}」的大模型配置不完整，"
                f"缺少：{'、'.join(gaps)}",
            )
            return
        overrides = project_model_overrides(model_config)

        plain_vars: dict[str, str] = {}
        secret_vars: dict[str, str] = {}
        if env_row is not None:
            try:
                plain_vars, secret_vars = await load_environment_variables(db, env_row.id)
            except RuntimeError as exc:
                await _fail(db, run, str(exc))
                return
            run.environment_id = env_row.id
            run.environment_name = env_row.name
            run.environment_base_url = env_row.base_url

        # 编排前置的 capture 输出作为本节点的普通变量；同名时流程变量优先
        if run.flow_inputs:
            plain_vars = {
                **plain_vars,
                **{
                    str(key): _flow_input_value(value)
                    for key, value in run.flow_inputs.items()
                },
            }

        data_sources: dict[str, dict] = {}
        if env_row is not None:
            data_sources = await load_environment_data_sources(db, env_row.id)

        # 测试文件按环境绑定：同名 key 在不同环境可以对应不同文件。
        file_keys: set[str] = set()
        for _case_id, yaml_text in cases:
            file_keys |= referenced_file_keys(yaml_text)
        staged_file_inputs: list[tuple[str, Path, str]] = []
        if file_keys:
            if env_row is None:
                await _fail(db, run, "执行记录未关联环境，无法读取测试文件")
                return
            rows = list(
                (
                    await db.execute(
                        select(ProjectFile).where(
                            ProjectFile.environment_id == env_row.id,
                            ProjectFile.key.in_(file_keys),
                        )
                    )
                ).scalars()
            )
            missing = sorted(file_keys - {row.key for row in rows})
            if missing:
                await _fail(
                    db,
                    run,
                    f"环境「{env_row.name}」缺少用例引用的测试文件：{'、'.join(missing)}；"
                    "请在环境 → 测试文件里上传后重试。",
                )
                return
            for row in rows:
                try:
                    source = resolve_storage_path(settings.assets_path, row.storage_path)
                except ValueError:
                    await _fail(db, run, f"测试文件「{row.key}」路径非法")
                    return
                if not source.is_file():
                    await _fail(
                        db,
                        run,
                        f"测试文件「{row.key}」在磁盘上不存在；请重新上传",
                    )
                    return
                staged_file_inputs.append((row.key, source, row.original_name))

        base_url = (
            env_row.base_url
            if env_row is not None and env_row.base_url
            else (project.base_url if project else None)
        )

        # 用例引用了环境没配的变量时，midscene 在 collection 阶段就整份文件失败，
        # 界面上只剩一句 Undefined environment variable，看不出该补哪儿。
        referenced = {name for _, text in cases for name in referenced_variables(text)}
        missing = sorted(referenced - set(plain_vars) - set(secret_vars) - RESERVED_KEYS)
        if missing:
            await _fail(
                db,
                run,
                f"环境「{env_row.name if env_row is not None else '默认'}」缺少用例引用的变量："
                f"{'、'.join(missing)}；请在项目 → 环境变量里补上后重试。",
            )
            return

        wanted_data_sources = referenced_data_sources([text for _, text in cases])
        missing_data_sources = sorted(wanted_data_sources - set(data_sources))
        if missing_data_sources:
            await _fail(
                db,
                run,
                f"环境「{env_row.name if env_row is not None else '默认'}」缺少用例引用的数据库数据源："
                f"{'、'.join(missing_data_sources)}；请在环境 → 数据库里配置后重试。",
            )
            return

        debug_cache = run.debug_cache if run.is_debug else True
        session_state_path: Path | None = None
        session_used = False
        if session_config is not None and session_config.enabled and not run.is_debug:
            if env_row is None:
                await _fail(db, run, "登录会话需要环境，但执行记录未关联环境")
                return
            session_state_path, _refreshed, session_error = await prepare_session(
                db=db,
                run=run,
                env_row=env_row,
                runner_root=runner_root,
                runner_env=runner_env,
                project_overrides=overrides,
                secret_vars=secret_vars,
                plain_vars=plain_vars,
                base_url=base_url,
                settings=settings,
                cache=debug_cache,
                data_sources=data_sources,
            )
            if session_error:
                await _fail(db, run, f"登录会话准备失败：{session_error}")
                return
            session_used = session_state_path is not None

        try:
            staged = staging.stage(
                runner_root=runner_root,
                run_id=run.id,
                cases=cases,
                base_url=base_url,
                retry=retry,
                timeout_ms=settings.case_timeout_ms,
                variables=plain_vars,
                files=staged_file_inputs,
            )
        except (OSError, ValueError) as exc:
            await _fail(db, run, f"准备工作目录失败：{exc}")
            return

        run.work_dir = str(staged.work_dir)
        run.result_dir = str(staged.result_dir)
        env_label = env_row.name if env_row is not None else "默认"
        # 指纹要含项目级覆盖和环境变量名 —— 换了模型/环境就是换了配置，趋势图上的跳变要能归因
        run.env_hash = staging.env_fingerprint(
            {
                **runner_env,
                **overrides,
                "QA_ENV_NAME": env_label if env_row is not None else "",
                "QA_BASE_URL": base_url or "",
            },
            variables={**plain_vars, **{key: "" for key in secret_vars}},
            data_sources=data_sources,
        )
        run.status = "running"
        await db.commit()

        # session 马上要关，后面只用这些不可变的值
        log_base_url = base_url or "-"
        case_count = len(cases)

    log.info(
        "run %s 开始执行：%d 个用例，环境=%s，base_url=%s，模型=%s（%s配置）",
        run_id,
        case_count,
        env_label,
        log_base_url,
        overrides.get("MIDSCENE_MODEL_NAME") or runner_env.get("MIDSCENE_MODEL_NAME") or "-",
        "项目级" if overrides else "全局",
    )

    # 用例数 × 单用例超时，再留 1.5 倍余量和 5 分钟固定开销
    timeout_ms = int(settings.case_timeout_ms * case_count * 1.5) + 300_000

    async def poll_cancel() -> bool:
        async with SessionLocal() as check_db:
            flag = (
                await check_db.execute(
                    select(Run.cancel_requested).where(Run.id == run_id)
                )
            ).scalar_one_or_none()
            return bool(flag)

    outcome = await exec_mod.execute(
        runner_root=runner_root,
        staged=staged,
        env=_build_env(
            runner_env,
            staged,
            runner_root,
            overrides,
            secret_vars,
            project_id=run.project_id,
            cache=debug_cache,
            max_download_bytes=settings.max_download_bytes,
            session_state=session_state_path,
            data_sources=data_sources,
            proxy_url=resolve_browser_proxy(
                base_url, env_row.proxy_url if env_row is not None else None
            ),
        ),
        timeout_ms=timeout_ms,
        poll_cancel=poll_cancel,
    )

    # ---------------------------------------------------------------- 收尾（短事务）
    async with SessionLocal() as db:
        run = await db.get(Run, run_id)
        if run is None:
            # 执行期间记录被删了（正常不会发生：删任务会跳过执行中的任务）
            log.warning("run %s 在收尾时已不存在，跳过落库", run_id)
            return

        run.status = "parsing"
        await db.commit()

        if outcome.spawn_error:
            await _fail(db, run, outcome.spawn_error, staged)
            return

        summary = parsers.parse_summary(staged.result_dir)
        # 先清后建，保证 reparse 与首次解析结果一致（AI 调用是逐行追加的，不清会翻倍）
        await persist.clear_run_projection(db, run.id)
        await persist.apply_summary(db, run, summary)
        calls = parsers.parse_stats_log(staged.stats_log)
        await persist.apply_stats(db, run, calls)
        await persist.refresh_stability(db, _case_ids(summary))

        # 把 midscene 落在全局目录的最终报告搬进 run 私有目录
        report = staging.relocate_report(runner_root, staged, summary.midscene_run_id)
        report = report or _report_html(staged)
        if report:
            run.report_html_path = str(report)

        # 被失联回收误标过的 run（worker 其实还在跑）：以这次真实结果为准
        if run.error_message == STALE_MESSAGE:
            run.error_message = None
        run.status, error_message = parsers.run_outcome(
            summary, cancelled=outcome.cancelled, timed_out=outcome.timed_out
        )
        if error_message:
            run.error_message = error_message
        run.ended_at = datetime.now(UTC)
        if run.status in {"failed", "timed_out", "cancelled"} and outcome.stdout_tail:
            run.error_message = (run.error_message or "") + "\n" + outcome.stdout_tail[-2000:]

        # 区分「用例失败」和「非用例原因导致的失败」。上游模型额度用尽会让整批用例
        # 记成 failed，若照单全收，通过率会因为额度问题崩掉 —— 统计口径要能排除这些。
        if run.failed or run.status in {"failed", "timed_out"}:
            kind = parsers.classify_failure(parsers.read_tail(staged.stdout_path, 65_536))
            if kind:
                run.failure_kind = kind
                detail = {
                    "ai_quota": "模型调用额度用尽",
                    "ai_service": "模型服务返回错误",
                    "network": "网络不可达",
                }.get(kind, kind)
                run.error_message = f"[非用例原因] {detail}" + (
                    f"\n{run.error_message}" if run.error_message else ""
                )
                log.warning("run %s 归因为 %s，不计入通过率", run.id, kind)

        case_ids = [c.test_case_id for c in (await _case_rows(db, run.id)) if c.test_case_id]
        await persist.refresh_stability(db, case_ids)
        # 编排：前置失败/阻塞的后继在这里直接落成 blocked，不再等认领
        run.flow_outputs = _read_flow_outputs(staged)
        await ensure_flow_result(db, run)
        await resolve_run_dependents(db, run)
        await refresh_task_status(db, run.task_id)
        # 先把终态落库：后面的 webhook / AI 入队哪怕炸了，也不能让这次 run 卡在 parsing
        await db.commit()

        # 会话过期自动重试：只在用例失败、使用了缓存、不是模型/网络失败时做一次。
        # 子批次会正常出现在执行记录里，和手动「只重跑失败用例」同一套血缘。
        if (
            session_used
            and not run.is_debug
            and run.retry_of_run_id is None
            and run.failed
            and run.status == "succeeded"
            and run.failure_kind is None
            and session_config is not None
            and session_config.retry_on_expiry
            and run.run_kind != "flow"
            and run.task_id is not None
        ):
            failed_case_ids: list[uuid.UUID] = []
            for item in summary.cases:
                if item.status in {"success", "passed"} or not item.source_path:
                    continue
                case_id = staging.case_id_from_source_path(item.source_path)
                if case_id is not None and case_id not in failed_case_ids:
                    failed_case_ids.append(case_id)
            if failed_case_ids:
                current_env = (
                    await db.get(ProjectEnvironment, run.environment_id)
                    if run.environment_id
                    else None
                )
                config = (
                    await db.get(ProjectSessionConfig, current_env.id)
                    if current_env is not None
                    else None
                )
                if current_env is not None and config is not None:
                    _path, _refreshed, retry_error = await prepare_session(
                        db=db,
                        run=run,
                        env_row=current_env,
                        runner_root=runner_root,
                        runner_env=runner_env,
                        project_overrides=overrides,
                        secret_vars=secret_vars,
                        plain_vars=plain_vars,
                        base_url=base_url,
                        settings=settings,
                        cache=debug_cache,
                        force_refresh=True,
                        data_sources=data_sources,
                    )
                    if retry_error:
                        log.warning(
                            "run %s 会话过期重试前刷新登录失败：%s", run.id, retry_error
                        )
                    else:
                        task_row = await db.get(TestTask, run.task_id)
                        batch_row = (
                            await db.get(RunBatch, run.batch_id)
                            if run.batch_id
                            else None
                        )
                        if task_row is not None:
                            retry_batch = RunBatch(
                                task_id=run.task_id,
                                team_id=run.team_id,
                                iteration_id=run.iteration_id,
                                name=(
                                    (batch_row.name if batch_row else task_row.name)
                                    + "（会话过期重试）"
                                )[:128],
                                trigger="rerun",
                                parent_batch_id=run.batch_id,
                                environment_name=run.environment_name,
                                created_by=run.created_by,
                            )
                            db.add(retry_batch)
                            await db.flush()
                            retry_run = Run(
                                task_id=run.task_id,
                                team_id=run.team_id,
                                project_id=run.project_id,
                                batch_id=retry_batch.id,
                                iteration_id=run.iteration_id,
                                environment_id=run.environment_id,
                                environment_name=run.environment_name,
                                environment_base_url=run.environment_base_url,
                                status="queued",
                                case_ids=[str(case_id) for case_id in failed_case_ids],
                                retry_of_run_id=run.id,
                                created_by=run.created_by,
                            )
                            db.add(retry_run)
                            await refresh_task_status(db, run.task_id)
                            await db.commit()
                            log.warning(
                                "run %s 疑似会话过期，已刷新会话并排队重试 %d 个失败用例（batch=%s）",
                                run.id,
                                len(failed_case_ids),
                                retry_batch.id,
                            )

        # 报告转 Markdown（纯展示层，失败不影响执行结果）
        if run.report_html_path:
            await _render_report_markdown(runner_root, Path(run.report_html_path))

        try:
            await notify_batch_finished(db, run)
            await db.commit()
        except Exception:
            await db.rollback()
            log.exception("webhook / AI 评估入队失败（不影响本次执行结果）")

        log.info(
            "run %s 结束：status=%s passed=%s/%s 耗时=%sms AI调用=%d",
            run.id,
            run.status,
            run.passed,
            run.total,
            run.duration_ms,
            len(calls),
        )


async def _case_rows(db, run_id: uuid.UUID):
    return (await db.execute(select(CaseResult).where(CaseResult.run_id == run_id))).scalars()


def _case_ids(summary: parsers.SummaryData) -> list[uuid.UUID]:
    """从 summary 里反查出我们自己的用例 id。

    midscene 的 caseId/documentId 是内容哈希，两份内容相同的用例会撞成同一个值，
    所以只能靠 sourcePath（= 暂存文件名 = 用例 UUID）反查。
    """
    ids: list[uuid.UUID] = []
    for outcome in summary.cases:
        if outcome.source_path and (case_id := staging.case_id_from_source_path(outcome.source_path)):
            ids.append(case_id)
    return ids


def _read_flow_outputs(staged: staging.StagedRun) -> dict:
    path = staged.work_dir / "flow-outputs.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key)[:64]: value for key, value in list(data.items())[:100]}


def _flow_input_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _report_html(staged: staging.StagedRun) -> Path | None:
    """在 run 私有目录里找报告。

    优先 midscene 的 e2e 报告（自带截图时间线）；被 kill 掉、没生成 e2e 报告时
    退而用 playwright 的实时报告。
    """
    for pattern in ("midscene-e2e-*/index.html", "midscene-e2e-*.html", "playwright-*.html"):
        matches = sorted(
            staged.report_dir.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True
        )
        if matches:
            return matches[0]
    return None


async def _fail(db, run: Run, message: str, staged=None) -> None:
    run.status = "failed"
    run.error_message = message
    run.ended_at = datetime.now(UTC)
    if staged is not None:
        run.work_dir = str(staged.work_dir)
        run.result_dir = str(staged.result_dir)
    await ensure_flow_result(db, run)
    await resolve_run_dependents(db, run)
    await refresh_task_status(db, run.task_id)
    # 同样先落终态，再发通知；通知失败不能把失败也吞成「卡住」
    await db.commit()
    try:
        await notify_batch_finished(db, run)
        await db.commit()
    except Exception:
        await db.rollback()
        log.exception("webhook / AI 评估入队失败（不影响本次执行结果）")
    log.error("run %s 失败：%s", run.id, message)


def _install_signal_handlers() -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stopping.set)
        except NotImplementedError:
            pass


async def _register_worker() -> None:
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        row = await db.get(WorkerHeartbeat, WORKER_ID)
        if row is None:
            db.add(
                WorkerHeartbeat(
                    id=WORKER_ID,
                    hostname=socket.gethostname(),
                    pid=os.getpid(),
                    slots=WORKER_CONCURRENCY,
                    started_at=now,
                    heartbeat_at=now,
                )
            )
        else:
            row.hostname = socket.gethostname()
            row.pid = os.getpid()
            row.slots = WORKER_CONCURRENCY
            row.heartbeat_at = now
        await db.commit()
    log.info("worker %s 已注册（%s，pid=%s）", WORKER_ID[:8], socket.gethostname(), os.getpid())


async def _heartbeat_once() -> None:
    async with SessionLocal() as db:
        row = await db.get(WorkerHeartbeat, WORKER_ID)
        now = datetime.now(UTC)
        if row is None:
            db.add(
                WorkerHeartbeat(
                    id=WORKER_ID,
                    hostname=socket.gethostname(),
                    pid=os.getpid(),
                    slots=WORKER_CONCURRENCY,
                    started_at=now,
                    heartbeat_at=now,
                )
            )
        else:
            row.heartbeat_at = now
            row.slots = WORKER_CONCURRENCY
        await db.commit()


async def heartbeat_loop() -> None:
    """只要进程还活着就保持心跳。

    收到 SIGTERM 后 worker 还要把手上的 run 跑完才退出；这期间必须继续心跳，
    否则超过 worker_stale_seconds 就会被失联回收逻辑判死，正在跑的用例被误标失败。
    进程退出时任务会被 cancel，心跳行由 _deregister_worker 删除。
    """
    while True:
        try:
            await _heartbeat_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("worker 心跳写入失败")
        await asyncio.sleep(HEARTBEAT_SECONDS)


async def _deregister_worker() -> None:
    try:
        async with SessionLocal() as db:
            row = await db.get(WorkerHeartbeat, WORKER_ID)
            if row is not None:
                await db.delete(row)
                await db.commit()
    except Exception:
        log.exception("worker 注销失败（心跳过期后会被自动清理）")


async def read_global_limit() -> int:
    """读全局并发上限；读不到就退回环境变量/默认值。

    每 10 秒读一次，界面上改了不用重启 worker。
    """
    try:
        async with SessionLocal() as db:
            row = await db.get(AppSetting, 1)
    except Exception:
        log.exception("读取并发配置失败，沿用默认值")
        return WORKER_CONCURRENCY
    value = row.max_concurrent_runs if row is not None else WORKER_CONCURRENCY
    return max(1, min(32, int(value)))


async def worker_loop(slot: int, stop_evt: asyncio.Event) -> None:
    """一个并发槽位：认领一个 run、跑完、再认领下一个。

    多个槽位靠 `claim_next` 的 `FOR UPDATE SKIP LOCKED` 互不抢活 —— 一个任务里
    有多个功能/多个项目时会被拆成多个 run，这里就能同时跑起来。
    """
    while not _stopping.is_set() and not stop_evt.is_set():
        try:
            async with SessionLocal() as db:
                run = await claim_next(db)
            if run is None:
                try:
                    await asyncio.wait_for(_stopping.wait(), timeout=IDLE_POLL_SECONDS)
                except TimeoutError:
                    pass
                continue
            log.info("[%s slot %d] 认领 run %s", WORKER_ID[:8], slot, run.id)
            await process(run.id)
        except asyncio.CancelledError:
            break
        except Exception:
            # 单个 run 炸掉不能让 worker 死掉，否则队列后面全卡住
            log.exception("[%s slot %d] 处理队列时发生未预期异常，2 秒后继续", WORKER_ID[:8], slot)
            await asyncio.sleep(2)


async def _enqueue_due_probes(db) -> int:
    """给「已经很久没探测过」的环境排一次探测，环境列表的灯才能一直新鲜。

    shortcut: 探测在一个循环里串行跑，环境很多（几十个以上）时一轮刷新会被拉长，
    到时再按环境分组做并发。
    """
    cutoff = datetime.now(UTC) - timedelta(seconds=PROBE_REFRESH_SECONDS)
    busy = select(EnvironmentProbe.environment_id).where(
        EnvironmentProbe.finished_at.is_(None)
    )
    fresh = select(EnvironmentProbe.environment_id).where(
        EnvironmentProbe.finished_at >= cutoff
    )
    envs = list(
        (
            await db.execute(
                select(ProjectEnvironment).where(
                    ProjectEnvironment.base_url.is_not(None),
                    ProjectEnvironment.base_url != "",
                    ProjectEnvironment.id.notin_(busy),
                    ProjectEnvironment.id.notin_(fresh),
                )
            )
        ).scalars()
    )
    for env in envs:
        db.add(
            EnvironmentProbe(
                environment_id=env.id,
                url=env.base_url,
                proxy_url=resolve_browser_proxy(env.base_url, env.proxy_url),
            )
        )
    # 只留最近两天的结果，够界面看状态和排查，不至于无限长
    await db.execute(
        delete(EnvironmentProbe).where(
            EnvironmentProbe.finished_at < datetime.now(UTC) - timedelta(days=2)
        )
    )
    await db.commit()
    return len(envs)


async def _claim_probe(db) -> tuple[uuid.UUID, str, str | None] | None:
    stale = datetime.now(UTC) - timedelta(seconds=PROBE_CLAIM_STALE_SECONDS)
    row = (
        await db.execute(
            select(EnvironmentProbe)
            .where(
                EnvironmentProbe.finished_at.is_(None),
                or_(EnvironmentProbe.claimed_at.is_(None), EnvironmentProbe.claimed_at < stale),
            )
            .order_by(EnvironmentProbe.requested_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    row.claimed_at = datetime.now(UTC)
    row.worker_id = WORKER_ID
    job = (row.id, row.url, row.proxy_url)
    await db.commit()
    return job


async def probe_loop() -> None:
    """独立循环做环境探活：起浏览器要一两秒，不能占执行槽位。"""
    last_sweep = 0.0
    while not _stopping.is_set():
        try:
            now = time.monotonic()
            if now - last_sweep >= 60:
                last_sweep = now
                async with SessionLocal() as db:
                    queued = await _enqueue_due_probes(db)
                if queued:
                    log.info("环境探活入队 %d 个", queued)
            async with SessionLocal() as db:
                job = await _claim_probe(db)
            if job is None:
                try:
                    await asyncio.wait_for(_stopping.wait(), timeout=IDLE_POLL_SECONDS)
                except TimeoutError:
                    pass
                continue
            probe_id, url, proxy_url = job
            result = await probe_mod.run_probe(
                get_settings().runner_path, url, proxy_url
            )
            ok, message = probe_mod.describe(result)
            async with SessionLocal() as db:
                row = await db.get(EnvironmentProbe, probe_id)
                if row is not None:
                    row.finished_at = datetime.now(UTC)
                    row.ok = ok
                    row.message = message[:400]
                    row.http_status = result.get("status")
                    row.title = (result.get("title") or "")[:300] or None
                    row.body_len = int(result.get("bodyLen") or 0)
                    row.error = (result.get("error") or "")[:400] or None
                    await db.commit()
            if not ok:
                log.warning("环境探活失败 %s：%s", url, message)
        except asyncio.CancelledError:
            break
        except Exception:
            log.exception("环境探活异常，2 秒后继续")
            await asyncio.sleep(2)


async def supervise_slots() -> None:
    """按全局上限和我这个 worker 的槽位上限增减并发槽位。

    扩容立即生效；缩容只是给多出来的槽位**打个停止标记**，它会先把手上这个 run
    跑完再退出 —— 不能为了缩容把正在跑的测试杀掉。

    同时每 60 秒做一次失联 worker 的 run 恢复。
    """
    slots: dict[int, tuple[asyncio.Task, asyncio.Event]] = {}
    next_slot = 1
    last_recovery = 0.0
    try:
        while not _stopping.is_set():
            now = time.monotonic()
            if now - last_recovery >= 60:
                try:
                    async with SessionLocal() as db:
                        recovered = await recover_stale_runs(db, WORKER_STALE_SECONDS)
                    if recovered:
                        log.warning("恢复了 %d 个失联 worker 的 run", recovered)
                    # 安全网：补做阻塞传播 + 收尾那些已经全部终态但没发通知的批次
                    async with SessionLocal() as db:
                        blocked = await sweep_blocked_dependents(db)
                        batch_ids = {run.batch_id for run in blocked if run.batch_id}
                        for batch_id in batch_ids:
                            representative = (
                                await db.execute(
                                    select(Run).where(Run.batch_id == batch_id).limit(1)
                                )
                            ).scalar_one_or_none()
                            if representative is not None:
                                await notify_batch_finished(db, representative)
                        await db.commit()
                except Exception:
                    log.exception("失联 run 恢复/阻塞传播失败")
                last_recovery = now

            desired = min(await read_global_limit(), WORKER_CONCURRENCY)
            while len(slots) < desired:
                stop_evt = asyncio.Event()
                task = asyncio.create_task(worker_loop(next_slot, stop_evt))
                slots[next_slot] = (task, stop_evt)
                next_slot += 1
                log.info("并发槽位扩到 %d", len(slots))
            while len(slots) > desired:
                slot_id = max(slots)
                _, stop_evt = slots.pop(slot_id)
                stop_evt.set()
                log.info("并发槽位缩到 %d（槽位 %d 会在当前 run 结束后退出）", len(slots), slot_id)
            # 等 10 秒或等到停止信号，别用 sleep：否则退出要等满 10 秒
            try:
                await asyncio.wait_for(_stopping.wait(), timeout=10)
            except TimeoutError:
                pass
    finally:
        for _, stop_evt in slots.values():
            stop_evt.set()
        await asyncio.gather(*(task for task, _ in slots.values()), return_exceptions=True)


async def main() -> None:
    _install_signal_handlers()
    settings = get_settings()
    await _register_worker()
    heartbeat_task = asyncio.create_task(heartbeat_loop())
    probe_task = asyncio.create_task(probe_loop())
    try:
        log.info(
            "worker %s 启动，runner=%s，每进程槽位=%d，全局上限=%d（在「测试任务」页可调，10 秒内生效）",
            WORKER_ID[:8],
            settings.runner_path,
            WORKER_CONCURRENCY,
            await read_global_limit(),
        )

        async with SessionLocal() as db:
            recovered = await recover_stale_runs(db, WORKER_STALE_SECONDS)
            if recovered:
                log.warning("清理了 %d 个失联 worker 的 run", recovered)

        await supervise_slots()
    finally:
        heartbeat_task.cancel()
        probe_task.cancel()
        await asyncio.gather(heartbeat_task, probe_task, return_exceptions=True)
        await _deregister_worker()
        log.info("worker %s 停止", WORKER_ID[:8])
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
