"""Provider-neutral LLM interface.

The agent talks to a `ChatSession`: it sends user text or tool results and gets back an
`LLMTurn` (text + tool calls + token usage). Each provider keeps its own *native* history
inside the session, so provider-specific details (e.g. Gemini thought signatures, Claude
thinking blocks) are passed back unchanged.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema (object)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class ToolResult:
    call_id: str
    name: str
    content: str  # text the model reads
    is_error: bool = False


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass
class LLMTurn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = ""
    cached: bool = False  # served from the local eval cache (no API call made)
    model: str = ""  # the model that actually answered (may be a fallback)


class LLMError(RuntimeError):
    """Any provider failure, with a message that is safe to show to the user."""


class QuotaExhaustedError(LLMError):
    """Daily / hard quota used up: retrying now will not help."""


class RunDeadlineError(LLMError):
    """Not enough of the run's time budget is left to make another request."""


class ChatSession(abc.ABC):
    # Optional wall-clock deadline (time.monotonic() value) set by the runner. Providers that
    # support per-request timeouts shorten each request so the run cannot overrun its time limit.
    deadline: float | None = None

    @abc.abstractmethod
    def send_user(self, text: str) -> LLMTurn: ...

    @abc.abstractmethod
    def send_tool_results(self, results: list[ToolResult], final_only: bool = False) -> LLMTurn:
        """Send tool results. final_only=True asks the provider to allow only the final_report tool
        (enforced where the provider supports it; otherwise the prompt asks for it)."""


class LLMProvider(abc.ABC):
    name: str = "base"
    model: str = ""

    @abc.abstractmethod
    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession: ...
