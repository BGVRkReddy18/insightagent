"""Google Gemini provider (free tier friendly).

- Manual function calling (automatic calling disabled): the agent decides what runs.
- 429 handling: waits for the server-suggested delay (or backs off) and retries a few times;
  a daily-quota error is raised immediately as QuotaExhaustedError with a clear message.
- Every request has a timeout (90 s, or less if the run's deadline is closer), so a slow or stuck
  response can never hang a run. A timeout counts like "overloaded" below.
- 503 "model overloaded" or daily quota used up: if this happens on the FIRST call of a run, the run
  moves to the next backup model (LLM_FALLBACK_MODEL, comma-separated). Mid-run switching is avoided because
  a model's hidden reasoning state cannot be handed to a different model.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from google import genai
from google.genai import errors as gerrors
from google.genai import types

from insightagent.llm.base import (ChatSession, LLMError, LLMProvider, LLMTurn, QuotaExhaustedError, RunDeadlineError,
                                   ToolCall, ToolResult, ToolSpec, Usage)

DEFAULT_MODEL = "gemini-3.6-flash"
# Backup models, tried in order if the main model is overloaded (503) or its free DAILY quota is used up
# at the start of a run. On the free tier each model has its own daily request quota.
DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite,gemini-3.5-flash"
REQUEST_TIMEOUT_S = 90.0  # one request never waits longer than this
MIN_REQUEST_S = 8.0  # do not start a request with less time than this left before the run deadline


def _retry_delay_seconds(err: gerrors.APIError) -> float | None:
    text = json.dumps(getattr(err, "details", None) or {}) + " " + str(err)
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', text) or re.search(r"retry in (\d+(?:\.\d+)?)s", text)
    return float(m.group(1)) if m else None


def _quota_ids(err: gerrors.APIError) -> list[str]:
    text = json.dumps(getattr(err, "details", None) or {}) + " " + str(err)
    return sorted(set(re.findall(r'"quotaId"\s*:\s*"([^"]+)"', text)))


# Models whose free daily quota is used up, with the time (epoch seconds) after which to try them again.
# Free-tier quotas reset at midnight Pacific time: 07:00 UTC in summer, 08:00 UTC in winter. Using the earlier
# time is safe: at worst one call finds the model still exhausted and records it again.
_EXHAUSTED: dict[str, float] = {}


def _next_reset(now: float | None = None) -> float:
    now = time.time() if now is None else now
    day = 86400.0
    reset = (now // day) * day + 7 * 3600
    return reset if reset > now else reset + day


def mark_exhausted(model: str, now: float | None = None) -> None:
    _EXHAUSTED[model] = _next_reset(now)


def is_exhausted(model: str, now: float | None = None) -> bool:
    until = _EXHAUSTED.get(model)
    return until is not None and (time.time() if now is None else now) < until


def _is_daily_quota(err: gerrors.APIError) -> bool:
    """Daily only if every violated quota is a per-day one (a per-minute limit is worth waiting for)."""
    ids = _quota_ids(err)
    if ids:
        return all("PerDay" in q for q in ids)
    text = str(err).lower()
    return "per day" in text or "perday" in text


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "", max_retries: int = 4, sleep=time.sleep,
                 fallback_model: str | None = DEFAULT_FALLBACK_MODEL):
        if not api_key:
            raise LLMError("GEMINI_API_KEY is not set. Add it as an environment variable (see README).")
        self.client = genai.Client(api_key=api_key)
        self.model = model or DEFAULT_MODEL
        self.fallback_models = [m.strip() for m in (fallback_model or "").split(",") if m.strip()]
        self.max_retries = max_retries
        self._sleep = sleep

    def start(self, system: str, tools: list[ToolSpec]) -> ChatSession:
        return _GeminiSession(self, system, tools)

    def generate(self, contents: list[types.Content], config: types.GenerateContentConfig, model: str | None = None,
                 deadline: float | None = None):
        model = model or self.model
        if is_exhausted(model):
            raise QuotaExhaustedError(f"Gemini free-tier daily quota for '{model}' is used up (resets at about "
                                      "1:30 PM India time).")
        delay = 5.0
        busy_retries = self.max_retries
        for attempt in range(self.max_retries + 1):
            timeout = REQUEST_TIMEOUT_S
            if deadline is not None:
                timeout = min(timeout, deadline - time.monotonic())
                if timeout < MIN_REQUEST_S:
                    raise RunDeadlineError("The run's time limit was reached while waiting for the AI.")
            cfg = config.model_copy(update={"http_options": types.HttpOptions(timeout=int(timeout * 1000))})
            try:
                return self.client.models.generate_content(model=model, contents=contents, config=cfg)
            except gerrors.APIError as e:
                code = getattr(e, "code", None)
                if code == 429:
                    if _is_daily_quota(e):
                        mark_exhausted(model)
                        raise QuotaExhaustedError(
                            f"Gemini free-tier daily quota for '{model}' is used up ({', '.join(_quota_ids(e)) or 'per day'}). "
                            "It resets at midnight Pacific Time (about 1:30 PM India time)."
                        ) from e
                    if attempt < self.max_retries:
                        self._sleep(min(_retry_delay_seconds(e) or delay, 65.0))
                        delay *= 2
                        continue
                    raise LLMError("Gemini rate limit reached (too many requests per minute). Wait a minute and retry.") from e
                if code in (500, 502, 503, 504):
                    wait = 3.0 * 2 ** attempt  # 3, 6, 12, 24 s
                    room = None if deadline is None else deadline - time.monotonic() - MIN_REQUEST_S - wait
                    if attempt < busy_retries and (room is None or room > 0):
                        self._sleep(wait)
                        continue
                    raise ModelBusyError(f"Gemini model '{model}' is overloaded right now (error {code}). "
                                         "Try again in a few minutes.") from e
                if code in (401, 403):
                    raise LLMError("Gemini rejected the API key (check GEMINI_API_KEY).") from e
                if code == 404:
                    raise LLMError(f"Gemini model '{model}' was not found. Set LLM_MODEL to an available model "
                                   "(run `insightagent check` to list them).") from e
                raise LLMError(f"Gemini error {code}: {getattr(e, 'message', '') or str(e)[:300]}") from e
            except Exception as e:  # noqa: BLE001 - network errors/timeouts come from the HTTP library
                if "Timeout" not in type(e).__name__:
                    raise LLMError(f"Could not reach Gemini ({type(e).__name__}). Check the internet connection.") from e
                if attempt < 1 and (deadline is None or deadline - time.monotonic() > MIN_REQUEST_S + 10):
                    continue  # one quick retry after a timeout
                raise ModelBusyError(f"Gemini model '{model}' did not answer within {timeout:.0f}s.") from e
        raise LLMError("Gemini request failed after retries.")


class ModelBusyError(LLMError):
    """The model stayed overloaded (5xx) or timed out after brief retries."""



class _GeminiSession(ChatSession):
    def __init__(self, p: GeminiProvider, system: str, tools: list[ToolSpec]):
        self.p = p
        self.model = p.model
        self.history: list[types.Content] = []
        decls = [types.FunctionDeclaration(name=t.name, description=t.description,
                                           parameters_json_schema=t.parameters) for t in tools]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=8192,
        )

    def _call(self, final_only: bool = False) -> LLMTurn:
        config = self.config
        if final_only and config.tools:
            config = config.model_copy(update={"tool_config": types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode="ANY", allowed_function_names=["final_report"]))})
        try:
            resp = self.p.generate(self.history, config, self.model, self.deadline)
        except (ModelBusyError, QuotaExhaustedError) as first_err:
            resp = self._switch_model(config, first_err)
        cand = (resp.candidates or [None])[0]
        if cand is None or cand.content is None:
            reason = getattr(cand, "finish_reason", None) if cand else getattr(resp, "prompt_feedback", None)
            raise LLMError(f"Gemini returned no content (reason: {reason}).")
        self.history.append(cand.content)  # keep native content (incl. thought signatures)
        texts, calls = [], []
        for part in cand.content.parts or []:
            if part.function_call:
                fc = part.function_call
                calls.append(ToolCall(id=fc.id or f"call_{uuid.uuid4().hex[:8]}", name=fc.name or "",
                                      args=dict(fc.args or {})))
            elif part.text and not getattr(part, "thought", False):
                texts.append(part.text)
        um = resp.usage_metadata
        usage = Usage(input_tokens=(um.prompt_token_count or 0) if um else 0,
                      output_tokens=((um.candidates_token_count or 0) + (um.thoughts_token_count or 0)) if um else 0)
        return LLMTurn(text="\n".join(texts).strip(), tool_calls=calls, usage=usage,
                       stop_reason=str(getattr(cand, "finish_reason", "") or ""), model=self.model)

    def _switch_model(self, config: types.GenerateContentConfig, first_err: LLMError):
        """The current model is overloaded or out of quota: continue on another configured model.

        On the first call the history is just the question, so it is sent as is. Mid-run, Gemini's hidden
        thought signatures belong to the old model and a different model may reject them, so the backup gets
        a plain-text record of everything so far (one user message) and continues from there."""
        candidates = [m for m in [self.p.model, *self.p.fallback_models]
                      if m != self.model and not is_exhausted(m)]
        candidates = list(dict.fromkeys(candidates))
        if not candidates:  # nothing else to try: keep the specific message (it names the model)
            raise first_err
        first_call = not any(c.role == "model" for c in self.history)
        history = self.history if first_call else [_handoff(self.history)]
        last: LLMError = first_err
        for m in candidates:
            try:
                resp = self.p.generate(history, config, m, self.deadline)
            except (ModelBusyError, QuotaExhaustedError) as e:
                last = e
                continue
            except LLMError as e:  # e.g. the backup rejected the conversation: report the original problem
                raise self._final_error(first_err) from e
            self.model, self.history = m, list(history)
            return resp
        raise self._final_error(last)

    def _final_error(self, err: LLMError) -> LLMError:
        if isinstance(err, QuotaExhaustedError):
            return QuotaExhaustedError("The free daily Gemini quota is used up for all configured models "
                                       "(it resets at about 1:30 PM India time).")
        return err

    def send_user(self, text: str) -> LLMTurn:
        self.history.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))
        return self._call()

    def send_tool_results(self, results: list[ToolResult], final_only: bool = False) -> LLMTurn:
        parts = []
        for r in results:
            payload: dict[str, Any] = {"error": r.content} if r.is_error else {"result": r.content}
            parts.append(types.Part.from_function_response(name=r.name, response=payload,
                                                           id=None if r.call_id.startswith("call_") else r.call_id))
        self.history.append(types.Content(role="user", parts=parts))
        return self._call(final_only)


HANDOFF_NOTE = ("The steps below were already carried out by another AI model, which had to stop (busy or out of "
                "quota). Here is the complete record, including every tool result. Continue the same task from where "
                "it stopped: do not repeat queries whose results are shown; call the tools as needed.")


def _handoff(history: list[types.Content]) -> types.Content:
    """Flatten a Gemini conversation into one plain-text user message (no thought signatures)."""
    lines = [HANDOFF_NOTE, ""]
    for c in history:
        for part in c.parts or []:
            if getattr(part, "thought", False):
                continue
            if part.function_call:
                fc = part.function_call
                lines.append(f"ASSISTANT called {fc.name}({json.dumps(dict(fc.args or {}), default=str)})")
            elif part.function_response:
                fr = part.function_response
                lines.append(f"TOOL RESULT for {fr.name}: {json.dumps(fr.response, default=str)}")
            elif part.text:
                lines.append(f"{'USER' if c.role == 'user' else 'ASSISTANT'}: {part.text}")
    return types.Content(role="user", parts=[types.Part.from_text(text="\n".join(lines))])
