import json
import logging
import re
from dataclasses import dataclass
from typing import Any, AsyncIterator, Protocol
from urllib.parse import urlsplit

import httpx2

from twiggy.config import Settings


class LLMConfigurationError(RuntimeError):
    pass


class LLMProviderError(RuntimeError):
    pass


logger = logging.getLogger(__name__)
_ERROR_BODY_LIMIT = 16 * 1024
_ERROR_MESSAGE_LIMIT = 300
_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_BEARER_PATTERN = re.compile(r"\bBearer\s+\S+", re.IGNORECASE)
_KEY_PATTERN = re.compile(r"\b(?:sk|key|token)-[A-Za-z0-9_-]{6,}\b", re.IGNORECASE)
_UUID_PATTERN = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-"
    r"[89ab][0-9a-f]{3}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_QUOTED_VALUE_PATTERN = re.compile(r"""(["']).{3,}?\1""")
_JSON_FRAGMENT_PATTERN = re.compile(r"\{[^{}]{0,2048}\}")


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall]


@dataclass(frozen=True)
class StreamChunk:
    content: str = ""
    tool_call_index: int | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_arguments: str = ""


class ChatProvider(Protocol):
    def validate_configuration(self) -> None: ...

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...

    async def stream_complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[StreamChunk]: ...


def _request_string_values(value: Any) -> set[str]:
    values: set[str] = set()
    if isinstance(value, dict):
        for item in value.values():
            values.update(_request_string_values(item))
    elif isinstance(value, list):
        for item in value:
            values.update(_request_string_values(item))
    elif isinstance(value, str):
        if len(value) >= 3:
            values.add(value)
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return values
        if isinstance(decoded, (dict, list)):
            values.update(_request_string_values(decoded))
    return values


