from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal, Protocol

from fastapi import HTTPException, status
from openai import AsyncOpenAI

from app.core.config import settings

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # Raw JSON text, exactly as the model wrote it.


@dataclass(frozen=True)
class Message:
    role: Role
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class LlmResponse:
    tool_calls: tuple[ToolCall, ...]
    text: str | None
    input_tokens: int | None
    output_tokens: int | None
    provider: str
    model: str


class LlmClient(Protocol):
    """Anything that can answer a conversation. The agent only knows this shape."""

    provider: str
    model: str

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> LlmResponse: ...


def to_openai_message(message: Message) -> dict[str, Any]:
    result: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        result["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        result["tool_call_id"] = message.tool_call_id
    return result


def to_openai_tool(tool: ToolDefinition) -> dict[str, Any]:
    function = {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
    return {"type": "function", "function": function}


class OpenAiClient:
    provider = "openai"

    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._client = AsyncOpenAI(api_key=api_key, timeout=30.0)

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> LlmResponse:
        completion = await self._client.chat.completions.create(
            model=self.model,
            messages=[to_openai_message(message) for message in messages],
            tools=[to_openai_tool(tool) for tool in tools],
            tool_choice="required",
            # gpt-5.6-luna rejects function tools combined with reasoning in
            # /v1/chat/completions unless reasoning_effort is "none".
            reasoning_effort="none",
        )
        message = completion.choices[0].message
        tool_calls = tuple(
            ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
            for call in message.tool_calls or []
            if call.type == "function"
        )
        usage = completion.usage
        return LlmResponse(
            tool_calls=tool_calls,
            text=message.content,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            provider=self.provider,
            model=self.model,
        )


class FakeLlmClient:
    """Plays back scripted responses in tests. An exception in the script is raised instead."""

    provider = "fake"

    def __init__(
        self, script: Sequence[LlmResponse | Exception], model: str = "fake-model"
    ) -> None:
        self.model = model
        self.script = list(script)
        self.requests: list[list[Message]] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> LlmResponse:
        self.requests.append(list(messages))
        if not self.script:
            raise RuntimeError("FakeLlmClient has no scripted responses left")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@lru_cache
def openai_client(api_key: str, model: str) -> OpenAiClient:
    """One client per key and model, so its connection pool is reused."""
    return OpenAiClient(api_key, model)


def get_llm_client() -> LlmClient:
    """FastAPI dependency. Tests replace it with a FakeLlmClient."""
    if not settings.openai_api_key or not settings.openai_model:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI agent is not configured",
        )
    return openai_client(settings.openai_api_key, settings.openai_model)
