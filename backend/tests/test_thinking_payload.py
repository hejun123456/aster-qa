from types import SimpleNamespace

from app.ai_case import _reasoning_off_payload


def _cfg(family: str, enabled: bool | None = False):
    return SimpleNamespace(
        model_family=family, model_name=family, reasoning_enabled=enabled
    )


def test_glm_keeps_thinking_separate():
    # 这个网关的 GLM 关闭思考会把推理写进正文、不再输出 YAML
    assert _reasoning_off_payload(_cfg("mlamp/glm-5.3")) == {}


def test_other_models_send_both_flags():
    assert _reasoning_off_payload(_cfg("qwen3-32b")) == {
        "chat_template_kwargs": {"enable_thinking": False},
        "reasoning_effort": "none",
    }


def test_reasoning_on_or_unset_sends_nothing():
    assert _reasoning_off_payload(_cfg("qwen3-32b", enabled=True)) == {}
    assert _reasoning_off_payload(_cfg("qwen3-32b", enabled=None)) == {}