def _safe_provider_error_details(
    body: bytes, *, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
    api_key: str,
) -> tuple[str | None, str]:
    try:
        body_data = json.loads(body.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, ""
    if not isinstance(body_data, dict):
        return None, ""

    error = body_data.get("error")
    if not isinstance(error, dict):
        return None, ""

    private_values = _request_string_values({"messages": messages, "tools": tools})
    private_values.add(api_key)
    raw_code = error.get("code")
    code = (
        raw_code[:80]
        if isinstance(raw_code, str)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", raw_code)
        and not _KEY_PATTERN.search(raw_code)
        and not _BEARER_PATTERN.search(raw_code)
        and not any(
            value and value.casefold() in raw_code.casefold()
            for value in private_values
        )
        else None
    )
    raw_message = error.get("message")
    if not isinstance(raw_message, str):
        return code, ""

    message = raw_message.replace("\r", " ").replace("\n", " ")
    for value in sorted(private_values, key=len, reverse=True):
        if value:
            message = message.replace(value, "[REDACTED]")
    message_values = _request_string_values(messages)
    private_tokens = {
        token
        for value in message_values
        for token in re.findall(r"[\w@.+-]{3,}", value, flags=re.UNICODE)
    }
    for token in sorted(private_tokens, key=len, reverse=True):
        message = re.sub(
            rf"(?<![\w]){re.escape(token)}(?![\w])",
            "[REDACTED]",
            message,
            flags=re.IGNORECASE,
        )
    message = _EMAIL_PATTERN.sub("[REDACTED]", message)
    message = _BEARER_PATTERN.sub("[REDACTED]", message)
    message = _KEY_PATTERN.sub("[REDACTED]", message)
    message = _UUID_PATTERN.sub("[REDACTED]", message)
    message = _JSON_FRAGMENT_PATTERN.sub("[REDACTED]", message)
    message = _QUOTED_VALUE_PATTERN.sub("[REDACTED]", message)
    message = " ".join(message.split())
    return code, message[:_ERROR_MESSAGE_LIMIT]


async def _read_error_body(response: httpx2.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        remaining = _ERROR_BODY_LIMIT - len(body)
        if remaining <= 0:
            break
        body.extend(chunk[:remaining])
        if len(chunk) >= remaining:
            break
    return bytes(body)


def _report_provider_http_error(
    status_code: int,
    body: bytes,
    *,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    api_key: str,
) -> None:
    code, message = _safe_provider_error_details(
        body, messages=messages, tools=tools, api_key=api_key
    )
    logger.warning(
        "LLM provider request failed: HTTP %s, code=%s, message=%s",
        status_code,
        code or "unavailable",
        message or "unavailable",
    )


class OpenAICompatibleProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def _parse_stream_data(data: str) -> tuple[list[StreamChunk], bool]:
        if data == "[DONE]":
            return [], True
        try:
            event = json.loads(data)
        except json.JSONDecodeError as exc:
            raise LLMProviderError(
                "The LLM provider returned malformed streaming JSON."
            ) from exc
        if not isinstance(event, dict):
            raise LLMProviderError(
                "The LLM provider returned an unexpected stream structure."
            )

        if "choices" not in event:
            if "usage" in event:
                return [], False
            if any(
                key in event
                for key in ("prompt_filter_results", "prompt_annotations")
            ):
                return [], False
            raise LLMProviderError(
                "The LLM provider returned an unexpected stream structure."
            )

        choices = event["choices"]
        if not isinstance(choices, list):
            raise LLMProviderError(
                "The LLM provider returned an unexpected stream structure."
            )
        if not choices:
            return [], False

        chunks: list[StreamChunk] = []
        for choice in choices:
            if not isinstance(choice, dict):
                raise LLMProviderError(
                    "The LLM provider returned an unexpected stream structure."
                )
            delta = choice.get("delta")
            if delta is None:
                if "finish_reason" in choice:
                    continue
                raise LLMProviderError(
                    "The LLM provider returned an unexpected stream structure."
                )
            if not isinstance(delta, dict):
                raise LLMProviderError(
                    "The LLM provider returned an unexpected stream structure."
                )

            content = delta.get("content")
            if content is not None:
                if not isinstance(content, str):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                if content:
                    chunks.append(StreamChunk(content=content))

            raw_calls = delta.get("tool_calls")
            if raw_calls is None:
                continue
            if not isinstance(raw_calls, list):
                raise LLMProviderError(
                    "The LLM provider returned an unexpected stream structure."
                )
            for call in raw_calls:
                if not isinstance(call, dict):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                index = call.get("index")
                if index is not None and (
                    not isinstance(index, int) or isinstance(index, bool)
                ):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                call_id = call.get("id")
                if call_id is not None and not isinstance(call_id, str):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                function = call.get("function")
                if function is not None and not isinstance(function, dict):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                function = function or {}
                tool_name = function.get("name")
                if tool_name is not None and not isinstance(tool_name, str):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                arguments = function.get("arguments")
                if arguments is None:
                    arguments = ""
                if not isinstance(arguments, str):
                    raise LLMProviderError(
                        "The LLM provider returned an unexpected stream structure."
                    )
                chunks.append(
                    StreamChunk(
                        tool_call_index=index,
                        tool_call_id=call_id,
                        tool_name=tool_name,
                        tool_arguments=arguments,
                    )
                )
        return chunks, False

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
                if not 200 <= response.status_code < 300:
                    _report_provider_http_error(
                        response.status_code,
                        response.content[:_ERROR_BODY_LIMIT],
                        messages=messages,
                        tools=tools,
                        api_key=api_key,
                    )
                    raise LLMProviderError(
                        f"The LLM provider returned HTTP {response.status_code}."
                    )
                data = response.json()
        except httpx2.TimeoutException as exc:
            raise LLMProviderError("The LLM provider timed out.") from exc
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

    async def stream_complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[StreamChunk]:
        self.validate_configuration()
        api_key = self.settings.llm_api_key
        model = self.settings.llm_model
        assert api_key is not None and model is not None
        payload = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        endpoint = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx2.AsyncClient(
                timeout=self.settings.llm_timeout_seconds
            ) as client:
                async with client.stream(
                    "POST",
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Accept": "text/event-stream",
                    },
                    json=payload,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        body = await _read_error_body(response)
                        _report_provider_http_error(
                            response.status_code,
                            body,
                            messages=messages,
                            tools=tools,
                            api_key=api_key,
                        )
                        raise LLMProviderError(
                            f"The LLM provider returned HTTP {response.status_code}."
                        )
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data:
                            continue
                        if data == "[DONE]":
                            break
                        try:
                            chunks, _done = self._parse_stream_data(data)
                        except LLMProviderError:
                            raise
                        for chunk in chunks:
                            yield chunk
        except httpx2.TimeoutException as exc:
            raise LLMProviderError("The LLM provider timed out.") from exc
        except (httpx2.HTTPError, ValueError) as exc:
            raise LLMProviderError("The LLM provider request failed.") from exc
