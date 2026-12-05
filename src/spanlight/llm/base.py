"""Provider-neutral chat interface. Messages use the OpenAI chat format."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

Message = dict[str, Any]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]

    def to_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # Provider fields that must be echoed back with the call, e.g. Gemini's
    # extra_content.google.thought_signature (required by Gemini 3.x for tool use).
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    model: str
    content: str | None
    tool_calls: list[ToolCall]
    input_tokens: int
    output_tokens: int
    finish_reason: str


class LLMError(Exception):
    """A failed model call. `error_type` lands on the span as `error.type`."""

    def __init__(self, message: str, error_type: str) -> None:
        super().__init__(message)
        self.error_type = error_type


@dataclass
class AgentHint:
    """How the simulated model should behave for one agent.

    Real providers ignore this. It exists so the demo runs without an API key while still
    producing realistic traces: routing decisions, multi-step tool use and final answers.
    """

    route: Callable[[str], str | None] | None = None
    plan: Callable[[str], list[str]] | None = None
    answer: Callable[[str, list[tuple[str, str]]], str] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LLM(ABC):
    provider: str = "unknown"

    @abstractmethod
    async def chat(
        self,
        model: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        hint: AgentHint | None = None,
    ) -> LLMResponse: ...
