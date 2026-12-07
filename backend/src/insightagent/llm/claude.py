"""Anthropic Claude provider (paid; switch with LLM_PROVIDER=claude).

- Manual tool-use loop: the agent controls every tool run (guardrails, trace, budgets).
- Default model: claude-opus-5-5 (override with LLM_MODEL, e.g. claude-sonnet-5-5 or claude-haiku-5-5 to spend less).
- Thinking is adaptive (always on for Opus 5.5); depth is set with `effort` (CLAUDE_EFFORT, default "medium").
- Server-side refusal fallbacks are enabled ("default" routing) so a safety decline is retried on a
  fallback model inside the same call instead of ending the run.
- The SDK already retries 429/5xx with backoff (max_retries); we only translate errors to clear messages.
- The system prompt + tools are cached (top-level cache_control) to cut cost on multi-step runs.
"""
from __future__ import annotations

import os
from typing import Any

import anthropic

from insightagent.llm.base import (ChatSession, LLMError, LLMProvider, LLMTurn, QuotaExhaustedError, ToolCall,
                                   ToolResult, ToolSpec, Usage)

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeProvider(LLMProvider):
    name = "claude"

    def __init__(self, api_key: str = "", model: str = "", max_retries: int = 4):
        # With no key, the SDK can still use an `ant auth login` profile.
        self.client = anthropic.Anthropic(api_key=api_key or None, max_retries=max_retries)
        self.model = model or DEFAULT_MODEL
        self.effort = os.environ.get("CLAUDE_EFFORT", "medium")

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession:
        return _ClaudeSession(self, system, tools)

    def create(self, **kwargs: Any):
        try:
            return self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": self.effort},
                cache_control={"type": "ephemeral"},
                **kwargs,
            )
        except anthropic.AuthenticationError as e:
            raise LLMError("Claude rejected the credentials (check ANTHROPIC_API_KEY).") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError("Claude API key lacks permission for this model.") from e
        except anthropic.NotFoundError as e:
            raise LLMError(f"Claude model '{self.model}' was not found. Check LLM_MODEL.") from e
        except anthropic.RateLimitError as e:
            raise QuotaExhaustedError("Claude rate limit / credit limit reached. Check your Console usage.") from e
        except anthropic.BadRequestError as e:
            msg = getattr(e, "message", str(e))
            if "credit" in msg.lower():
                raise QuotaExhaustedError("Claude credit balance is too low.") from e
            raise LLMError(f"Claude bad request: {msg[:300]}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API error {e.status_code}. Try again later.") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Could not reach the Claude API (network problem).") from e


class _ClaudeSession(ChatSession):
    def __init__(self, p: ClaudeProvider, system: str, tools: list[ToolSpec]):
        self.p = p
        self.system = system
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        self.messages: list[dict[str, Any]] = []

    def _call(self) -> LLMTurn:
        kwargs: dict[str, Any] = {"system": self.system, "messages": self.messages}
        if self.tools:
            kwargs["tools"] = self.tools
        resp = self.p.create(**kwargs)
        # Append the full content unchanged (thinking / fallback blocks must be passed back as-is).
        self.messages.append({"role": "assistant", "content": [b.to_dict() for b in resp.content]})
        if resp.stop_reason == "refusal":
            raise LLMError("The model declined this request (safety refusal).")
        texts = [b.text for b in resp.content if b.type == "text"]
        calls = [ToolCall(id=b.id, name=b.name, args=dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
        u = resp.usage
        usage = Usage(
            input_tokens=(u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
            + (getattr(u, "cache_creation_input_tokens", 0) or 0),
            output_tokens=u.output_tokens or 0,
        )
        return LLMTurn(text="\n".join(texts).strip(), tool_calls=calls, usage=usage, stop_reason=resp.stop_reason or "")

    def send_user(self, text: str) -> LLMTurn:
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def send_tool_results(self, results: list[ToolResult], final_only: bool = False) -> LLMTurn:
        # final_only: current Claude models reject forced tool_choice, so the runner's
        # "call final_report now" instruction (in the last tool result) does the job.
        # All results for one assistant turn go back in ONE user message.
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content, "is_error": r.is_error}
            for r in results
        ]})
        return self._call()
