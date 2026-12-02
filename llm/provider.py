"""Interchangeable JSON providers with shared schema and evidence validation retries."""

import base64
from collections.abc import Callable
from pathlib import Path
from string import Template
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from core.config import Settings
from core.errors import ConfigurationError, OutputValidationError, ProviderError

PROMPT_DIR = Path(__file__).parent / "prompts"
T = TypeVar("T", bound=BaseModel)


def read_prompt(filename: str) -> str:
    """Load a versioned prompt kept outside application code."""
    return (PROMPT_DIR / filename).read_text(encoding="utf-8")


class LLMProvider(Protocol):
    """Only this interface is needed by the detector and future project phases."""

    name: str
    model: str

    def generate_json(
        self,
        system: str,
        user: str,
        schema: type[BaseModel],
        *,
        image: bytes | None = None,
        mime_type: str | None = None,
    ) -> str:
        """Request schema-constrained JSON; raise ProviderError on service failure."""
        ...


class OpenAIProvider:
    """OpenAI Responses API adapter; model is configurable, including future vision use."""

    name = "openai"

    def __init__(self, settings: Settings, model: str | None = None) -> None:
        """Fail early on missing credentials, without printing or retaining a raw key."""
        from openai import OpenAI

        key = settings.openai_api_key.get_secret_value()
        if not key:
            raise ConfigurationError("Set OPENAI_API_KEY in .env, or choose Gemini.")
        self.model = model or settings.openai_model
        self.client = OpenAI(api_key=key, timeout=settings.llm_timeout_seconds, max_retries=0)

    def generate_json(
        self,
        system: str,
        user: str,
        schema: type[BaseModel],
        *,
        image: bytes | None = None,
        mime_type: str | None = None,
    ) -> str:
        """Use native JSON Schema constraints; still validate locally afterwards."""
        self.last_usage = None
        content = user
        if image is not None:
            encoded = base64.b64encode(image).decode("ascii")
            content = [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": user},
                        {"type": "input_image", "image_url": f"data:{mime_type};base64,{encoded}"},
                    ],
                }
            ]
        try:
            options = (
                {"reasoning": {"effort": "low"}} if self.model.startswith("gpt-5-nano") else {}
            )
            response = self.client.responses.create(
                model=self.model,
                instructions=system,
                input=content,
                store=False,
                **options,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": schema.__name__,
                        "schema": schema.model_json_schema(),
                        "strict": True,
                    }
                },
            )
        except Exception as exc:
            raise ProviderError(
                "OpenAI request failed. Check model, credentials and quota."
            ) from exc
        usage = getattr(response, "usage", None)
        if usage is not None:
            incoming, outgoing = (
                getattr(usage, "input_tokens", None),
                getattr(usage, "output_tokens", None),
            )
            details = getattr(usage, "input_tokens_details", None)
            cached = getattr(details, "cached_tokens", 0)
            if isinstance(incoming, int) and isinstance(outgoing, int):
                self.last_usage = {
                    "input_tokens": incoming,
                    "output_tokens": outgoing,
                    "cached_input_tokens": cached if isinstance(cached, int) else 0,
                }
        if response.status != "completed" or not response.output_text:
            raise ProviderError(
                "OpenAI returned a refusal or incomplete answer. Try another message."
            )
        return response.output_text


class GeminiProvider:
    """Google GenAI adapter, using the same Pydantic schema as OpenAI."""

    name = "gemini"

    def __init__(self, settings: Settings, model: str | None = None) -> None:
        """Configure a bounded request timeout and selected Gemini model."""
        from google import genai
        from google.genai import types

        key = settings.gemini_api_key.get_secret_value()
        if not key:
            raise ConfigurationError("Set GEMINI_API_KEY in .env, or choose OpenAI.")
        self.model = model or settings.gemini_model
        self.client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=int(settings.llm_timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def generate_json(
        self,
        system: str,
        user: str,
        schema: type[BaseModel],
        *,
        image: bytes | None = None,
        mime_type: str | None = None,
    ) -> str:
        """Use native JSON output; refusals and empty output are explicit failures."""
        from google.genai import types

        self.last_usage = None
        content = (
            user
            if image is None
            else [
                user,
                types.Part.from_bytes(
                    data=image,
                    mime_type=mime_type,
                ),
            ]
        )
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=content,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_json_schema=schema.model_json_schema(),
                ),
            )
        except Exception as exc:
            raise ProviderError(
                "Gemini request failed. Check model, credentials and quota."
            ) from exc
        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            incoming = getattr(usage, "prompt_token_count", None)
            outgoing = getattr(usage, "candidates_token_count", None)
            thoughts = getattr(usage, "thoughts_token_count", 0) or 0
            cached = getattr(usage, "cached_content_token_count", 0) or 0
            if isinstance(incoming, int) and isinstance(outgoing, int):
                self.last_usage = {
                    "input_tokens": incoming,
                    "output_tokens": outgoing + thoughts,
                    "cached_input_tokens": cached,
                }
        if not response.text:
            raise ProviderError("Gemini returned no answer. It may have declined the request.")
        return response.text


def create_provider(
    settings: Settings,
    purpose: Literal["detector", "guard", "vision"] = "detector",
) -> LLMProvider:
    """Select the adapter explicitly; never fall back silently to another service."""
    prefix = settings.llm_provider
    model = getattr(settings, f"{prefix}_{purpose}_model", None)
    if prefix == "openai":
        return OpenAIProvider(settings, model)
    return GeminiProvider(settings, model)


def generate_validated(
    provider: LLMProvider,
    system: str,
    user: str,
    schema: type[T],
    max_attempts: int,
    validate: Callable[[T], None] | None = None,
    *,
    image: bytes | None = None,
    mime_type: str | None = None,
) -> T:
    """Retry malformed/schema-invalid/ungrounded answers, but not service errors."""
    current_user = user
    for _ in range(max_attempts):
        if image is None:
            raw = provider.generate_json(system, current_user, schema)
        else:
            raw = provider.generate_json(
                system,
                current_user,
                schema,
                image=image,
                mime_type=mime_type,
            )
        try:
            result = schema.model_validate_json(raw)
            if validate is not None:
                validate(result)
            return result
        except ValidationError as exc:
            # Exclude original input/outputs to avoid copying sensitive data into repair prompts.
            issues = "; ".join(str(e["loc"]) + ": " + e["type"] for e in exc.errors())
        except ValueError as exc:
            issues = str(exc)
        repair = Template(read_prompt("retry_v1.md")).substitute(issues=issues)
        current_user = user + "\n\n" + repair
    raise OutputValidationError(
        "The model could not return a valid, grounded answer. Please try again."
    )
