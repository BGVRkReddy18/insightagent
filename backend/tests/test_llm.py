import pytest
from google.genai import errors as gerrors
from google.genai import types

from insightagent import config
from insightagent.llm import LLMError, QuotaExhaustedError, ToolResult, ToolSpec, get_provider
from insightagent.llm.cache import CachedProvider
from insightagent.llm.fake import FakeProvider, call
from insightagent.llm.base import LLMTurn
from insightagent.llm.gemini import GeminiProvider

TOOLS = [ToolSpec("run_sql", "Run a query", {"type": "object", "properties": {"sql": {"type": "string"}}})]


def _resp(text=None, fn=None):
    parts = []
    if text:
        parts.append(types.Part.from_text(text=text))
    if fn:
        parts.append(types.Part(function_call=types.FunctionCall(id="abc", name=fn[0], args=fn[1])))
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts), finish_reason="STOP")],
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=50, candidates_token_count=7),
    )


class _Models:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.models = getattr(self, "models", []) + [model]
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


def _gemini(outcomes, sleeps):
    p = GeminiProvider(api_key="test", sleep=sleeps.append, max_retries=3)
    p.client = type("C", (), {"models": _Models(outcomes)})()
    return p


def _err(code, msg, details=None):
    return gerrors.ClientError(code, {"error": {"code": code, "message": msg, "status": "X", "details": details or []}})


def test_gemini_parses_tool_calls_and_usage():
    sleeps = []
    p = _gemini([_resp(text="Let me check", fn=("run_sql", {"sql": "SELECT 1"})), _resp(text="Done")], sleeps)
    s = p.start("sys", TOOLS)
    t = s.send_user("hi")
    assert t.tool_calls[0].name == "run_sql" and t.tool_calls[0].args == {"sql": "SELECT 1"}
    assert t.text == "Let me check" and t.usage.input_tokens == 50
    t2 = s.send_tool_results([ToolResult(t.tool_calls[0].id, "run_sql", "| x |")])
    assert t2.text == "Done" and not t2.tool_calls
    assert len(s.history) == 4  # user, model, tool results, model


def test_gemini_waits_on_rate_limit_then_succeeds():
    sleeps = []
    details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]
    p = _gemini([_err(429, "Resource exhausted", details), _resp(text="ok")], sleeps)
    assert p.start("s", []).send_user("x").text == "ok"
    assert sleeps == [7.0]


DAILY = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
          "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]}]
MINUTE = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
           "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"},
                          {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
          {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "12s"}]


def test_gemini_daily_quota_fails_fast():
    sleeps = []
    p = _gemini([_err(429, "You exceeded your current quota", DAILY)], sleeps)
    p.fallback_models = []
    with pytest.raises(QuotaExhaustedError, match="daily quota"):
        p.start("s", []).send_user("x")
    assert sleeps == []


def test_gemini_per_minute_limit_waits_even_if_day_quota_is_listed():
    sleeps = []
    p = _gemini([_err(429, "You exceeded your current quota", MINUTE), _resp(text="ok")], sleeps)
    assert p.start("s", []).send_user("x").text == "ok" and sleeps == [12.0]


def test_gemini_daily_quota_moves_to_next_model_on_first_call():
    sleeps = []
    p = _gemini([_err(429, "q", DAILY), _err(429, "q", DAILY), _resp(text="ok")], sleeps)
    p.model, p.fallback_models = "a", ["b", "c"]
    t = p.start("s", []).send_user("x")
    assert t.model == "c" and p.client.models.models == ["a", "b", "c"]


def test_gemini_gives_up_after_retries():
    sleeps = []
    p = _gemini([_err(429, "slow down")] * 4, sleeps)
    with pytest.raises(LLMError, match="per minute"):
        p.start("s", []).send_user("x")
    assert len(sleeps) == 3


def test_missing_key_is_clear(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    config.get_settings.cache_clear()
    with pytest.raises(LLMError, match="GEMINI_API_KEY is not set"):
        get_provider()


def test_unknown_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    config.get_settings.cache_clear()
    with pytest.raises(LLMError, match="Unknown LLM_PROVIDER"):
        get_provider()


def test_cache_replays_without_calls(tmp_path):
    script = [call("run_sql", sql="SELECT 1"), LLMTurn(text="final")]
    fake = FakeProvider(list(script))
    cp = CachedProvider(fake, tmp_path)
    s = cp.start("sys", TOOLS)
    t1 = s.send_user("q")
    t2 = s.send_tool_results([ToolResult(t1.tool_calls[0].id, "run_sql", "r")])
    assert fake.calls == 2 and not t1.cached and t2.text == "final"

    fake2 = FakeProvider([])  # would return "script exhausted" if called
    s2 = CachedProvider(fake2, tmp_path).start("sys", TOOLS)
    r1 = s2.send_user("q")
    r2 = s2.send_tool_results([ToolResult(r1.tool_calls[0].id, "run_sql", "r")])
    assert fake2.calls == 0 and r1.cached and r2.cached and r2.text == "final"


def test_cache_miss_goes_live_with_full_history(tmp_path):
    fake = FakeProvider([call("run_sql", sql="SELECT 1"), LLMTurn(text="A")])
    s = CachedProvider(fake, tmp_path).start("sys", TOOLS)
    s.send_user("q")
    s.send_tool_results([ToolResult("t0_run_sql", "run_sql", "r")])

    fake2 = FakeProvider([call("run_sql", sql="SELECT 1"), LLMTurn(text="B")])
    s2 = CachedProvider(fake2, tmp_path).start("sys", TOOLS)
    assert s2.send_user("q").cached
    out = s2.send_tool_results([ToolResult("t0_run_sql", "run_sql", "DIFFERENT")])  # miss
    assert out.text == "B" and fake2.calls == 2  # replayed the user turn, then the new one
    assert fake2.sessions[0].seen[0] == ("user", "q")


def test_gemini_overloaded_model_falls_back_on_first_call_only():
    sleeps = []
    busy = gerrors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    p = _gemini([busy] * 4 + [_resp(fn=("run_sql", {"sql": "SELECT 1"}))] + [busy] * 4, sleeps)
    p.model, p.fallback_models = "big", ["small"]
    s = p.start("s", TOOLS)
    t = s.send_user("x")
    assert t.model == "small" and p.client.models.models == ["big"] * 4 + ["small"]
    assert sleeps == [3.0, 6.0, 12.0]
    with pytest.raises(LLMError, match="overloaded"):  # mid-run: no switching, clear error
        s.send_tool_results([ToolResult(t.tool_calls[0].id, "run_sql", "r")])


def test_gemini_timeout_is_bounded_and_retried_once():
    import time as _t

    class ReadTimeout(Exception):
        pass

    sleeps = []
    p = _gemini([ReadTimeout("slow"), ReadTimeout("slow")], sleeps)
    p.fallback_models = []
    s = p.start("s", [])
    with pytest.raises(LLMError, match="did not answer"):
        s.send_user("x")
    assert p.client.models.calls == 2

    p2 = _gemini([], sleeps)
    s2 = p2.start("s", [])
    s2.deadline = _t.monotonic() + 3  # less than the minimum request time left
    from insightagent.llm.base import RunDeadlineError
    with pytest.raises(RunDeadlineError):
        s2.send_user("x")
    assert p2.client.models.calls == 0
