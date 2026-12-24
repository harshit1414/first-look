"""The only file that talks to Claude. Every stage goes through
run_agent(), directly or through ask().

It uses the Claude Agent SDK, which is Claude Code as a Python library. That is
what lets runs use a Claude subscription instead of an API key.
"""

import asyncio

from claude_agent_sdk import (
    AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, ClaudeSDKError, ResultMessage, SystemMessage,
)

from src.billing_guard import check_account, check_key_source, prepare_environment
from src.config import MAX_USD_PER_CALL, MODELS, PROJECT, StageError


spending = {"left": None}  # None means no overall cap, as during setup


def start_budget(usd):
    """Set the cap that all following calls share."""
    spending["left"] = usd


# What the technical messages mean for the person using the page.
EXPLANATIONS = (
    (("credit balance",), "Your Anthropic account has no credit. Add some at platform.claude.com under Billing, then continue."),
    (("hit your", "usage limit"), "Your usage limit was reached. Continue after it resets."),
    (("invalid x-api-key", "authentication", "401"), "Anthropic didn't accept the API key. Save a new one on the First Look page, then continue."),
    (("rate limit", "429", "overloaded", "529"), "Anthropic is busy or limiting requests. Wait a few minutes, then continue."),
    (("max_budget", "budget"), "The spending cap was reached."),
)


def explain(detail):
    """Put a plain-English reason in front of a technical message."""
    for words, meaning in EXPLANATIONS:
        if any(word in detail.lower() for word in words):
            return f"{meaning} ({detail})"
    return detail


def base_options(system, model, max_turns, max_usd, **extra):
    """Settings shared by every stage. Stages add their own through `extra`."""
    return ClaudeAgentOptions(
        model=MODELS[model],
        system_prompt=system,
        thinking={"type": "adaptive"},  # Claude decides how much to think
        effort="medium",
        max_turns=max_turns,
        max_budget_usd=max_usd if spending["left"] is None else min(max_usd, spending["left"]),
        cwd=PROJECT,
        # Keep personal Claude Code settings, skills, connectors and memory out.
        setting_sources=[],
        skills=[],
        strict_mcp_config=True,
        env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "ENABLE_TOOL_SEARCH": "false",
             "ENABLE_CLAUDEAI_MCP_SERVERS": "false"},  # also stops a confusing notice in the Terminal
        # Don't leave a copy of the confidential deck in ~/.claude.
        extra_args={"no-session-persistence": None},
        **extra,
    )


def read_usage(result, replies):
    """Token counts and cost from the SDK's final message."""
    usage = result.usage or {}
    fresh = usage.get("input_tokens", 0)
    cache_write = usage.get("cache_creation_input_tokens", 0)
    cache_read = usage.get("cache_read_input_tokens", 0)
    return {
        "input_tokens": fresh + cache_write + cache_read,
        "cached_input_tokens": cache_read,
        "output_tokens": usage.get("output_tokens", 0),
        "replies": replies,  # times Claude answered, counted by us
        "sdk_turns": result.num_turns,  # the SDK's own count: 1 + every tool used
        "api_price_usd": round(result.total_cost_usd or 0, 4),
    }


async def _run(content, options, billing):
    async def prompt():
        yield {
            "type": "user",
            "message": {"role": "user", "content": content},
            "parent_tool_use_id": None,
        }

    async with ClaudeSDKClient(options) as client:
        # Nothing has been sent yet. Stop here if the wrong account would pay.
        info = await client.get_server_info() or {}
        check_account(info.get("account") or {}, billing)

        replies = set()
        await client.query(prompt())
        async for message in client.receive_response():
            if isinstance(message, SystemMessage) and message.subtype == "init":
                check_key_source(message.data.get("apiKeySource"), billing)
            elif isinstance(message, AssistantMessage):
                replies.add(message.message_id)  # one reply can arrive in pieces
            elif isinstance(message, ResultMessage):
                return message, read_usage(message, len(replies))
    raise StageError("Claude ended without giving a result.")


def run_agent(content, options, billing):
    """Run Claude until it finishes or hits a limit. Return (the SDK's final message, usage)."""
    if spending["left"] is not None and spending["left"] < 0.05:
        raise StageError("The spending cap for one deck was reached.")
    prepare_environment(billing)
    try:
        result, usage = asyncio.run(_run(content, options, billing))
    except ClaudeSDKError as error:
        raise StageError(f"Claude couldn't run: {explain(str(error))}") from error
    if spending["left"] is not None:
        spending["left"] -= usage["api_price_usd"]
    return result, usage


def ask(content, system, schema, model, billing):
    """One question, one JSON answer. Return (answer, usage), or raise StageError."""
    options = base_options(
        system, model,
        max_turns=4,  # room for Claude to correct an answer that misses the schema
        max_usd=MAX_USD_PER_CALL,
        tools=[],  # no tools, so a hostile deck has nothing to misuse
        output_format={"type": "json_schema", "schema": schema},
    )
    result, usage = run_agent(content, options, billing)
    if result.stop_reason == "refusal":
        raise StageError("Claude declined to process this deck.", usage)
    if result.stop_reason == "max_tokens":
        raise StageError("Claude's answer was cut off at the length limit.", usage)
    if result.is_error or result.structured_output is None:
        # Covers plan limits reached, the budget cap, and answers that never fit the schema.
        detail = "; ".join(result.errors or []) or result.result or result.subtype
        raise StageError(explain(detail), usage)
    return result.structured_output, usage
