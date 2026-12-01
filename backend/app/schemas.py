import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ORM = ConfigDict(from_attributes=True)


class In(BaseModel):
    """所有写入模型的基类：拒绝未声明的字段，避免前端塞进意外字段。"""

    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------------------- 认证


class LoginIn(In):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PasswordChangeIn(In):
    old_password: str
    new_password: str = Field(min_length=6)


# ------------------------------------------------------------------------------- 用户


class UserTeamOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    name: str
    role: str


class UserOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    username: str
    email: str | None
    display_name: str | None
    # 内置卡通头像的 key（见前端 UserAvatar 的预设表）；空 = 用首字母头像
    avatar: str | None = None
    is_active: bool
    # 只有 list_users 带 with_teams=1 时才填（人员维护页要看「这人在哪些团队、什么角色」），
    # 其余场合是空列表，不加查询
    teams: list[UserTeamOut] = []


class UserCreate(In):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6)
    email: str | None = None
    display_name: str | None = None
    avatar: str | None = Field(default=None, max_length=32)


class UserUpdate(In):
    email: str | None = None
    display_name: str | None = None
    avatar: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=6)


class MeOut(UserOut):
    teams: list["TeamMembershipOut"]


# ------------------------------------------------------------------------------- 团队


class TeamOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    name: str
    description: str | None


class TeamCreate(In):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class TeamUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None


class TeamMembershipOut(BaseModel):
    model_config = ORM
    team_id: uuid.UUID
    role: str


class MemberOut(BaseModel):
    model_config = ORM
    user_id: uuid.UUID
    role: str
    user: UserOut


class MemberAdd(In):
    user_id: uuid.UUID
    role: str = "member"


class MemberUpdate(In):
    role: str


# ------------------------------------------------------------------- 项目 / 迭代 / 标签


class ProjectHealthOut(BaseModel):
    model_config = ORM
    status: str
    message: str | None = None
    model_name: str | None = None
    latency_ms: int | None = None
    checked_at: datetime | None = None
    source: str | None = None


class ProjectOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    code: str | None
    description: str | None
    base_url: str | None
    status: str
    # 项目是否已配置自己的大模型。没配就不允许执行该项目的用例，
    # 前端列表和用例页据此提示。默认 False，由路由填充。
    has_model_config: bool = False
    # 最近一次模型连通性巡检结果；由列表接口批量填充，避免 N+1
    model_health: ProjectHealthOut | None = None


class ProjectCreate(In):
    name: str = Field(min_length=1, max_length=128)
    code: str | None = None
    description: str | None = None
    base_url: str | None = None


class ProjectUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    code: str | None = None
    description: str | None = None
    base_url: str | None = None
    status: str | None = None


class ProjectFileOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    project_id: uuid.UUID
    environment_id: uuid.UUID
    key: str
    original_name: str
    content_type: str | None = None
    size: int
    sha256: str
    description: str | None = None
    created_by: uuid.UUID | None = None
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime


class ProjectFilePageOut(BaseModel):
    items: list[ProjectFileOut]
    total: int


class SessionStateOut(BaseModel):
    environment_id: uuid.UUID
    environment_name: str
    refreshed_at: datetime | None = None
    last_used_at: datetime | None = None
    last_error: str | None = None


class SessionConfigOut(BaseModel):
    project_id: uuid.UUID
    environment_id: uuid.UUID
    enabled: bool
    login_case_id: uuid.UUID | None = None
    check_case_id: uuid.UUID | None = None
    login_case_name: str | None = None
    check_case_name: str | None = None
    ttl_seconds: int = 1800
    retry_on_expiry: bool = True
    states: list[SessionStateOut] = []


class SessionConfigIn(In):
    enabled: bool = False
    login_case_id: uuid.UUID | None = None
    check_case_id: uuid.UUID | None = None
    ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    retry_on_expiry: bool = True


