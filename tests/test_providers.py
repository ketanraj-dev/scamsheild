"""Exercise real SDK adapter shapes without ever sending a paid request."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.config import Settings
from core.errors import ConfigurationError, ProviderError
from core.schemas import ModelAnalysis
from llm.provider import GeminiProvider, OpenAIProvider, create_provider, generate_validated


@pytest.mark.parametrize("provider_class", [OpenAIProvider, GeminiProvider])
def test_missing_credentials_are_explicit(provider_class) -> None:
    settings = Settings(_env_file=None, openai_api_key="", gemini_api_key="")
    with pytest.raises(ConfigurationError, match="API_KEY"):
        provider_class(settings)


def test_openai_adapter_uses_schema_and_does_not_store(monkeypatch) -> None:
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(status="completed", output_text="{}")
    constructor = Mock(return_value=client)
    monkeypatch.setattr("openai.OpenAI", constructor)
    provider = create_provider(Settings(_env_file=None, openai_api_key="test-only-key"))
    assert provider.generate_json("system", "user", ModelAnalysis) == "{}"
    kwargs = client.responses.create.call_args.kwargs
    assert kwargs["store"] is False
    assert kwargs["text"]["format"]["strict"] is True
    assert kwargs["text"]["format"]["schema"] == ModelAnalysis.model_json_schema()
    assert constructor.call_args.kwargs["max_retries"] == 0


def test_gemini_adapter_uses_the_same_schema(monkeypatch) -> None:
    client = Mock()
    client.models.generate_content.return_value = SimpleNamespace(text="{}")
    constructor = Mock(return_value=client)
    monkeypatch.setattr("google.genai.Client", constructor)
    provider = create_provider(
        Settings(
            _env_file=None,
            llm_provider="gemini",
            gemini_api_key="test-only-key",
        )
    )
    assert provider.generate_json("system", "user", ModelAnalysis) == "{}"
    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == ModelAnalysis.model_json_schema()
    assert constructor.call_args.kwargs["http_options"].retry_options.attempts == 1


@pytest.mark.parametrize("status,text", [("incomplete", "{}"), ("completed", "")])
def test_openai_incomplete_or_refused_answer_is_failure(monkeypatch, status, text) -> None:
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(status=status, output_text=text)
    monkeypatch.setattr("openai.OpenAI", Mock(return_value=client))
    provider = OpenAIProvider(Settings(_env_file=None, openai_api_key="test-only-key"))
    with pytest.raises(ProviderError):
        provider.generate_json("system", "user", ModelAnalysis)


def test_network_errors_are_sanitized_and_not_schema_retried(monkeypatch) -> None:
    client = Mock()
    client.responses.create.side_effect = RuntimeError("secret-key and pasted private text")
    monkeypatch.setattr("openai.OpenAI", Mock(return_value=client))
    provider = OpenAIProvider(Settings(_env_file=None, openai_api_key="test-only-key"))
    with pytest.raises(ProviderError) as exc:
        generate_validated(provider, "system", "user", ModelAnalysis, 3)
    assert "secret-key" not in str(exc.value)
    assert client.responses.create.call_count == 1


def test_openai_vision_uses_inline_image_and_the_same_json_schema(monkeypatch) -> None:
    from core.schemas import ScreenshotText

    client = Mock()
    client.responses.create.return_value = SimpleNamespace(
        status="completed", output_text='{"text":"x"}'
    )
    monkeypatch.setattr("openai.OpenAI", Mock(return_value=client))
    provider = create_provider(
        Settings(
            _env_file=None, openai_api_key="test-only-key", openai_vision_model="configured-vision"
        ),
        "vision",
    )
    provider.generate_json(
        "system", "user", ScreenshotText, image=b"fixture", mime_type="image/png"
    )
    kwargs = client.responses.create.call_args.kwargs
    assert kwargs["model"] == "configured-vision"
    assert kwargs["input"][0]["content"][1]["image_url"] == "data:image/png;base64,Zml4dHVyZQ=="
    assert kwargs["text"]["format"]["schema"] == ScreenshotText.model_json_schema()
    assert kwargs["store"] is False


def test_gemini_vision_uses_inline_bytes(monkeypatch) -> None:
    from core.schemas import ScreenshotText

    client = Mock()
    client.models.generate_content.return_value = SimpleNamespace(text='{"text":"x"}')
    monkeypatch.setattr("google.genai.Client", Mock(return_value=client))
    provider = GeminiProvider(Settings(_env_file=None, gemini_api_key="test-only-key"))
    provider.generate_json(
        "system", "user", ScreenshotText, image=b"fixture", mime_type="image/webp"
    )
    contents = client.models.generate_content.call_args.kwargs["contents"]
    assert contents[1].inline_data.data == b"fixture"
    assert contents[1].inline_data.mime_type == "image/webp"


def test_guard_model_is_configured_independently(monkeypatch) -> None:
    client = Mock()
    monkeypatch.setattr("openai.OpenAI", Mock(return_value=client))
    provider = create_provider(
        Settings(
            _env_file=None,
            openai_api_key="test-only-key",
            openai_guard_model="configured-small-model",
        ),
        "guard",
    )
    assert provider.model == "configured-small-model"


def test_openai_usage_includes_total_output_without_double_counting_reasoning(monkeypatch):
    client = Mock()
    client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output_text="{}",
        usage=SimpleNamespace(
            input_tokens=210,
            output_tokens=530,
            input_tokens_details=SimpleNamespace(cached_tokens=100),
            output_tokens_details=SimpleNamespace(reasoning_tokens=500),
        ),
    )
    monkeypatch.setattr("openai.OpenAI", Mock(return_value=client))
    provider = OpenAIProvider(Settings(_env_file=None, openai_api_key="test-only-key"))
    provider.generate_json("system", "user", ModelAnalysis)
    assert provider.last_usage == {
        "input_tokens": 210,
        "output_tokens": 530,
        "cached_input_tokens": 100,
    }
    client.responses.create.side_effect = RuntimeError("network error")
    with pytest.raises(ProviderError):
        provider.generate_json("system", "user", ModelAnalysis)
    assert provider.last_usage is None  # a failure must never inherit earlier usage


def test_gemini_usage_adds_separate_thinking_tokens(monkeypatch):
    client = Mock()
    client.models.generate_content.return_value = SimpleNamespace(
        text="{}",
        usage_metadata=SimpleNamespace(
            prompt_token_count=210,
            candidates_token_count=30,
            thoughts_token_count=500,
            cached_content_token_count=100,
        ),
    )
    monkeypatch.setattr("google.genai.Client", Mock(return_value=client))
    provider = GeminiProvider(Settings(_env_file=None, gemini_api_key="test-only-key"))
    provider.generate_json("system", "user", ModelAnalysis)
    assert provider.last_usage == {
        "input_tokens": 210,
        "output_tokens": 530,
        "cached_input_tokens": 100,
    }
