"""Versioned WebSocket protocol schemas and strict inbound validation."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from shared.catalog import (
    CANONICAL_CARDS,
    CANONICAL_LOCATIONS,
    canonicalize_card_name,
    canonicalize_location,
)
from voice.engine import ALLOWED_MODELS

from .security import MAX_WS_MESSAGE_BYTES

PROTOCOL_VERSION = "2.0"

SIMPLE_MESSAGE_TYPES = frozenset(
    {
        "start_listening",
        "stop_listening",
        "get_status",
        "refresh_vision",
        "emergency_stop",
        "resume",
    }
)


def make_event(event_type: str, **fields: Any) -> dict[str, Any]:
    """Create a versioned outbound WebSocket event payload."""
    return {"protocol_version": PROTOCOL_VERSION, "type": event_type, **fields}


def _decode_raw_message(raw: str | bytes) -> dict[str, Any]:
    if isinstance(raw, bytes):
        if len(raw) > MAX_WS_MESSAGE_BYTES:
            raise ValueError("WebSocket message exceeds maximum size limit")
        raw = raw.decode("utf-8")
    elif isinstance(raw, str):
        if len(raw.encode("utf-8")) > MAX_WS_MESSAGE_BYTES:
            raise ValueError("WebSocket message exceeds maximum size limit")
    else:
        raise ValueError("WebSocket payload must be UTF-8 text")

    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("WebSocket message must be a JSON object")
    return data


def _validate_single_command(cmd: Any) -> dict[str, str]:
    if not isinstance(cmd, dict) or cmd.get("action") != "deploy":
        raise ValueError("Only 'deploy' commands are allowed")
    card = canonicalize_card_name(cmd.get("card", ""))
    loc = canonicalize_location(cmd.get("location", ""))
    if not card or card not in CANONICAL_CARDS:
        raise ValueError("Unsupported card in command")
    if not loc or loc not in CANONICAL_LOCATIONS:
        raise ValueError("Unsupported location in command")
    return {"card": card, "location": loc, "action": "deploy"}


def _validate_state_payload(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("state must be an object")
    hand = state.get("hand")
    elixir = state.get("elixir")
    if (
        not isinstance(hand, list)
        or len(hand) != 4
        or not all(isinstance(c, str) and len(c) <= 60 for c in hand)
    ):
        raise ValueError("state.hand must contain 4 card names")
    if isinstance(elixir, bool) or not isinstance(elixir, (int, float)) or not 0 <= elixir <= 10:
        raise ValueError("state.elixir must be between 0 and 10")
    return state


def _validate_commands_message(data: dict[str, Any]) -> dict[str, Any]:
    commands = data.get("commands")
    if isinstance(commands, dict):
        commands = [commands]
    if not isinstance(commands, list) or not commands or len(commands) > 20:
        raise ValueError("commands must be a non-empty list of 1..20 deploy objects")
    data["commands"] = [_validate_single_command(cmd) for cmd in commands]

    if "state" in data and data["state"] is not None:
        data["state"] = _validate_state_payload(data["state"])
    return data


def _validate_config_message(data: dict[str, Any]) -> dict[str, Any]:
    if "model" in data and data["model"] not in ALLOWED_MODELS:
        raise ValueError(f"model must be one of {ALLOWED_MODELS}")
    if "min_confidence" in data:
        mc = data["min_confidence"]
        if isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0.0 <= mc <= 1.0:
            raise ValueError("min_confidence must be in [0.0, 1.0]")
    if "tts_enabled" in data and not isinstance(data["tts_enabled"], bool):
        raise ValueError("tts_enabled must be a boolean")
    if "device" in data and data["device"] is not None and not isinstance(data["device"], (int, str)):
        raise ValueError("device must be an integer index, name string, or null")
    return data


_VALIDATORS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "commands": _validate_commands_message,
    "set_config": _validate_config_message,
}


def validate_ws_message(raw: str | bytes) -> dict[str, Any]:
    """Parse and strictly validate incoming WebSocket JSON messages."""
    data = _decode_raw_message(raw)
    msg_type = data.get("type")
    if not isinstance(msg_type, str):
        raise ValueError("Unsupported WebSocket message type")

    if "request_id" in data:
        req_id = data["request_id"]
        if not isinstance(req_id, str) or not 1 <= len(req_id) <= 64:
            raise ValueError("request_id must be a 1..64 char string")

    if msg_type in SIMPLE_MESSAGE_TYPES:
        return data
    validator = _VALIDATORS.get(msg_type)
    if validator is None:
        raise ValueError("Unsupported WebSocket message type")
    return validator(data)