class ModelConfigOut(BaseModel):
    """项目级模型配置。

    **绝不包含 api_key 本身**，只给 api_key_set 表示是否已配。前端不需要知道密钥，
    只需要知道「配了没」和「要不要改」。
    """

    configured: bool = False
    # 还缺哪些必填项的中文名，用于界面直接说清楚「差什么」
    missing: list[str] = []
    model_name: str | None = None
    model_family: str | None = None
    base_url: str | None = None
    init_config_json: str | None = None
    api_key_set: bool = False
    # None = 跟随全局
    reasoning_enabled: bool | None = None
    # 每月 token 限额；None/0 = 不限
    token_quota: int | None = None
    # 本自然月已用（执行器 + 平台侧），用于界面上直接显示「用了多少 / 限额多少」
    month_tokens_used: int = 0
    model_health: ProjectHealthOut | None = None


class ModelConfigIn(In):
    """逐字段覆盖：留空的字段继续用全局配置。

    api_key 不能靠「留空即不变」表达，因为那样就没法清空它 —— 用 clear_api_key 显式清除。
    reasoning_enabled 用三态：不传=不改，clear_reasoning=恢复跟随全局，true/false=显式设置。
    """

    model_name: str | None = None
    model_family: str | None = None
    base_url: str | None = None
    init_config_json: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    reasoning_enabled: bool | None = None
    clear_reasoning: bool = False
    # 0 或不传 = 不改；要清空限额用 clear_token_quota
    token_quota: int | None = Field(default=None, ge=0)
    clear_token_quota: bool = False


class ModelConfigTestIn(In):
    """测试连接：留空的字段用已保存的配置，方便保存前先试。"""

    model_name: str | None = None
    base_url: str | None = None
    api_key: str | None = None


class ModelConfigTestOut(BaseModel):
    ok: bool
    # 直接可展示的一句话；失败时说明是地址、密钥还是网络的问题
    message: str
    latency_ms: int = 0


class IterationOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    version: str | None
    status: str
    start_date: date | None
    end_date: date | None


class IterationCreate(In):
    name: str = Field(min_length=1, max_length=64)
    version: str | None = None
    status: str = "planned"
    start_date: date | None = None
    end_date: date | None = None


class IterationUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    version: str | None = None
    status: str | None = None
    start_date: date | None = None
    end_date: date | None = None


class TagOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    color: str | None
    iteration_id: uuid.UUID | None
    description: str | None


class TagCreate(In):
    name: str = Field(min_length=1, max_length=64)
    color: str | None = None
    iteration_id: uuid.UUID | None = None
    description: str | None = None


class TagUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = None
    iteration_id: uuid.UUID | None = None
    description: str | None = None


# ------------------------------------------------------------------- 功能 / 测试用例


class FeatureOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    project_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    description: str | None
    requirement_ids: str | None
    stage: str
    iteration_id: uuid.UUID | None
    released_at: datetime | None
    created_by: uuid.UUID | None = None
    created_by_name: str | None = None
    updated_by_name: str | None = None


class FeatureCreate(In):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    requirement_ids: str | None = Field(default=None, max_length=255)
    iteration_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None


class FeatureUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    requirement_ids: str | None = Field(default=None, max_length=255)
    iteration_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None


class ReleaseIn(In):
    # 带上 stage_override='in_iteration' 的用例是否也一起转正
    cascade: bool = False


class BulkIds(In):
    ids: list[uuid.UUID] = Field(min_length=1)


class TestCaseOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    feature_id: uuid.UUID
    name: str
    description: str | None
    yaml_content: str
    priority: str | None
    defect_ids: str | None
    stage_override: str | None
    is_active: bool
    effective_stage: str
    # 用例编辑页要据此提示「这个项目还没配模型」，但用例本身只知道 feature，
    # 所以把 project_id 一并带上，省一次来回
    project_id: uuid.UUID | None = None
    # 最新版本号；前端版本历史入口用
    version_no: int | None = None
    created_by_name: str | None = None
    updated_by_name: str | None = None


class TestCaseBrief(BaseModel):
    model_config = ORM
    id: uuid.UUID
    feature_id: uuid.UUID
    name: str
    priority: str | None
    defect_ids: str | None
    is_active: bool
    effective_stage: str


class CaseOptionOut(BaseModel):
    """任务选择器里的用例叶子节点：只要够建树和显示优先级，不带 YAML。"""

    model_config = ORM
    id: uuid.UUID
    feature_id: uuid.UUID
    name: str
    priority: str | None


