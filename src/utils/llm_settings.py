"""Model setup shared by both experiments."""

from __future__ import annotations
from typing import Any, ClassVar, cast
import httpx
from openai.types.shared import ReasoningEffort
from pydantic import Field, SecretStr, model_validator
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_settings import BaseSettings, CliSuppress, SettingsConfigDict

class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", validate_by_name=True)

    OPENAI_BASE_URL: ClassVar[str] = "https://api.openai.com/v1"

    model: str = Field(default="", description="Override INFERENCE_MODEL for this stage.")
    inference_model: CliSuppress[str | None] = Field(default=None, validation_alias="INFERENCE_MODEL")
    base_url: CliSuppress[str | None] = Field(default=None, validation_alias="INFERENCE_BASE_URL")
    api_key: CliSuppress[SecretStr | None] = Field(default=None, validation_alias="INFERENCE_API_KEY",
                                                   repr=False, exclude=True)
    inference_reasoning_effort: CliSuppress[str | None] = Field(default=None, validation_alias="INFERENCE_REASONING_EFFORT")
    reasoning_effort: str | None = Field(default=None, description="Override INFERENCE_REASONING_EFFORT for this stage.")
    temperature: CliSuppress[float] = 0.0
    thinking: CliSuppress[bool] = True
    request_timeout: float = Field(default=450.0, gt=0,
                                   description="Seconds to wait on one model call before giving up and retrying.")
    max_concurrency: int = Field(default=1, ge=1, description="Model calls at once.")

    @model_validator(mode="after")
    def _resolve_inference_settings(self) -> LLMSettings:
        self.model = self.model or self.inference_model or ""
        effort = self.reasoning_effort if self.reasoning_effort is not None else self.inference_reasoning_effort
        self.reasoning_effort = effort or None
        self.base_url = self.base_url or None
        return self

    @property
    def sent_temperature(self) -> float | None:
        return None if self.thinking else self.temperature

    def model_settings(self) -> OpenAIChatModelSettings:
        settings: OpenAIChatModelSettings = {}
        if self.reasoning_effort:
            settings["openai_reasoning_effort"] = cast(ReasoningEffort, self.reasoning_effort)
        if not self.thinking:
            settings["temperature"] = self.temperature
        return settings

    def agent_model(self) -> str | OpenAIChatModel:
        if not self.base_url:
            return self.model
        provider = OpenAIProvider(base_url=self.base_url,
                                  api_key=self.api_key.get_secret_value() if self.api_key else "api-key-not-set",
                                  http_client=httpx.AsyncClient(timeout=self.request_timeout))
        # Some compatible endpoints, including Ollama, do not support forced tool calls.
        profile = None if self.base_url.rstrip("/") == self.OPENAI_BASE_URL else OpenAIModelProfile(
            openai_supports_tool_choice_required=False)
        return OpenAIChatModel(self.model, provider=provider, profile=profile)

    def run_settings(self) -> dict[str, Any]:
        endpoint = httpx.URL(self.base_url or "").copy_with(username=None, password=None, query=None, fragment=None)
        return {"model": self.model,
                "base_url": str(endpoint).rstrip("/") if self.base_url else None,
                "model_settings": self.model_settings(), "reasoning_effort": self.reasoning_effort,
                "temperature": self.sent_temperature, "thinking": self.thinking,
                "request_timeout": self.request_timeout, "max_concurrency": self.max_concurrency}

def check_model_access(llm: LLMSettings) -> None:
    if not llm.model:
        raise SystemExit("INFERENCE_MODEL is not set; add it to .env")
    if not llm.base_url:
        raise SystemExit("INFERENCE_BASE_URL is not set; add it to .env")
    endpoint = httpx.URL(llm.base_url)
    if endpoint.scheme not in {"http", "https"} or not endpoint.host:
        raise SystemExit("INFERENCE_BASE_URL must be an HTTP or HTTPS base URL")
    if endpoint.userinfo or endpoint.query or endpoint.fragment:
        raise SystemExit("INFERENCE_BASE_URL must not contain credentials, a query, or a fragment")

