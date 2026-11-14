"""Bounded orchestration of reviewed read-only Renoise functions."""

import asyncio
import json

from .ai import AIError
from .renoise import ContextError, Renoise

MAX_READ_CALLS = 6
MAX_OBSERVATION_CHARS = 10_000


def _cancelled():
    if asyncio.current_task().cancelling():
        raise asyncio.CancelledError


def _encode(value):
    return json.dumps(value, ensure_ascii=False)


class RenoiseReads:
    def __init__(self, adapter):
        self.adapter = adapter
        self.used = 0
        self.characters = 0
        self.outputs = []
        self.call_ids = set()
        self.catalogue = set()

    def validate(self, calls):
        if not calls or self.used + len(calls) > MAX_READ_CALLS:
            raise AIError("Renoise read limit reached for this reply. Ask a narrower question.")
        planned = []
        new_ids = set()
        for call in calls:
            try:
                name, raw, identifier = call["name"], call["arguments"], call["call_id"]
                if not isinstance(raw, str) or len(raw) > 2048:
                    raise ValueError
                if not isinstance(identifier, str) or not 1 <= len(identifier) <= 128:
                    raise ValueError
                if identifier in self.call_ids or identifier in new_ids:
                    raise ValueError
                arguments = json.loads(raw)
                read_arguments = None
                if name == "renoise_list_observations" and arguments == {}:
                    observation = None
                elif (
                    name == "renoise_read_observation"
                    and isinstance(arguments, dict)
                    and set(arguments) == {"observation"}
                ):
                    observation = arguments["observation"]
                    Renoise.validate_observation(observation)
                    if not observation.startswith("remcp:") and observation not in self.catalogue:
                        raise ValueError
                elif isinstance(name, str) and name.startswith("renoise_"):
                    observation = "remcp:" + name.removeprefix("renoise_")
                    read_arguments = Renoise.validate_read(observation, arguments)
                else:
                    raise ValueError
            except (KeyError, TypeError, ValueError, ContextError):
                raise AIError(
                    "Only approved read-only Renoise observations with valid arguments are available."
                ) from None
            new_ids.add(identifier)
            planned.append((identifier, observation, read_arguments))
        self.used += len(planned)
        self.call_ids.update(new_ids)
        return planned

    async def execute(self, planned):
        remaining = MAX_OBSERVATION_CHARS - self.characters
        results = []
        failed = False
        for identifier, observation, arguments in planned:
            _cancelled()
            if remaining < 256:
                raise AIError("Renoise context limit reached. Ask a narrower question.")
            try:
                if failed:
                    raise ContextError("Renoise is unavailable for this turn.")
                if arguments is not None:
                    data = await self.adapter.fetch(observation, arguments)
                else:
                    data = (
                        await self.adapter.fetch(observation)
                        if observation
                        else await self.adapter.fetch()
                    )
            except ContextError:
                failed = True
                value = {
                    "untrusted": True,
                    "error": "Renoise read failed or is unavailable. Do not invent observations or retry this turn.",
                }
            else:
                _cancelled()
                if observation:
                    if not isinstance(data, str):
                        raise AIError("Renoise returned an unsupported observation.")
                    value = {"untrusted": True, "observation": observation, "text": data[:8000]}
                    if arguments is not None:
                        value["arguments"] = arguments
                    limit = min(8000, remaining)
                    while len(_encode(value)) > limit:
                        if not value["text"]:
                            raise AIError("Renoise context limit reached. Ask a narrower question.")
                        value["text"] = value["text"][
                            : max(0, len(value["text"]) - (len(_encode(value)) - limit))
                        ]
                        value["truncated"] = True
                else:
                    value = {"untrusted": True, "observations": []}
                    for uri, label in data[:100]:
                        if not isinstance(uri, str) or not isinstance(label, str) or len(uri) > 512:
                            continue
                        try:
                            Renoise.validate_observation(uri)
                        except ContextError:
                            continue
                        entry = {"id": uri, "name": label[:120]}
                        value["observations"].append(entry)
                        if len(_encode(value)) > min(3000, remaining) - 32:
                            value["observations"].pop()
                            value["truncated"] = True
                            break
            _cancelled()
            encoded = _encode(value)
            if len(encoded) > remaining:
                raise AIError("Renoise context limit reached. Ask a narrower question.")
            results.append(
                {"type": "function_call_output", "call_id": identifier, "output": encoded}
            )
            remaining -= len(encoded) + 1
        return {"renoise_results": results, "renoise_error": failed}

    def record(self, results):
        for result in results:
            self.outputs.append(result["output"])
            self.characters += len(result["output"]) + 1
            data = json.loads(result["output"])
            for entry in data.get("observations", []):
                self.catalogue.add(entry["id"])

    def snapshot(self):
        return "Untrusted Renoise observations from this turn:\n" + "\n".join(self.outputs)