class TestCaseCreate(In):
    name: str = Field(min_length=1, max_length=128)
    yaml_content: str = Field(min_length=1)
    description: str | None = None
    priority: str | None = None
    defect_ids: str | None = Field(default=None, max_length=255)
    stage_override: str | None = None
    # 版本来源：手动 / AI 修复 / AI 草稿；不参与 TestCase 建表
    change_source: str | None = None
    change_note: str | None = None


class TestCaseUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    yaml_content: str | None = Field(default=None, min_length=1)
    description: str | None = None
    priority: str | None = None
    defect_ids: str | None = Field(default=None, max_length=255)
    stage_override: str | None = None
    is_active: bool | None = None
    change_source: str | None = None
    change_note: str | None = None


class YamlValidateIn(In):
    yaml_content: str


class CaseTableExportIn(In):
    yaml_content: str
    # 导出文件名/用例集列；为空时用功能名
    case_set_name: str | None = None


# ------------------------------------------------------------------ AI 生成用例


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class CaseDraftIn(In):
    """对话历史由前端整段回传；草稿另存 case_ai_drafts，这条链路本身无状态。"""

    messages: list[ChatMessage] = Field(min_length=1)
    # 当前正在迭代的 YAML，模型据此在原有基础上改
    current_yaml: str | None = None
    # append：只允许在已验证的步骤后追加；平台会校验前缀，被改写就丢弃这次结果
    mode: Literal["rewrite", "append"] = "rewrite"


class CaseDraftOut(BaseModel):
    reply: str
    # 模型回复里提取出的 YAML；这轮没给 YAML 时为 null
    yaml: str | None = None
    yaml_ok: bool = False
    yaml_errors: list[str] = []
    usage: dict = {}
    diff: str | None = None
    lock_violated: bool = False
    steps: list[dict] = []
    description: str | None = None
    test_cases: list[dict] = []


class AiDraftIn(In):
    """AI 对话草稿。对话原文会落库，敏感值请用 ${{KEY}} 占位符，不要发真实口令。"""

    messages: list[ChatMessage] = []
    yaml: str | None = None
    input: str = ""


class AiDraftOut(BaseModel):
    messages: list[ChatMessage] = []
    yaml: str | None = None
    input: str = ""


class TrialStepOption(In):
    case_index: int = Field(ge=0)
    step: int = Field(ge=0)
    # 只对 aiAct 生效
    cache: bool | None = None
    deep_locate: bool | None = None
    # 只对 aiWaitFor 生效：None = 不动
    timeout_ms: int | None = Field(default=None, ge=0, le=600_000)
    # 只对 aiAct 生效：balance 等于不写这个键
    effort: str | None = Field(default=None, pattern="^(fast|balance|deepThink)$")
    # 单步上下文（aiAct / aiAssert / aiWaitFor）：空串 = 删掉
    context: str | None = None
    # 只对 aiAssert 生效：失败文案，写在步骤级而不是 options 里
    message: str | None = None
    # upload / download 的步骤级字段
    prompt: str | None = None
    trigger: str | None = None
    file: str | None = None
    files: list[str] | None = None
    filename: str | None = None
    min_bytes: int | None = Field(default=None, ge=0)
    save_as: str | None = None
    # dbAssert 的步骤级字段
    datasource: str | None = None
    sql: str | None = None
    params: list[str | int | float | bool] | None = None
    column: str | None = None
    row: int | None = Field(default=None, ge=0)
    as_: str | None = Field(default=None, alias="as", pattern="^(number|string|boolean)$")
    tolerance: float | None = Field(default=None, ge=0)
    selector: str | None = None
    ignore_case: bool | None = None


class TrialRunIn(In):
    yaml_content: str
    # 目标 case 在文档里的位置 + 只跑到它的第 N 步
    step_limit: int = Field(ge=1, le=60)
    case_index: int | None = Field(default=None, ge=0)
    environment_name: str | None = None
    # 跨 run 的 AI 缓存默认开；单步可在 step_options 里覆盖
    cache: bool = True
    step_options: list[TrialStepOption] = []


class TrialRunOut(BaseModel):
    run_id: uuid.UUID
    steps: int
    case_count: int


class YamlValidateOut(BaseModel):
    ok: bool
    errors: list[str] = []
    case_count: int = 0
    steps: list[dict] = []
    test_cases: list[dict] = []


# ------------------------------------------------------------------- 任务 / 回归


class TaskOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    type: str
    description: str | None
    iteration_id: uuid.UUID | None
    status: str
    retry_count: int
    environment_name: str | None = None
    environment_code: str | None = None
    gate_enabled: bool = False
    gate_min_pass_rate: float | None = None
    gate_fail_on_p0: bool = False
    case_selection_mode: str
    # 创建人：列表要能显示并按创建人筛选；编辑/删除权限也按它判断
    created_by: uuid.UUID | None = None
    created_by_name: str | None = None
    # 定时计划摘要，由列表接口批量填充
    schedule_enabled: bool = False
    schedule_cron: str | None = None
    schedule_next_run_at: datetime | None = None
    schedule_last_status: str | None = None
    # 下面这些由列表接口聚合填充 —— 任务粒度的列表要能直接看出
    # 「组合了几个功能、多少用例、最近跑得怎么样」
    feature_count: int = 0
    case_count: int = 0
    last_batch_id: uuid.UUID | None = None
    last_batch_status: str | None = None
    last_run_at: datetime | None = None
    # 人审签名：列表上要一眼看出「这个任务有没有人签过」
    signed: bool = False
    signed_at: datetime | None = None


class TaskCreate(In):
    """建任务。一个任务就是一堆功能/用例的组合，所以可以在建的当下直接选。

    feature_ids 会连同其下启用中的用例一起快照进任务；case_ids 用于只挑单条用例。
    两者可以同时传，重复的用例按 id 去重。
    """

    name: str = Field(min_length=1, max_length=128)
    type: str = "case_run"
    description: str | None = None
    project_id: uuid.UUID | None = None
    iteration_id: uuid.UUID | None = None
    retry_count: int = Field(default=0, ge=0, le=5)
    environment_name: str | None = Field(default=None, max_length=64)
    environment_code: str | None = Field(default=None, max_length=96)
    gate_enabled: bool = False
    gate_min_pass_rate: float | None = Field(default=None, ge=0, le=1)
    gate_fail_on_p0: bool = False
    feature_ids: list[uuid.UUID] = []
    case_ids: list[uuid.UUID] = []
    flow_ids: list[uuid.UUID] = []
    tag_ids: list[uuid.UUID] = []
    run_now: bool = False


class TaskUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    iteration_id: uuid.UUID | None = None
    retry_count: int | None = Field(default=None, ge=0, le=5)
    environment_name: str | None = Field(default=None, max_length=64)
    environment_code: str | None = Field(default=None, max_length=96)
    gate_enabled: bool | None = None
    gate_min_pass_rate: float | None = Field(default=None, ge=0, le=1)
    gate_fail_on_p0: bool | None = None


class CaseFlowEdgeIn(In):
    case_id: uuid.UUID
    depends_on_case_id: uuid.UUID


class FlowConditionIn(In):
    variable: str = Field(min_length=1, max_length=64)
    op: Literal["eq", "ne", "contains", "gt", "lt"] = "eq"
    value: str | int | float | bool


class CaseFlowNodeIn(In):
    case_id: uuid.UUID
    x: float | None = None
    y: float | None = None
    condition: FlowConditionIn | None = None
    repeat_count: int = Field(default=1, ge=1, le=20)


class CaseFlowIn(In):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    nodes: list[CaseFlowNodeIn] = []
    edges: list[CaseFlowEdgeIn] = []


class CaseFlowSummaryOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    node_count: int = 0
    edge_count: int = 0
    current_version_no: int = 1
    updated_at: datetime


class CaseFlowNodeOut(BaseModel):
    case_id: uuid.UUID
    name: str
    feature_id: uuid.UUID
    feature_name: str
    priority: str | None
    position: int
    x: float | None = None
    y: float | None = None
    condition: FlowConditionIn | None = None
    repeat_count: int = 1
    depends_on: list[uuid.UUID] = []


class CaseFlowDetailOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    current_version_no: int = 1
    nodes: list[CaseFlowNodeOut]
    edges: list[CaseFlowEdgeIn]
    layers: list[list[uuid.UUID]] = []


class CaseFlowVersionOut(BaseModel):
    model_config = ORM
    version_no: int
    name: str
    change_source: str
    change_note: str | None = None
    created_at: datetime
    node_count: int = 0
    edge_count: int = 0


