"""Reviewed ReMCP read contracts, independent of server-provided schemas/text."""

from copy import deepcopy


def _index(description, minimum):
    return {"type": "integer", "minimum": minimum, "maximum": 2**31 - 1, "description": description}


TRACK = _index("1-based track index.", 1)
INSTRUMENT = _index("0-based instrument index.", 0)
PATTERN = _index("0-based pattern index.", 0)
DEVICE = _index("1-based device index; 1 is the Mixer.", 1)
FILTER = {"type": "string", "maxLength": 256, "description": "Case-insensitive substring."}

# name: (description, properties, optional property names)
READ_CONTRACTS = {
    "song_get_info": ("Song information", {}, ()),
    "tracks_list": ("Tracks", {}, ()),
    "patterns_list": ("Patterns", {}, ()),
    "instruments_list": ("Instruments", {}, ()),
    "sequencer_list": ("Arrangement", {}, ()),
    "track_get_info": ("Detailed track information", {"index": TRACK}, ()),
    "instrument_get_info": ("Detailed instrument information", {"index": INSTRUMENT}, ()),
    "pattern_get_info": ("Pattern information and line count", {"index": PATTERN}, ()),
    "pattern_get_notes": (
        "Read non-empty notes and effects in a pattern track",
        {"pattern": PATTERN, "track": TRACK},
        (),
    ),
    "sample_list": ("Sample metadata in an instrument (no audio)", {"index": INSTRUMENT}, ()),
    "track_devices_list": ("Track DSP chain", {"index": TRACK}, ()),
    "track_device_get_params": (
        "Read current DSP device parameter values",
        {"index": TRACK, "device_index": DEVICE},
        (),
    ),
    "track_devices_available": (
        "Available track FX device paths",
        {"index": TRACK, "filter": FILTER},
        ("filter",),
    ),
    "plugins_search": (
        "Search installed FX/instrument plugin paths without loading plugins",
        {"filter": FILTER, "type": {"type": "string", "enum": ["all", "fx", "instrument"]}},
        ("type",),
    ),
    "transport_get_bpm": ("Current BPM", {}, ()),
    "transport_get_lpb": ("Current lines per beat", {}, ()),
    "transport_get_tpl": ("Current ticks per line", {}, ()),
    "transport_get_position": ("Current playback position and playing state", {}, ()),
}


def validate_read(name, arguments):
    """Validate before any network access; return only normalized allowed arguments."""
    if name not in READ_CONTRACTS or not isinstance(arguments, dict):
        raise ValueError("Unsupported read")
    _, properties, optional = READ_CONTRACTS[name]
    if set(arguments) - properties.keys() or properties.keys() - set(arguments) - set(optional):
        raise ValueError("Invalid arguments")
    normalized = {}
    for key, value in arguments.items():
        if value is None and key in optional:
            continue
        schema = properties[key]
        if schema["type"] == "integer":
            valid = type(value) is int and schema["minimum"] <= value <= schema["maximum"]
        else:
            valid = isinstance(value, str) and len(value) <= schema.get("maxLength", 256)
            if "enum" in schema:
                valid = valid and value in schema["enum"]
        if not valid:
            raise ValueError("Invalid argument value")
        normalized[key] = value
    return normalized


def read_functions():
    functions = []
    for name, (description, properties, optional) in READ_CONTRACTS.items():
        properties = deepcopy(properties)
        for key in optional:
            properties[key]["type"] = [properties[key]["type"], "null"]
            if "enum" in properties[key]:
                properties[key]["enum"].append(None)
            properties[key]["description"] = properties[key].get("description", "") + (
                " Use null for the default."
            )
        functions.append(
            {
                "type": "function",
                "name": f"renoise_{name}",
                "description": description
                + ". Read-only; available only when advertised by ReMCP.",
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(properties),
                    "additionalProperties": False,
                },
                "strict": True,
            }
        )
    return tuple(functions)
