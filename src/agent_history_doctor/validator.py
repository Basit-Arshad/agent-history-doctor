"""Validate complete Chat Completions-style tool-call sequences.

This module checks message relationships rather than provider-specific content.
It never executes tools, calls a model, or modifies the input history.
"""

from dataclasses import dataclass
from typing import Any


class InputFormatError(ValueError):
    """The input cannot be interpreted as a conversation history."""


@dataclass(frozen=True)
class Finding:
    """One lifecycle or message-shape violation."""

    code: str
    message: str
    path: str
    message_index: int | None = None
    call_id: str | None = None
    related_message_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "message_index": self.message_index,
            "call_id": self.call_id,
            "related_message_index": self.related_message_index,
        }


@dataclass(frozen=True)
class ValidationReport:
    """Deterministic validation outcome; a passing result is not API conformance."""

    message_count: int
    tool_call_count: int
    tool_response_count: int
    pending_call_count: int
    findings: tuple[Finding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "ok": self.ok,
            "message_count": self.message_count,
            "tool_call_count": self.tool_call_count,
            "tool_response_count": self.tool_response_count,
            "pending_call_count": self.pending_call_count,
            "error_count": len(self.findings),
            "findings": [finding.to_dict() for finding in self.findings],
        }


@dataclass(frozen=True)
class _Call:
    message_index: int
    path: str


def _extract_messages(payload: object) -> tuple[list[Any], str]:
    if isinstance(payload, list):
        return payload, "$"
    if isinstance(payload, dict) and isinstance(payload.get("messages"), list):
        return payload["messages"], "$.messages"
    raise InputFormatError(
        "Expected a JSON array of messages or an object with a 'messages' array."
    )


def _nonempty_id(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_history(payload: object, *, allow_pending: bool = False) -> ValidationReport:
    """Check tool-call lifecycle integrity in a full, chronological message history.

    `payload` is a list of messages or an object containing a messages list.
    A tool result must reference a call in the immediately preceding assistant
    call group. Results in a parallel group may arrive in any order.

    By default every call must have a result, as expected when sending a complete
    history to a model. Set allow_pending=True only for intermediate captures;
    this permits unresolved calls at the end, not in earlier groups.

    Raises InputFormatError when the outer payload is not a message list.
    Checks do not validate provider schemas, tool argument JSON, or tool results.
    """
    messages, root = _extract_messages(payload)
    findings: list[Finding] = []
    # Keep the current group until the next non-tool message. This lets us
    # distinguish duplicate results from orphaned ones after a group completes.
    group: dict[str, _Call] = {}
    pending: dict[str, _Call] = {}
    all_calls: dict[str, _Call] = {}
    resolved: set[str] = set()
    call_count = 0
    response_count = 0

    def close_group(boundary: int | None) -> None:
        for call_id, call in pending.items():
            reason = (
                "Tool call has no matching response before the next non-tool message."
                if boundary is not None
                else "Tool call has no matching response at the end of the history."
            )
            findings.append(
                Finding(
                    "MISSING_TOOL_RESPONSE",
                    reason,
                    call.path,
                    call.message_index,
                    call_id,
                    boundary,
                )
            )
        group.clear()
        pending.clear()

    if not messages:
        findings.append(Finding("EMPTY_HISTORY", "The message history is empty.", root))

    for index, message in enumerate(messages):
        path = f"{root}[{index}]"
        if not isinstance(message, dict):
            close_group(index)
            findings.append(Finding("INVALID_MESSAGE", "Expected an object.", path, index))
            continue

        role = message.get("role")
        if role != "tool":
            close_group(index)

        if (
            role in ("user", "system", "developer", "tool")
            and message.get("tool_calls") is not None
        ):
            findings.append(
                Finding(
                    "UNEXPECTED_TOOL_CALLS",
                    "Only assistant messages can contain tool_calls.",
                    f"{path}.tool_calls",
                    index,
                )
            )

        if role == "assistant":
            calls = message.get("tool_calls")
            # SDK serializers may produce null for absent tool calls.
            if calls is None:
                continue
            if not isinstance(calls, list):
                findings.append(
                    Finding(
                        "INVALID_TOOL_CALLS",
                        "Expected 'tool_calls' to be an array.",
                        f"{path}.tool_calls",
                        index,
                    )
                )
                continue
            for call_index, raw_call in enumerate(calls):
                call_count += 1
                call_path = f"{path}.tool_calls[{call_index}]"
                if not isinstance(raw_call, dict):
                    findings.append(
                        Finding("INVALID_TOOL_CALL", "Expected an object.", call_path, index)
                    )
                    continue
                call_id = raw_call.get("id")
                if not _nonempty_id(call_id):
                    findings.append(
                        Finding(
                            "INVALID_TOOL_CALL_ID",
                            "Tool call ID must be a non-empty string.",
                            f"{call_path}.id",
                            index,
                        )
                    )
                    continue
                assert isinstance(call_id, str)
                call = _Call(index, call_path)
                previous = all_calls.get(call_id)
                if previous is not None:
                    findings.append(
                        Finding(
                            "DUPLICATE_TOOL_CALL_ID",
                            "Tool call ID has already appeared in this history.",
                            f"{call_path}.id",
                            index,
                            call_id,
                            previous.message_index,
                        )
                    )
                if call_id not in group:
                    group[call_id] = call
                    pending[call_id] = call
                    all_calls.setdefault(call_id, call)
            continue

        if role == "tool":
            response_count += 1
            call_id = message.get("tool_call_id")
            if not _nonempty_id(call_id):
                findings.append(
                    Finding(
                        "INVALID_TOOL_RESPONSE_ID",
                        "Tool response ID must be a non-empty string.",
                        f"{path}.tool_call_id",
                        index,
                    )
                )
                continue
            assert isinstance(call_id, str)
            if call_id in pending:
                pending.pop(call_id)
                resolved.add(call_id)
            elif call_id in group or call_id in resolved:
                previous = group.get(call_id, all_calls[call_id])
                findings.append(
                    Finding(
                        "DUPLICATE_TOOL_RESPONSE",
                        "A response has already been received for this tool call ID.",
                        f"{path}.tool_call_id",
                        index,
                        call_id,
                        previous.message_index,
                    )
                )
            else:
                previous = all_calls.get(call_id)
                findings.append(
                    Finding(
                        "ORPHAN_TOOL_RESPONSE",
                        "Tool response does not match an unresolved call in the current group.",
                        f"{path}.tool_call_id",
                        index,
                        call_id,
                        previous.message_index if previous else None,
                    )
                )
            continue

        if role not in ("user", "system", "developer"):
            findings.append(
                Finding(
                    "UNSUPPORTED_ROLE",
                    "Expected role user, system, developer, assistant, or tool.",
                    f"{path}.role",
                    index,
                )
            )

    pending_count = len(pending)
    if not allow_pending:
        close_group(None)

    return ValidationReport(
        message_count=len(messages),
        tool_call_count=call_count,
        tool_response_count=response_count,
        pending_call_count=pending_count,
        findings=tuple(findings),
    )