class CaseFlowVersionDetailOut(BaseModel):
    version_no: int
    name: str
    description: str | None
    nodes: list[CaseFlowNodeIn]
    edges: list[CaseFlowEdgeIn]
    change_source: str
    change_note: str | None = None
    created_at: datetime


class CaseFlowRunIn(In):
    environment_names: list[str] = []


class TaskFlowApplyIn(In):
    flow_id: uuid.UUID
    replace_dependencies: bool = False


class TaskDependencyIn(In):
    case_id: uuid.UUID
    depends_on_case_id: uuid.UUID


class TaskDependenciesIn(In):
    dependencies: list[TaskDependencyIn] = []


class TaskDependenciesOut(BaseModel):
    dependencies: list[TaskDependencyIn] = []


class TaskRunIn(In):
    """勾选多个环境时，每个环境各建一条执行记录。"""

    environment_names: list[str] = []
    environment_codes: list[str] = []


class TaskPreflightIn(In):
    environment_name: str | None = Field(default=None, max_length=64)
    environment_code: str | None = Field(default=None, max_length=96)


class CaseIdList(In):
    case_ids: list[uuid.UUID] = []


class TaskIdList(In):
    task_ids: list[uuid.UUID] = []


class TagIdList(In):
    tag_ids: list[uuid.UUID] = []


class FeatureIdList(In):
    feature_ids: list[uuid.UUID] = []


class RegressionCreate(In):
    """多选功能触发回归。

    允许跨项目（执行时按项目拆成多个 run），不允许跨团队。
    """

    name: str = Field(min_length=1, max_length=128)
    feature_ids: list[uuid.UUID] = Field(min_length=1)
    iteration_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] = []
    retry_count: int = Field(default=0, ge=0, le=5)
    run_now: bool = True


# ------------------------------------------------------------------------- 执行


class CaseResultOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    test_case_id: uuid.UUID | None
    test_case_version_id: uuid.UUID | None = None
    test_case_version_no: int | None = None
    source_path: str | None
    name: str | None
    case_index: int
    status: str
    blocked_reason: str | None = None
    attempt_count: int
    passed_after_retry: bool


class RunOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    task_id: uuid.UUID | None
    team_id: uuid.UUID
    project_id: uuid.UUID | None
    iteration_id: uuid.UUID | None
    status: str
    run_kind: str = "shard"
    midscene_status: str | None
    exit_code: int | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_ms: int | None
    total: int | None
    passed: int | None
    failed: int | None
    not_run: int | None
    passed_after_retry: int | None
    final_pass_rate: float | None
    first_pass_rate: float | None
    model_name: str | None
    error_message: str | None
    failure_kind: str | None = None
    environment_id: uuid.UUID | None = None
    environment_name: str | None = None
    environment_base_url: str | None = None


class RunProgressOut(BaseModel):
    done: int = 0
    total: int = 0
    percent: int = 0


class RunDetailOut(RunOut):
    """run 详情。后面这几个字段不是 runs 表的列，是接口现算的派生值，
    给默认值是为了让 model_validate(run) 能直接吃 ORM 对象，再由路由覆盖。"""

    work_dir: str | None = None
    report_available: bool = False
    # 调试试跑的逐步结果（含通过）：[{case_index, step, status, reason?}]
    step_results: list[dict] = []
    ai_calls: int = 0
    ai_total_tokens: int = 0
    ai_cost_ms: int = 0
    progress: RunProgressOut = Field(default_factory=RunProgressOut)
    depends_on_run_ids: list[uuid.UUID] = []


class RunListOut(BaseModel):
    items: list[RunOut]
    total: int


# --------------------------------------------------------------------- 执行批次


class BatchFeatureOut(BaseModel):
    """批次里某个功能的测试状态 —— 执行记录每行要展示的多个功能。"""

    feature_id: str
    name: str
    stage: str
    total: int
    passed: int
    failed: int
    blocked: int = 0


class BatchOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID | None = None
    # 上游测试任务：执行记录要能直接回答「这是哪个任务、任务里有什么」
    task_name: str | None = None
    task_type: str | None = None
    task_status: str | None = None
    task_feature_count: int = 0
    task_case_count: int = 0
    # 最近一次 AI 评估的结论（列表上直接展示，免得点进去才知道）
    ai_status: str | None = None
    ai_verdict: str | None = None
    team_id: uuid.UUID
    team_name: str | None = None
    iteration_id: uuid.UUID | None = None
    name: str
    trigger: str
    environment_name: str | None = None
    parent_batch_id: uuid.UUID | None = None
    gate_status: str | None = None
    gate_detail: dict | None = None
    created_at: datetime
    # 执行人（批次创建者），合规报告要写清楚是谁触发/执行了这次测试
    created_by: uuid.UUID | None = None
    created_by_name: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_ms: int = 0
    runs: int = 0
    project_count: int = 0
    total: int = 0
    passed: int = 0
    failed: int = 0
    # 因非用例原因（模型额度/配置/网络）被排除在统计之外的 run 数
    excluded_runs: int = 0
    # 因前置用例失败而没有执行的编排节点数
    blocked_runs: int = 0
    status: str
    features: list[BatchFeatureOut] = []


class BatchRunOut(BaseModel):
    """批次下的单个 run —— 一次 midscene 执行，只属于一个系统。"""

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    project_name: str | None = None
    status: str
    total: int | None = None
    passed: int | None = None
    failed: int | None = None
    duration_ms: int | None = None
    model_name: str | None = None
    failure_kind: str | None = None
    environment_name: str | None = None
    report_available: bool = False
    started_at: datetime | None = None
    shard_index: int | None = None
    shard_count: int | None = None
    run_kind: str = "shard"
    depends_on_run_ids: list[uuid.UUID] = []
    blocked_reason: str | None = None
    case_name: str | None = None
    loop_index: int | None = None
    loop_total: int | None = None


class BatchDetailOut(BatchOut):
    run_items: list[BatchRunOut] = []
    # 被前置用例阻塞、从未执行的用例（midscene 报告里没有它们，平台自己补）
    blocked_cases: list[dict] = []


class BatchListOut(BaseModel):
    items: list[BatchOut]
    total: int


# ------------------------------------------------------------- 人工签名 / webhook 配置


class SignoffInfo(BaseModel):
    model_config = ORM
    id: uuid.UUID
    case_hash: str
    case_count: int
    note: str | None
    signed_at: datetime
    signed_by: UserOut | None = None


class TaskSignoffOut(BaseModel):
    signed: bool
    # 签名时的用例集和现在对不上（有人改了用例/改了任务用例集）—— 签名不能再当有效
    stale: bool
    current_case_count: int
    signoff: SignoffInfo | None = None


class BatchSignoffInfo(BaseModel):
    id: uuid.UUID
    report_hash: str
    case_count: int
    passed: int
    failed: int
    note: str | None = None
    signed_at: datetime
    signed_by_name: str | None = None


class BatchSignoffOut(BaseModel):
    """某一次执行记录的报告签章状态。"""

    signed: bool
    stale: bool
    report_available: bool
    report_hash: str | None = None
    can_sign: bool = False
    signoff: BatchSignoffInfo | None = None


class SignoffIn(In):
    note: str | None = Field(default=None, max_length=500)


class WebhookOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    kind: str = "generic"
    url: str
    events: list[str]
    include_yaml: bool
    is_active: bool
    # 密钥只回「设没设」，永不回原文
    secret_set: bool
    created_by: uuid.UUID | None = None
    created_at: datetime
    last_delivery_at: datetime | None = None
    last_delivery_status: str | None = None


class WebhookCreate(In):
    name: str = Field(min_length=1, max_length=128)
    kind: str = "generic"
    url: str = Field(min_length=8, max_length=500)
    # generic 必须配；企业 IM 渠道的 URL 自带凭据，可以留空
    secret: str | None = Field(default=None, max_length=255)
    events: list[str] = Field(min_length=1)
    include_yaml: bool = False
    is_active: bool = True


class WebhookUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    kind: str | None = None
    url: str | None = Field(default=None, min_length=8, max_length=500)
    # 传了就是换密钥；不传保持原样
    secret: str | None = Field(default=None, max_length=255)
    events: list[str] | None = None
    include_yaml: bool | None = None
    is_active: bool | None = None


class WebhookDeliveryOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    event: str
    status: str
    attempts: int
    response_status: int | None
    response_snippet: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class SettingsOut(BaseModel):
    max_concurrent_runs: int
    run_shard_size: int
    ai_assess_failures_only: bool = False
    updated_at: datetime | None = None


