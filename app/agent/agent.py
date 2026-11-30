"""The voice agent: a LangChain agent with the care plan in its prompt and a safety middleware.

Why `create_agent` rather than Deep Agents: a phone conversation is latency-bound and needs a
handful of narrow tools; planning, filesystem and sub-agent harness features would add tokens
and round trips without helping the caller.

Safety is enforced in code, not the prompt:
- urgency comes from the rule engine inside `record_observations`;
- if the caller mentions a symptom and the model answers without recording it,
  `require_symptom_recording` discards that answer and sends the model back once;
- when it finds an emergency (or any rule marked speak-verbatim), `VerbatimSafetyMiddleware`
  ends the turn with the clinician-approved script, word for word, before the model can
  paraphrase or soften it.
"""

from functools import lru_cache
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentState,
    ModelRequest,
    after_model,
    before_model,
    dynamic_prompt,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.runtime import Runtime

from app.db.config import get_settings

from .context import CallContext
from .safety import mentions_symptom
from .tools import TOOLS


@dynamic_prompt
def care_plan_prompt(request: ModelRequest[CallContext]) -> str:
    """The system prompt is rendered once per call (patient, plan, today's phase)."""
    return request.runtime.context.system_prompt


@before_model(can_jump_to=["end"])
def speak_verbatim_instruction(state: AgentState, runtime: Runtime[CallContext]) -> dict[str, Any] | None:
    """If a tool flagged an instruction to be spoken word for word, say it and end the turn."""
    turn = runtime.context.turn
    if turn.verbatim and not turn.verbatim_spoken:
        turn.verbatim_spoken = True
        return {"messages": [AIMessage(content=turn.verbatim)], "jump_to": "end"}
    return None


SYSTEM_CHECK = "system_check"
NUDGE = (
    "[System check, not from the caller] The caller mentioned a symptom, a measurement or how they feel, "
    "but nothing was recorded. Call record_observations with what they said (including anything they said "
    "is absent) before answering. If they truly mentioned no symptom, answer as before."
)


@after_model(can_jump_to=["model"])
def require_symptom_recording(state: AgentState, runtime: Runtime[CallContext]) -> dict[str, Any] | None:
    """If the model answered a symptom without recording it, drop that answer and send it back once.

    Urgency comes only from the rule engine, so a reply that skips `record_observations` after
    the caller describes a symptom could miss a red flag.
    """
    ctx = runtime.context
    turn = ctx.turn
    last = state["messages"][-1]
    if not isinstance(last, AIMessage) or last.tool_calls or turn.observations_attempted or turn.nudged or turn.verbatim:
        return None
    caller = next(
        (m for m in reversed(state["messages"]) if isinstance(m, HumanMessage) and m.name != SYSTEM_CHECK), None
    )
    if caller is None or not mentions_symptom(caller.text, ctx.symptom_terms):
        return None
    turn.nudged = True
    return {"messages": [RemoveMessage(id=last.id), HumanMessage(NUDGE, name=SYSTEM_CHECK)], "jump_to": "model"}


def build_model(effort: str | None = None) -> BaseChatModel:
    """The chat model for the configured provider (`LLM_PROVIDER` in .env)."""
    s = get_settings()
    effort = effort or s.agent_effort
    if s.llm_provider == "groq":
        from langchain_groq import ChatGroq

        if s.groq_api_key is None:
            raise RuntimeError("GROQ_API_KEY is not set (add it to .env)")
        return ChatGroq(
            model=s.model_name,
            api_key=s.groq_api_key,
            reasoning_effort=effort,
            temperature=s.agent_temperature,
            max_tokens=4096,
            timeout=30,
            max_retries=2,
        )
    from langchain_anthropic import ChatAnthropic

    if s.anthropic_api_key is None:
        raise RuntimeError("ANTHROPIC_API_KEY is not set (add it to .env)")
    return ChatAnthropic(
        model=s.model_name, api_key=s.anthropic_api_key, max_tokens=4096, effort=effort, timeout=30, max_retries=2
    )


def build_agent(model: BaseChatModel | None = None, checkpointer: BaseCheckpointSaver | None = None):
    middleware = [care_plan_prompt, speak_verbatim_instruction, require_symptom_recording]
    model = model or build_model()
    if type(model).__name__ == "ChatAnthropic":
        from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware

        middleware.append(AnthropicPromptCachingMiddleware(ttl="5m"))
    return create_agent(
        model=model,
        tools=TOOLS,
        middleware=middleware,
        context_schema=CallContext,
        checkpointer=checkpointer or InMemorySaver(),
        name="consult_it_voice_agent",
    )


@lru_cache
def get_agent():
    return build_agent()
