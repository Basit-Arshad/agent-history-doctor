# Design notes

## Problem

Static field validation on one message cannot tell whether a corresponding
tool result exists elsewhere in the chronological history. We check that
relationship without calling the model or interpreting the text.

## State model

The validator traverses the array exactly once (including each tool-call
entry). It keeps four collections:

- Current group: call ID to source message/path for the most recent assistant
  message declaring tool calls.
- Pending: the current group's calls not yet matched by a tool result.
- All calls: the first appearance of each call ID, for duplicate detection.
- Resolved: IDs with a previously matched result.

An assistant message opens a group. Tool messages consume matching IDs from
pending; order within the group is not important. Any non-tool message closes
the group: its remaining pending IDs are reported as missing responses.
The group is retained after its last result until a boundary so a repeated
result is diagnosed as a duplicate.

At end of input, pending IDs become errors unless the caller explicitly
requests intermediate-capture mode. A late result cannot erase an earlier
boundary violation.

## Complexity

For M messages and C tool-call entries, the expected run time is O(M + C)
using dictionary and set lookups (not including input JSON parsing/output
serialization). Peak state is O(C) plus the findings and parsed input. The
validator does not attempt to stream a very large JSON history.

## Deliberate boundaries

We check IDs and lifecycle structure, not every provider-specific role or
content rule, tool argument format, semantic correctness, or execution result.
Errors are not automatically patched. A valid-looking synthetic result could
hide a real execution failure.

The initial API supports the complete Chat Completions-style array only.
Provider adapters should normalize a supported input format explicitly, with
their own evidence and tests, rather than treating superficially similar
provider formats as interchangeable. Server-managed or partial histories can
lack the historical information needed for our checks.

## Report contract

JSON outputs have schema_version 1. Findings have stable codes and logical
paths that distinguish array-root and object-wrapped inputs. Related message
indices point to the first call for duplicate/late response errors, or the
boundary for missing responses. Null values mean not applicable.

CLI codes 0, 1, and 2 distinguish pass, validation failure, and input/argument
failure. Keeping this distinction is important in CI.

## Potential later changes

Only pursue these after a real use case proves the need:

- Stateless Responses API history adapter with explicit unsupported cases.
- Anthropic messages adapter.
- Diagnostics for partial capture streams, if structural guarantees exist.
- Optional JSONL batch input with per-record findings.

No provider SDK, web service, database or system-wide installation is required
for the core validator.
