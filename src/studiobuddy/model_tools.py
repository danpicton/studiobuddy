"""Trusted Responses function schemas and bounded provider output parsing."""

import json

from .renoise_catalogue import read_functions

RENOISE_TOOLS = (
    {
        "type": "function",
        "name": "renoise_list_observations",
        "description": "List the read-only observations available from the local Renoise project. No audio or writes.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "renoise_read_observation",
        "description": "Read an argument-free Renoise observation/resource from the catalogue. For indexed details use the typed renoise_* functions instead. Never edits the song or executes code.",
        "parameters": {
            "type": "object",
            "properties": {
                "observation": {
                    "type": "string",
                    "description": "Exact identifier returned by renoise_list_observations.",
                }
            },
            "required": ["observation"],
            "additionalProperties": False,
        },
        "strict": True,
    },
) + read_functions()


def tool_options(tools):
    if not tools:
        return {}
    return {
        "tools": list(tools),
        "tool_choice": "auto",
        "parallel_tool_calls": False,
        "include": ["reasoning.encrypted_content"],
    }


def response_result(text, usage, output, *, allow_tools=False):
    result = {"text": text, "tokens": usage.total_tokens if usage else 0}
    output = output or []
    calls = [item for item in output if item.type == "function_call"]
    if not calls:
        return result
    if not allow_tools:
        raise ValueError("Unexpected function request")
    items = [item.model_dump(exclude_none=True) for item in output]
    if len(items) > 20 or len(json.dumps(items)) > 100_000:
        raise ValueError("Oversized tool response")
    result["tool_calls"] = [item.model_dump(exclude_none=True) for item in calls]
    result["output"] = items
    return result