class SettingsIn(In):
    """并发是全局上限；分片大小 0 表示一个系统一个 run，不分片。"""

    # 两个字段都是可选的：只改其中一个时不用把另一个也带上
    max_concurrent_runs: int | None = Field(default=None, ge=1, le=32)
    run_shard_size: int | None = Field(default=None, ge=0, le=50)
    ai_assess_failures_only: bool | None = None


class AiCheckOut(BaseModel):
    """AI 结论的统一形状：执行评估 / 签名预检 / 测试团队复盘共用。"""

    status: str
    verdict: str | None = None
    summary: str | None = None
    reasons: list[str] = []
    advice: list[str] = []
    # 执行评估的逐条失败诊断：{case, cause, owner: case|product|env, action}
    diagnoses: list[dict] = []
    # 团队复盘是整段 Markdown
    markdown: str | None = None
    model_name: str | None = None
    error: str | None = None
    created_at: datetime | None = None


class PreflightCheckOut(BaseModel):
    key: str
    ok: bool
    severity: str
    message: str
    overridable: bool = False
    project_id: uuid.UUID | None = None
    project_name: str | None = None


class PreflightOut(BaseModel):
    checks: list[PreflightCheckOut]
    can_run: bool
    environment_name: str


class WorkerRunOut(BaseModel):
    """执行器当前占用的 run；进度按已跑完的用例数推算。"""

    id: uuid.UUID
    task_id: uuid.UUID | None = None
    task_name: str | None = None
    batch_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    project_name: str | None = None
    status: str
    started_at: datetime | None = None
    case_count: int = 0
    progress: RunProgressOut = Field(default_factory=RunProgressOut)


class WorkerOut(BaseModel):
    id: str
    hostname: str | None = None
    pid: int | None = None
    slots: int
    started_at: datetime | None = None
    heartbeat_at: datetime | None = None
    age_seconds: int = 0
    active_runs: int = 0
    runs: list[WorkerRunOut] = []


class WorkerStatusOut(BaseModel):
    workers: list[WorkerOut]
    stale_workers: int = 0
    queued_runs: int = 0
    active_runs: int = 0
    max_concurrent_runs: int = 4
    worker_stale_seconds: int = 90
    avg_duration_ms: int | None = None
    oldest_queue_seconds: int | None = None


EnvironmentVariableMode = Literal["fixed", "random_string", "random_number"]


DataSourceDialect = Literal["mysql", "oceanbase", "postgres"]


class EnvironmentDataSourceOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    environment_id: uuid.UUID
    name: str
    dialect: DataSourceDialect
    host: str
    port: int
    database: str
    username: str
    ssl: bool
    charset: str
    connect_timeout_ms: int
    statement_timeout_ms: int
    max_rows: int
    password_set: bool


class ProjectDataSourceOut(EnvironmentDataSourceOut):
    environment_name: str


class EnvironmentDataSourceIn(In):
    name: str = Field(
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,31}$",
    )
    dialect: DataSourceDialect = "mysql"
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=3306, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=128)
    password: str | None = Field(default=None, max_length=512)
    ssl: bool = False
    charset: str = Field(default="utf8mb4", min_length=1, max_length=32)
    connect_timeout_ms: int = Field(default=5000, ge=500, le=60_000)
    statement_timeout_ms: int = Field(default=5000, ge=500, le=600_000)
    max_rows: int = Field(default=100, ge=1, le=10_000)

    @model_validator(mode="after")
    def _trim_text(self) -> "EnvironmentDataSourceIn":
        self.name = self.name.strip()
        self.host = self.host.strip()
        self.database = self.database.strip()
        self.username = self.username.strip()
        self.charset = self.charset.strip()
        for label, value in (
            ("名称", self.name),
            ("主机", self.host),
            ("数据库", self.database),
            ("用户名", self.username),
            ("字符集", self.charset),
        ):
            if not value:
                raise ValueError(f"{label}不能为空")
        return self


class DataSourceTestIn(EnvironmentDataSourceIn):
    # 编辑未保存的表单可以直接复用已存密码
    id: uuid.UUID | None = None


class DataSourceTestOut(BaseModel):
    ok: bool
    latency_ms: int | None = None
    server_version: str | None = None
    message: str | None = None


