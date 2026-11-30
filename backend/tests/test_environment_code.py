import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.tasks import _bind_task_environment


def test_task_binds_shared_code_and_name_snapshot():
    task = SimpleNamespace(environment_code=None, environment_name=None)
    envs = {
        1: SimpleNamespace(code="sit", name="sit环境"),
        2: SimpleNamespace(code="sit", name="SIT"),
    }
    asyncio.run(_bind_task_environment(task, envs))
    assert task.environment_code == "sit"
    assert task.environment_name == "sit环境"


def test_cross_system_code_mismatch_is_rejected():
    task = SimpleNamespace(environment_code=None, environment_name=None)
    envs = {
        1: SimpleNamespace(code="sit", name="sit"),
        2: SimpleNamespace(code="uat", name="uat"),
    }
    with pytest.raises(HTTPException):
        asyncio.run(_bind_task_environment(task, envs))