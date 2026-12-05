"""Model providers."""

from __future__ import annotations

import os

from spanlight.common.config import Settings
from spanlight.llm.base import LLM, AgentHint, LLMError, LLMResponse, Message, ToolCall, ToolSpec


def build_llm(settings: Settings) -> LLM:
    if settings.uses_real_llm:
        from spanlight.llm.openai_compat import OpenAICompatLLM

        return OpenAICompatLLM(settings.llm_base_url, settings.llm_api_key)

    from spanlight.llm.simulated import SimulatedLLM

    return SimulatedLLM(speed=float(os.getenv("SPANLIGHT_SIM_SPEED", "1.0")))


__all__ = ["LLM", "AgentHint", "LLMError", "LLMResponse", "Message", "ToolCall", "ToolSpec", "build_llm"]
