# Aster QA

[English](README.en.md) | **简体中文**

[![CI](https://github.com/whalezhao/aster-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/whalezhao/aster-qa/actions/workflows/ci.yml)
[![Website](https://img.shields.io/badge/website-live-4f8cff)](https://whalezhao.github.io/aster-qa/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**AI 驱动的测试用例与回归管理平台。** 从需求/功能到用例、执行、报告、AI 诊断，一条链路走完。

> 项目主页：https://whalezhao.github.io/aster-qa/

Aster（星芒）取意「从一个点辐射出所有用例」—— 也是 logo 的由来。

> 用例由 AI 生成与维护，人只做审阅和签名；执行结果由 AI 读取真实产物做逐条诊断；
> 全绿批次不调模型，直接给结论。

---

## 功能

- **项目 / 功能 / 迭代 / 标签**：测试资产的组织层级，功能带需求编号（禅道 / Jira）。
- **AI 生成与迭代用例**：自然语言对话产出可执行 YAML（流式输出），AI 自行判断哪些步骤启用缓存。
- **任务与批量执行**：一个任务 = 一组功能的快照；跨项目自动拆成多次运行，单项目用例过多时按「单 run 用例数」分片，支持多 worker 水平扩容与全局并发上限。
- **执行前预检**：模型连通性、环境、额度、被测地址、执行器在线状态一次看清；模型异常会阻断并给出原因。
- **执行记录**：批次 / run / 用例 / 报告四级下钻；执行结果绑定执行当时的用例版本，可从执行记录直接查看那版 YAML，不会跳到最新版本。报告以用例为第一层，步骤带关键帧时间线与回放、执行明细（参数 / 输出 / 日志 / 推理过程）。
- **只重跑失败用例**：从批次或单次执行里挑出失败用例重组批次，沿用原环境，父子批次可追溯。
- **CI/CD 与质量门禁**：团队 API Token 触发执行、查询批次状态；按最低通过率 / P0 失败数给 CI 返回门禁结论。
- **定时回归**：每个任务一条 cron（含时区），重叠时自动跳过，失败可通知。
- **环境与变量**：项目下多套环境（开发 / 预发 / 生产），普通变量走 `${KEY}`，密钥只注入进程环境（`${{KEY}}`）并加密存储。
- **测试文件库**：按环境上传测试数据（图片 / PDF / Excel 等），用例用 `upload` 节点按 key 引用；同一个 key 在不同环境可以指向不同文件。`download` 节点可等待下载、校验文件名/大小，并把下载产物保留在执行记录里。
- **数据库比对**：按环境配置 MySQL / OceanBase（MySQL 模式）/ PostgreSQL 只读连接，用例用 `dbAssert` 节点把页面取值和数据库列值做精确/容差比较。
- **用例依赖编排**：项目级可复用的编排模板，可跨功能选用例并设置前置依赖；编排节点按依赖顺序执行，无依赖分支并行，前置失败时后续节点阻塞；未编排的用例仍按原有分片并发执行。
- **环境登录会话保持**：在环境列表里指定登录用例（可选检查用例），执行前优先复用该环境的浏览器 `storageState`；会话失效时自动重新登录，并可按配置自动重试失败用例。
- **通知渠道**：通用 Webhook（HMAC 签名）+ 企业微信 / 飞书 / 钉钉 / Slack 机器人。
- **合规执行报告**：一次执行跨多个项目时，自动把各 run 的报告合并成一份正式报告（报告编号、执行范围、结果汇总、失败详情），支持打印 / 导出 PDF 和按执行记录电子签章（一次只签一条执行记录）；报告内容变更后原签章自动失效。
- **AI 执行评估**：读取失败用例的真实执行步骤与失败理由，给出根因、责任归属（改用例 / 产品 / 环境）和逐条建议。全绿批次不调模型，用奖杯卡片收尾。
- **AI 修复用例**：基于失败证据生成修改后的 YAML 和 diff，人工确认后才保存为新版本。
- **用例版本历史**：创建 / 保存 / AI 修复 / 回滚都留快照，可 diff、可回滚；回滚产生新版本，不删历史。
- **人工签名**：对任务用例集做内容指纹签名，用例变更后自动标记「已过期」。
- **Webhook**：`task.signed` / `batch.completed` / `batch.assessed` / `quality_gate.failed` / `schedule.failed` / `model.unhealthy`，HMAC 签名 + 指数退避重试。
- **统计**：通过率、Wilson 置信下界、首次通过率、Flaky 榜单、Token 用量、需求覆盖矩阵。
- **团队复盘**：AI 汇总一段时间内的执行情况并给优化建议。
- **项目级模型配置与 token 限额**：不提供全局模型；每个项目自己指定模型，按月限额可拦截执行与 AI 调用。
- **深浅色主题、AI 助手、语音朗读。**

## 截图

| 工作台 | AI 生成用例 |
|:---:|:---:|
| ![](docs/screenshots/dashboard.png) | ![](docs/screenshots/case-draft.png) |

| 用例级报告 · 关键帧回放 | 合规执行报告 · 电子签章 |
|:---:|:---:|
| ![](docs/screenshots/keyframes.png) | ![](docs/screenshot-report.png) |

| 执行详情 · 分片与 AI 结论 | 执行记录列表 |
|:---:|:---:|
| ![](docs/screenshot-execution.png) | ![](docs/screenshots/executions.png) |

| 报告签章 · 选择执行记录 | 统计与 AI 复盘 |
|:---:|:---:|
| ![](docs/screenshots/signoff.png) | ![](docs/screenshots/stats.png) |

更多截图和项目主页：https://whalezhao.github.io/aster-qa/

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | React 18 · Vite · Ant Design 5 · Ant Design X · TanStack Query |
| 后端 | FastAPI · SQLAlchemy 2 (async) · Alembic · PostgreSQL 17 |
| 执行器 | Node 20 · Playwright · midscene-test（每个 run 一个独立工作目录） |
| 部署 | Docker Compose |

## 快速开始（Docker Compose）

前置：Docker + Docker Compose v2。

```bash
git clone https://github.com/whalezhao/aster-qa.git
cd aster-qa

cp .env.example .env
# 编辑 .env：至少改 POSTGRES_PASSWORD 和 SECRET_KEY
#   SECRET_KEY 生成：openssl rand -base64 48

docker compose up -d --build
```

服务：

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| web | http://localhost:8080 | 前端（nginx，反代 /api 与 /reports） |
| api | http://localhost:8000 | FastAPI（/docs 可看接口） |
| worker | — | 执行队列消费者，内含 Node + Chromium |

初始化管理员并登录：

```bash
docker compose exec api python seed.py admin admin123 默认团队
```

然后打开 http://localhost:8080。

> worker 镜像包含 Chromium，首次构建约 1.5GB；只调界面可以只起 `postgres api web`。

如果构建时容器访问不了 PyPI / npm（企业代理、DNS 受限），用脚本 + host 网络构建：

```bash
BUILD_NETWORK=host bash scripts/docker-build.sh
docker compose up -d
```

### 第一次使用

1. 用 `admin / admin123` 登录（登录后可在右上角改密码）。
2. 进入「项目」→ 新建项目，填被测地址（Base URL）。
3. 进入项目详情 →「大模型配置」→ 填写模型名、模型族、接入地址、API Key。
   **平台不提供全局模型，项目没配好模型就不能生成/执行。**
4. 新建功能 → 打开功能 →「用 AI 写用例」，描述要测什么。
5. 新建测试任务，勾选功能并执行；执行记录里看结果与 AI 诊断。

### 测试文件上传与下载

在「系统详情 → 环境与变量 → 环境行 → 测试文件」上传 fixture，文件只对当前环境生效。记下文件 key（例如 `INVOICE_PDF`），用例里直接引用：

```yaml
cases:
  - name: 上传发票并下载回执
    steps:
      - upload:
          prompt: 点击「上传发票」，在文件选择框里选择 PDF
          file: INVOICE_PDF
      - aiAssert: 页面显示上传成功
      - download:
          trigger: 点击「下载回执」
          filename: 回执.pdf
          minBytes: 1
      - aiAssert: 页面提示下载成功
```

`upload` 支持 `files: [KEY1, KEY2]`；`download` 的 `filename` / `minBytes` 可选。下载产物会保留在执行详情页的「下载产物」里，并随执行产物按保留策略清理。

### 数据库比对

在「系统详情 → 环境与变量 → 环境行 → 数据库」添加连接。支持 MySQL 8.x、OceanBase MySQL 兼容模式和 PostgreSQL；建议使用只读账号，只授予 `SELECT`。

用例里用 `dbAssert` 节点比较页面值和数据库值：

```yaml
cases:
  - name: 核对订单金额
    steps:
      - aiAct: 打开订单详情页
      - dbAssert:
          datasource: QA_DB
          sql: SELECT payable_amount FROM orders WHERE order_no = ?
          params:
            - ${ORDER_NO}
          column: payable_amount
          prompt: 订单详情页的实付金额
          as: number
          tolerance: 0.01
```

- `prompt` 用 AI 从页面取值；页面结构稳定时也可以改用 `selector`。
- `params` 使用占位符：MySQL/OceanBase 用 `?`，PostgreSQL 用 `$1`；避免把变量拼进 SQL 字符串。
- 执行器只允许单条 `SELECT` / `WITH`，并限制连接/查询超时和最大返回行数。
- 数据库密码加密存储，只注入执行子进程，不写进 YAML、配置或报告。

### 用例依赖编排

在「系统详情 → 用例编排」创建可复用的编排：左侧按功能跨选用例，右侧给每个用例选择前置用例。编排只允许在同一个系统内定义依赖。

- 任务创建时可以直接「套用编排」，也可以在任务详情的「编排」页套用或调整依赖；
- 编排内的用例每个节点一个 run，按依赖关系串行/并行执行；无依赖的分支会并行；
- 前置用例失败或阻塞时，依赖它的用例不再执行，记为「被前置用例阻塞」，按失败计入通过率和质量门禁；
- 未被编排的用例保持原有行为：按「单 run 用例数」分片，多个 run 并发执行；
- 「仅重跑失败用例」对编排批次会重跑失败/阻塞子图，已成功的前置不会重跑；
- 编排编辑器支持「图编辑 / 表格」两种视图，图里的节点可以拖动，位置会保存；
- 每次保存/回滚都会生成版本，可在「版本历史」里查看和回滚；
- 用例里可以用 `capture` 节点把页面或数据库值记录成流程变量，下游节点用 `${变量名}` 引用：
  ```yaml
  - capture:
      name: ORDER_NO
      selector: "#order-no"
      as: string
  ```
- 节点可以设置简单条件（`eq` / `ne` / `contains` / `gt` / `lt`），条件不满足时该节点及下游跳过，不按失败统计；
- 节点可以设置固定重复次数，按顺序执行多轮，前一轮的 capture 输出会传给下一轮。

### Docker 镜像（Docker Hub）

从 v0.2.0 起，每个发布版本同步推送三类镜像（`<version>`、`v<version>` 和 `latest`）：

| 镜像 | 说明 |
| --- | --- |
| `whalezhao/aster-qa-api:<version>` | FastAPI |
| `whalezhao/aster-qa-worker:<version>` | 执行器（Node + Chromium） |
| `whalezhao/aster-qa-web:<version>` | 前端（nginx） |

固定版本运行：

```bash
cp .env.example .env
# 编辑 .env：DOCKERHUB_NAMESPACE=whalezhao，ASTER_QA_VERSION=0.4.0
docker compose pull
docker compose up -d
```

维护者发布：

```bash
docker login -u whalezhao
bash scripts/docker-release.sh   # 按 pyproject 版本构建并推送版本标签 + latest
```

滚动升级（执行器不停机切换）：

```bash
# 1. api / web 分开重启，各有一两秒空窗
docker compose up -d --no-deps api
docker compose up -d --no-deps web
# 2. 执行器先起新组、心跳齐了再让旧组排空退出（不杀进行中的用例，见 docker-compose.roll.yml）
bash scripts/roll-workers.sh
```

不要用 `docker compose up -d --force-recreate worker web` 一起发：worker 的
`stop_grace_period` 是 900 秒，有任务在跑时会把同一条命令里 web 的启动一起拖住，
平台会在这段时间里没有前端。

打 `v*` tag 时 GitHub Actions（`.github/workflows/docker-release.yml`）也会自动构建多架构镜像；
仓库需要配置 `DOCKERHUB_USERNAME` 和 `DOCKERHUB_TOKEN` 两个 secrets。

## 本地开发

前置：Python 3.13 + [uv](https://docs.astral.sh/uv/)、Node 20、Docker（只用来起 PostgreSQL）。

```bash
# 1. 数据库
docker compose up -d postgres

# 2. 配置
cp backend/.env.example backend/.env
cp backend/runner/.env.example backend/runner/.env

# 3. 依赖
cd backend && uv sync && cd ..
cd frontend && npm ci && cd ..
cd backend/runner && npm ci && npx playwright install chromium && cd ../..
```

一键起四个进程（PostgreSQL + API + worker + 前端）：

```bash
bash scripts/dev.sh
```

打开 http://localhost:5173。首次使用先建账号：

```bash
cd backend && uv run python seed.py admin admin123 默认团队
```

## 配置

所有配置都有环境变量形式，后端读取 `backend/.env`（Docker 里由 compose 注入）。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://qa:qa@localhost:5432/qa_manage` | 数据库连接串 |
| `SECRET_KEY` | `dev-only-change-me` | JWT 签名密钥，**生产必须改**（≥32 字节） |
| `ENVIRONMENT_SECRET_KEY` | 空 | 环境变量密钥的加密密钥；留空从 `SECRET_KEY` 派生，轮换前先固定 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | 登录 token 有效期 |
| `MODEL_HEALTH_INTERVAL_SECONDS` | `1800` | 模型连通性巡检间隔；结果用于项目徽标与执行前预检 |
| `SCHEDULER_POLL_SECONDS` | `20` | 定时回归的轮询间隔 |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 允许的前端来源（逗号分隔） |
| `RUNNER_DIR` | `runner` | midscene 执行器目录（相对 `backend/`） |
| `CASE_TIMEOUT_MS` | `600000` | 单个用例执行超时 |
| `ARTIFACT_CLEANUP_ENABLED` | `true` | 是否定期清理执行产物 |
| `ARTIFACT_RETENTION_DAYS` | `30` | 无任务归属的产物保留天数 |
| `ARTIFACT_KEEP_PER_TASK` | `5` | 每个任务保留最近几个批次的产物（分片 run 同批一起保留） |
| `WORKER_CONCURRENCY` | `4` | 每个 worker 进程的槽位上限；全局并发在界面「全局执行并发」里配置 |
| `WORKER_REPLICAS` | `1` | worker 副本数（compose 水平扩容）；总量还要受全局并发上限约束 |
| `WORKER_STALE_SECONDS` | `90` | worker 心跳超时；超过后它名下的 run 才会被其他 worker 恢复 |
| `ASSETS_DIR` | `assets` | 环境测试文件目录；API 与 worker 必须共享同一份目录（Compose 已挂 `test_assets` 卷） |
| `MAX_UPLOAD_BYTES` | `20971520` | 单个测试文件上限（20 MB） |
| `MAX_PROJECT_ASSETS_BYTES` | `104857600` | 单个项目测试文件总量上限（100 MB） |
| `MAX_DOWNLOAD_BYTES` | `52428800` | 单次用例下载文件上限（50 MB） |

执行器还支持 `HEADLESS`、`CHROMIUM_NO_SANDBOX`（容器内需要）、`MIDSCENE_*` 等变量，见
`backend/runner/.env.example`。

### 执行并发与扩容

- **全局并发上限**在「测试任务」页配置（`max_concurrent_runs`），所有 worker 共享；
  每个 worker 进程还受 `WORKER_CONCURRENCY` 槽位上限约束。
- **水平扩容**：`docker compose up -d --scale worker=2`。worker 通过 `worker_heartbeats`
  心跳注册；新 worker 只会恢复失联 worker 名下的 run，不会误杀正在执行的其他 worker。
- **单项目多 YAML 提速**：「单 run 用例数」配置把同一个项目里的用例切成多个 run，
  分发到不同槽位并行执行；0 表示一个项目一个 run（不分片）。
- 扩容前先看模型服务的并发/限流和机器内存：每个 run 是一个 Chromium，模型调用才是
  最常见的瓶颈。

## 数据与产物

- 执行产物（报告、截图、日志）在 `backend/runner/.runs/<run_id>/`，按保留策略自动清理。
- 数据库里的指标与产物解耦：删文件不影响统计。
- 删除任务会连带删除它的执行记录与本地产物（正在执行的会跳过）。
- 迁移：`cd backend && uv run alembic upgrade head`（API 启动时也会自动执行）。

## 测试

```bash
cd backend
uv run ruff check app worker.py scripts tests
uv run pytest -q
```

前端类型检查与构建：

```bash
cd frontend
npm run build
```

## 目录结构

```
backend/
  app/                FastAPI 应用（api / models / ai_case / ai_review / quota / retention …）
  app/runner/         执行器封装（暂存、子进程、产物解析、路径清理）
  migrations/         Alembic 迁移
  runner/             midscene 执行器（Node，独立 node_modules）
  worker.py           执行队列消费者
  tests/              纯逻辑回归测试
frontend/
  src/pages/          页面（项目 / 功能 / 任务 / 执行 / 统计 / 团队 …）
  src/components/     通用组件（表格适配、AI 形象、Logo、错误边界 …）
  nginx.conf          生产反代配置
docker-compose.yml
```

## 设计取舍

- **执行器独立进程**：`uvicorn --reload` 会杀掉正在跑的长任务，所以 worker 单独跑。
- **任务状态是派生值**：由 runs 聚合，不单独维护，列表读取时自愈历史漂移。
- **模型配置项目级**：没有全局兜底，避免「不知道用例跑在哪个模型上」。
- **AI 只建议不阻断**：签名、执行照常可以进行；结论落库可追溯。
- **报告访问靠不可猜 URL**：报告需要 localStorage 与独立子资源，签名 URL 代价过大。

## License

[MIT](LICENSE)

## 参与贡献

开发和提交流程见 [CONTRIBUTING.md](CONTRIBUTING.md)；安全问题请按
[SECURITY.md](SECURITY.md) 私下报告，不要开公开 issue。
