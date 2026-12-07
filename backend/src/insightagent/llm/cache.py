"""Disk cache for LLM turns, used by evaluation runs so re-running costs no quota.

The key is a hash of (provider, model, system prompt, tools, and every input sent so far in
the session). A cached turn is replayed only if the whole conversation up to that point is
identical, so re-running an unchanged evaluation makes zero API calls.

On the first cache miss, the session switches to "live": it creates a real provider session
and re-sends the earlier inputs so the provider has the full native history. Those re-sends
are real API calls and their answers may differ from the cached ones; this only happens when
a run diverges from the cache (note: those extra calls are not yet counted in the run's usage).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from insightagent.llm.base import ChatSession, LLMProvider, LLMTurn, ToolCall, ToolResult, ToolSpec, Usage


class CachedProvider(LLMProvider):
    def __init__(self, inner: LLMProvider, cache_dir: Path):
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession:
        return _CachedSession(self, system, tools)


class _CachedSession(ChatSession):
    def __init__(self, p: CachedProvider, system: str, tools: list[ToolSpec]):
        self.p = p
        self.system = system
        self.tools = tools
        self.inputs: list[dict] = []  # neutral log of everything sent
        self.live: ChatSession | None = None  # created lazily on first miss

    def _key(self) -> str:
        blob = json.dumps({"provider": self.p.name, "model": self.p.model, "system": self.system,
                           "tools": [asdict(t) for t in self.tools], "inputs": self.inputs},
                          sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    def _go_live(self) -> ChatSession:
        """Build a real session and replay earlier inputs so its native history is complete."""
        if self.live is None:
            self.live = self.p.inner.start(self.system, self.tools)
            for inp in self.inputs[:-1]:
                self._send_live(inp)
        return self.live

    def _send_live(self, inp: dict) -> LLMTurn:
        assert self.live is not None
        if inp["kind"] == "user":
            return self.live.send_user(inp["text"])
        return self.live.send_tool_results([ToolResult(**r) for r in inp["results"]], inp.get("final_only", False))

    def _turn(self, inp: dict) -> LLMTurn:
        self.inputs.append(inp)
        path = self.p.dir / f"{self._key()}.json"
        if self.live is None and path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            return LLMTurn(text=d["text"], tool_calls=[ToolCall(**c) for c in d["tool_calls"]],
                           usage=Usage(**d["usage"]), stop_reason=d.get("stop_reason", ""), cached=True,
                           model=d.get("model", ""))
        self._go_live()
        turn = self._send_live(inp)
        path.write_text(json.dumps({"text": turn.text, "tool_calls": [asdict(c) for c in turn.tool_calls],
                                    "usage": asdict(turn.usage), "stop_reason": turn.stop_reason,
                                    "model": turn.model}), encoding="utf-8")
        return turn

    def send_user(self, text: str) -> LLMTurn:
        return self._turn({"kind": "user", "text": text})

    def send_tool_results(self, results: list[ToolResult], final_only: bool = False) -> LLMTurn:
        inp: dict = {"kind": "tools", "results": [asdict(r) for r in results]}
        if final_only:
            inp["final_only"] = True
        return self._turn(inp)
