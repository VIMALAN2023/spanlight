"""Any OpenAI-compatible chat endpoint: OpenAI, Gemini, Ollama, vLLM, LiteLLM proxy."""

from __future__ import annotations

import json

import openai

from spanlight.llm.base import LLM, AgentHint, LLMError, LLMResponse, Message, ToolCall, ToolSpec


class OpenAICompatLLM(LLM):
    provider = "openai"

    def __init__(self, base_url: str | None, api_key: str | None) -> None:
        self._client = openai.AsyncOpenAI(base_url=base_url, api_key=api_key or "not-needed", timeout=60)
        if base_url and "generativelanguage.googleapis.com" in base_url:
            self.provider = "gcp.gemini"
        elif base_url and ("11434" in base_url or "ollama" in base_url):
            self.provider = "ollama"

    async def chat(
        self,
        model: str,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        hint: AgentHint | None = None,
    ) -> LLMResponse:
        kwargs = {"model": model, "messages": messages}
        if tools:
            kwargs["tools"] = [t.to_openai() for t in tools]
        try:
            resp = await self._client.chat.completions.create(**kwargs)
        except openai.APIStatusError as e:
            raise LLMError(str(e), f"http.{e.status_code}") from e
        except openai.APITimeoutError as e:
            raise LLMError(str(e), "timeout") from e
        except openai.APIError as e:
            raise LLMError(str(e), type(e).__name__) from e

        choice = resp.choices[0]
        calls = []
        for tc in choice.message.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args, extra=dict(tc.model_extra or {})))
        usage = resp.usage
        return LLMResponse(
            model=resp.model or model,
            content=choice.message.content,
            tool_calls=calls,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            finish_reason=choice.finish_reason or "stop",
        )
