"""Pick the LLM provider from settings: LLM_PROVIDER=gemini | claude."""
from __future__ import annotations

from insightagent.config import REPO_ROOT, Settings, get_settings
from insightagent.llm.base import (ChatSession, LLMError, LLMProvider, LLMTurn, QuotaExhaustedError, ToolCall,
                                   ToolResult, ToolSpec, Usage)


def get_provider(settings: Settings | None = None) -> LLMProvider:
    s = settings or get_settings()
    name = s.llm_provider.strip().lower()
    if name == "gemini":
        from insightagent.llm.gemini import DEFAULT_FALLBACK_MODEL, GeminiProvider

        provider: LLMProvider = GeminiProvider(s.gemini_api_key, s.llm_model, s.llm_max_retries,
                                               fallback_model=s.llm_fallback_model or DEFAULT_FALLBACK_MODEL)
    elif name in ("claude", "anthropic"):
        from insightagent.llm.claude import ClaudeProvider

        provider = ClaudeProvider(s.anthropic_api_key, s.llm_model, s.llm_max_retries)
    else:
        raise LLMError(f"Unknown LLM_PROVIDER '{s.llm_provider}'. Use 'gemini' or 'claude'.")
    if s.llm_cache:
        from insightagent.llm.cache import CachedProvider

        provider = CachedProvider(provider, REPO_ROOT / ".cache" / "llm")
    return provider


__all__ = ["get_provider", "ChatSession", "LLMError", "LLMProvider", "LLMTurn", "QuotaExhaustedError",
           "ToolCall", "ToolResult", "ToolSpec", "Usage"]
