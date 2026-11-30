"""environment stable code

环境改名不再影响执行：环境增加不可变 code，任务按 code 绑定。

Revision ID: e6f7a8b9c0d1
Revises: c9d0e1f2a3b4
"""

import sqlalchemy as sa
from alembic import op

revision = "e6f7a8b9c0d1"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None

DEFAULT_CODE = "default"


def _short_id(value) -> str:
    text = str(value).replace("-", "")
    return text[:8]


def upgrade() -> None:
    op.add_column(
        "project_environments", sa.Column("code", sa.String(length=96), nullable=True)
    )

    conn = op.get_bind()
    rows = conn.execute(
        sa.text("select id, project_id, name, is_default from project_environments")
    ).mappings().all()

    # 同一项目内 code 唯一：默认环境固定 default，其余用当前名字初始化
    used: dict = {}
    codes: dict = {}
    for row in rows:
        taken = used.setdefault(row["project_id"], set())
        base = DEFAULT_CODE if row["is_default"] else row["name"]
        code = base
        if code == DEFAULT_CODE and not row["is_default"]:
            code = f"env-{_short_id(row['id'])}"
        while code in taken:
            code = f"{base}-{_short_id(row['id'])}"
        taken.add(code)
        codes[row["id"]] = code[:96]

    for env_id, code in codes.items():
        conn.execute(
            sa.text("update project_environments set code = :code where id = :id"),
            {"code": code, "id": env_id},
        )

    op.alter_column("project_environments", "code", nullable=False)
    op.create_unique_constraint(
        "uq_project_environments_code", "project_environments", ["project_id", "code"]
    )

    # 任务按名字回填成编码：空 / 「默认」→ default，其余沿用环境编码
    op.add_column(
        "test_tasks", sa.Column("environment_code", sa.String(length=96), nullable=True)
    )
    name_to_code: dict[str, str] = {}
    for row in rows:
        name_to_code.setdefault(row["name"], codes[row["id"]])

    tasks = conn.execute(
        sa.text("select id, environment_name from test_tasks")
    ).mappings().all()
    for task in tasks:
        name = (task["environment_name"] or "").strip()
        code = DEFAULT_CODE if not name or name == "默认" else name_to_code.get(name, name)
        conn.execute(
            sa.text("update test_tasks set environment_code = :code where id = :id"),
            {"code": code[:96], "id": task["id"]},
        )


def downgrade() -> None:
    op.drop_column("test_tasks", "environment_code")
    op.drop_constraint(
        "uq_project_environments_code", "project_environments", type_="unique"
    )
    op.drop_column("project_environments", "code")