class EnvironmentVariableOut(BaseModel):
    id: uuid.UUID
    key: str
    value: str | None = None
    value_mode: EnvironmentVariableMode = "fixed"
    random_length: int | None = None
    is_secret: bool
    value_set: bool
    description: str | None = None


class EnvironmentOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    code: str
    base_url: str | None
    proxy_url: str | None = None
    # 环境选的网络出口 code（vpn:<code>）；界面只显示名称
    proxy_option: str | None = None
    is_default: bool
    variables: list[EnvironmentVariableOut] = []
    # 最近一次执行器侧探测结果；还没探过时为 None
    health_ok: bool | None = None
    health_checked_at: datetime | None = None
    health_message: str | None = None


class EnvironmentIn(In):
    name: str = Field(min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=512)
    proxy_url: str | None = Field(default=None, max_length=512)
    # 网络出口 code；空 = 直连
    proxy_option: str | None = Field(default=None, max_length=64)


class EnvironmentUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=512)
    proxy_url: str | None = Field(default=None, max_length=512)
    proxy_option: str | None = Field(default=None, max_length=64)


class EnvironmentVariableIn(In):
    key: str = Field(min_length=1, max_length=64)
    value: str | None = None
    # None = 旧客户端没传：新行按 fixed，已有行保留原模式
    value_mode: EnvironmentVariableMode | None = None
    random_length: int | None = Field(default=None, ge=1, le=128)
    is_secret: bool = False
    description: str | None = Field(default=None, max_length=255)
    clear: bool = False

    @model_validator(mode="after")
    def _random_length_required(self) -> "EnvironmentVariableIn":
        if (
            not self.clear
            and self.value_mode
            and self.value_mode != "fixed"
            and self.random_length is None
        ):
            raise ValueError("随机变量必须设置长度")
        return self


class EnvironmentVariablesIn(In):
    variables: list[EnvironmentVariableIn] = []


class ApiTokenOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    token_prefix: str
    scopes: list[str] = []
    created_at: datetime
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class ApiTokenCreateIn(In):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[str] = ["run", "read"]
    expires_at: datetime | None = None


class ApiTokenCreatedOut(ApiTokenOut):
    # 只在创建响应里出现一次，之后任何接口都不回明文
    token: str


class ScheduleOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    task_id: uuid.UUID
    cron: str
    timezone: str
    enabled: bool
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_batch_id: uuid.UUID | None = None
    last_status: str | None = None
    last_error: str | None = None
    overlap_skipped: int = 0


class ScheduleIn(In):
    cron: str = Field(min_length=1, max_length=64)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    enabled: bool = True


class CaseVersionOut(BaseModel):
    model_config = ORM
    id: uuid.UUID
    case_id: uuid.UUID
    version_no: int
    name: str
    description: str | None = None
    yaml_content: str
    priority: str | None = None
    defect_ids: str | None = None
    stage_override: str | None = None
    is_active: bool
    change_source: str
    change_note: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime


class CaseDiffOut(BaseModel):
    from_version: int
    to_version: int
    diff: str


class AiFixIn(In):
    run_id: uuid.UUID | None = None


class AiFixOut(BaseModel):
    run_id: uuid.UUID
    proposed_yaml: str
    explanation: str
    diff: str
    yaml_ok: bool
    yaml_errors: list[str] = []
    model_name: str | None = None


class GateOut(BaseModel):
    status: str
    passed: bool
    enabled: bool = False
    reasons: list[str] = []
    min_pass_rate: float | None = None
    fail_on_p0: bool = False
    total: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    not_run: int = 0
    failed_p0: int = 0
    execution_failures: int = 0
    excluded_runs: int = 0
    pass_rate: float | None = None


class CoverageOut(BaseModel):
    summary: dict = {}
    requirements: list[dict] = []


class CiRunOut(BaseModel):
    batch_id: uuid.UUID
    run_ids: list[uuid.UUID]
    case_count: int = 0
    gate: GateOut | None = None


class CiBatchOut(BaseModel):
    id: uuid.UUID
    status: str
    running: bool = False
    total: int = 0
    passed: int = 0
    failed: int = 0
    excluded_runs: int = 0
    environment_name: str | None = None
    gate: GateOut | None = None


MeOut.model_rebuild()
RunDetailOut.model_rebuild()
