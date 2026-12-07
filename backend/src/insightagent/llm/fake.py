"""A scripted fake LLM for tests and offline demos. Costs nothing, needs no key."""
from __future__ import annotations

from collections.abc import Callable

from insightagent.llm.base import ChatSession, LLMProvider, LLMTurn, ToolCall, ToolResult, ToolSpec, Usage

# A script step receives the list of everything the session has seen so far and returns a turn.
Step = Callable[[list], LLMTurn] | LLMTurn


class FakeProvider(LLMProvider):
    name = "fake"

    def __init__(self, script: list[Step], model: str = "fake-1"):
        self.script = script
        self.model = model
        self.calls = 0
        self.sessions: list[_FakeSession] = []

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession:
        s = _FakeSession(self, system, tools)
        self.sessions.append(s)
        return s


class _FakeSession(ChatSession):
    def __init__(self, p: FakeProvider, system: str, tools: list[ToolSpec]):
        self.p, self.system, self.tools = p, system, tools
        self.seen: list = []

    def _next(self) -> LLMTurn:
        if self.p.calls >= len(self.p.script):
            return LLMTurn(text="(fake script exhausted)")
        step = self.p.script[self.p.calls]
        self.p.calls += 1
        turn = step(self.seen) if callable(step) else step
        if not turn.usage.input_tokens:
            turn.usage = Usage(input_tokens=100, output_tokens=20)
        return turn

    def send_user(self, text: str) -> LLMTurn:
        self.seen.append(("user", text))
        return self._next()

    def send_tool_results(self, results: list[ToolResult], final_only: bool = False) -> LLMTurn:
        self.seen.append(("tools", results))
        self.final_only_flags = getattr(self, "final_only_flags", []) + [final_only]
        return self._next()


def call(name: str, i: int = 0, text: str = "", **args) -> LLMTurn:
    """Shorthand: a turn that calls one tool."""
    return LLMTurn(text=text, tool_calls=[ToolCall(id=f"t{i}_{name}", name=name, args=args)])
