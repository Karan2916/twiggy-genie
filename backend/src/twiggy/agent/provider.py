from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx2

from twiggy.config import Settings


class LLMConfigurationError(RuntimeError):
    pass


class LLMProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall]


class ChatProvider(Protocol):
    def validate_configuration(self) -> None: ...

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...


class OpenAICompatibleProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def validate_configuration(self) -> None:
        api_key = self.settings.llm_api_key
        model = self.settings.llm_model
        if not api_key or not api_key.strip():
            raise LLMConfigurationError(
                "LLM_API_KEY is required to use the chat agent."
            )
        if not model or not model.strip():
            raise LLMConfigurationError(
                "LLM_MODEL is required to use the chat agent."
            )
        endpoint = urlsplit(self.settings.llm_base_url)
        if (
            endpoint.scheme not in {"http", "https"}
            or not endpoint.hostname
            or endpoint.username is not None
            or endpoint.password is not None
        ):
            raise LLMConfigurationError(
                "LLM_API_BASE_URL must be an absolute HTTP or HTTPS URL."
            )

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        self.validate_configuration()
        api_key = self.settings.llm_api_key
        model = self.settings.llm_model
        assert api_key is not None and model is not None
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
        }
        endpoint = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx2.AsyncClient(
                timeout=self.settings.llm_timeout_seconds
            ) as client:
                response = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx2.TimeoutException as exc:
            raise LLMProviderError("The LLM provider timed out.") from exc
        except httpx2.HTTPStatusError as exc:
            raise LLMProviderError(
                f"The LLM provider returned HTTP {exc.response.status_code}."
            ) from exc
        except (httpx2.HTTPError, ValueError) as exc:
            raise LLMProviderError("The LLM provider request failed.") from exc

        try:
            message = data["choices"][0]["message"]
            content = message.get("content")
            raw_calls = message.get("tool_calls") or []
            tool_calls = [
                ToolCall(
                    id=call["id"],
                    name=call["function"]["name"],
                    arguments=call["function"]["arguments"],
                )
                for call in raw_calls
            ]
            if content is not None and not isinstance(content, str):
                raise TypeError
            return LLMResponse(content=content, tool_calls=tool_calls)
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                "The LLM provider returned an unsupported response."
            ) from exc
