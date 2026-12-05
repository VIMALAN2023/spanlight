"""Span attribute names.

`gen_ai.*` follow the OpenTelemetry GenAI semantic conventions, so any OTel backend
understands them. `spanlight.*` are the few extras the dashboard needs that the
conventions don't cover yet (span role, outcome, guardrail verdicts, cost).
"""

# OpenTelemetry GenAI semantic conventions
OPERATION = "gen_ai.operation.name"  # invoke_agent | chat | execute_tool
PROVIDER = "gen_ai.provider.name"
AGENT_NAME = "gen_ai.agent.name"
REQUEST_MODEL = "gen_ai.request.model"
RESPONSE_MODEL = "gen_ai.response.model"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
FINISH_REASONS = "gen_ai.response.finish_reasons"
TOOL_NAME = "gen_ai.tool.name"
TOOL_CALL_ID = "gen_ai.tool.call.id"
CONVERSATION_ID = "gen_ai.conversation.id"
ERROR_TYPE = "error.type"
USER_ID = "user.id"

# Spanlight extensions
KIND = "spanlight.span.kind"  # workflow | agent | llm | tool | guardrail
OUTCOME = "spanlight.outcome"  # success | failed | blocked   (workflow spans)
COST_USD = "spanlight.cost.usd"
INPUT_PREVIEW = "spanlight.input"
OUTPUT_PREVIEW = "spanlight.output"
TOOL_ARGS = "spanlight.tool.arguments"
TOOL_RESULT = "spanlight.tool.result"
GUARDRAIL_NAME = "spanlight.guardrail.name"
GUARDRAIL_STAGE = "spanlight.guardrail.stage"  # input | output
GUARDRAIL_DECISION = "spanlight.guardrail.decision"  # pass | redact | block
HANDOFF_TO = "spanlight.handoff.to"
AGENT_PATH = "spanlight.agent.path"
RETRY_ATTEMPT = "spanlight.retry.attempt"

# Roll-ups on the workflow span, so listing requests never needs to scan child spans.
TOTAL_INPUT_TOKENS = "spanlight.total.input_tokens"
TOTAL_OUTPUT_TOKENS = "spanlight.total.output_tokens"
TOTAL_COST_USD = "spanlight.total.cost.usd"
LLM_CALLS = "spanlight.total.llm_calls"
TOOL_CALLS = "spanlight.total.tool_calls"

KIND_WORKFLOW = "workflow"
KIND_AGENT = "agent"
KIND_LLM = "llm"
KIND_TOOL = "tool"
KIND_GUARDRAIL = "guardrail"

OUTCOME_SUCCESS = "success"
OUTCOME_FAILED = "failed"
OUTCOME_BLOCKED = "blocked"
