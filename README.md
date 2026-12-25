# Agent History Doctor

An offline Python CLI and library that finds broken tool-call sequences in
AI agent conversation histories before they are sent to a model.

Tool-based agents build up a sequence of assistant tool calls and matching tool
responses. A cancelled task, broken adapter, or history-trimming operation can
leave a missing or orphaned result. Checking individual JSON objects is not
enough to detect these relationship errors.

Agent History Doctor validates an entire, chronological history. It does not
run an agent, execute a tool, contact a provider, or automatically repair data.

## Quick start

Requirements: Python 3.10+ and pip. No runtime dependencies, API keys, server,
or network access are needed once installed.

From the project directory:

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

python -m pip install .
agent-history-doctor check examples/valid.json
agent-history-doctor check examples/broken.json
```

The example conversations are synthetic, with no private data or credentials.
The broken example deliberately contains two lifecycle violations. It exits
with code 1 and produces the following report:

```text
FAIL: invalid history.
  ERROR [ORPHAN_TOOL_RESPONSE] $.messages[3].tool_call_id
    Tool response does not match an unresolved call in the current group.
    Call ID: "call_unknown"
  ERROR [MISSING_TOOL_RESPONSE] $.messages[1].tool_calls[1]
    Tool call has no matching response before the next non-tool message.
    Call ID: "call_02"
    Related message: 4
Summary: messages=5 calls=2 responses=2 pending_at_end=0 errors=2
```

The source distribution includes the examples and tests. Installation does
not publish anything or install a provider SDK.

### Other usage

```bash
# Machine-readable report for CI:
agent-history-doctor check examples/broken.json --format json

# Inspect an incomplete capture whose last group is still in progress:
agent-history-doctor check examples/pending.json --allow-pending

# Equivalent module invocation:
python -m agent_history_doctor check examples/valid.json

# Read standard input (bash):
cat examples/valid.json | agent-history-doctor check -
```

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | All supported checks passed |
| 1 | One or more validation findings |
| 2 | Input/argument error (e.g. unreadable file, malformed JSON, wrong outer shape) |

Text input errors go to stderr; JSON output mode produces a JSON input-error
object for readable CLI-level input errors. Argument parsing errors are
handled by argparse on stderr.

## Supported input

v0.1 accepts saved, complete Chat Completions-style message histories, either a
root array or an object containing a `messages` array. The outer object may
have other fields; they are ignored.

```json
[
  {
    "role": "assistant",
    "tool_calls": [
      {
        "id": "call_01",
        "type": "function",
        "function": {"name": "get_demo_order", "arguments": "{\"id\":101}"}
      }
    ]
  },
  {
    "role": "tool",
    "tool_call_id": "call_01",
    "content": "{\"status\":\"shipped\"}"
  }
]
```

Tool responses can arrive in any order within a parallel call group. Each
assistant tool call must have exactly one corresponding response before the
next non-tool message. Duplicate call IDs anywhere in the history are flagged.
The default mode validates a complete history, so a final unresolved call is
an error. Use `--allow-pending` only for intermediate captures: it permits
unresolved calls at the end but does not ignore earlier violations.

A report uses zero-based message indices and paths. Counts include malformed
entries encountered in tool-call arrays and messages marked with tool role,
so these are entry counts, not counts of exclusively valid calls.

## Validation rules

| Code | Meaning |
| --- | --- |
| EMPTY_HISTORY | No messages supplied |
| INVALID_MESSAGE | Message is not an object |
| UNSUPPORTED_ROLE | Missing or unsupported role |
| UNEXPECTED_TOOL_CALLS | A non-assistant message contains tool_calls |
| INVALID_TOOL_CALLS | Assistant tool_calls is not an array or null |
| INVALID_TOOL_CALL | A tool-call entry is not an object |
| INVALID_TOOL_CALL_ID | Call ID is not a nonempty string |
| INVALID_TOOL_RESPONSE_ID | Response ID is not a nonempty string |
| DUPLICATE_TOOL_CALL_ID | Call ID has appeared previously |
| DUPLICATE_TOOL_RESPONSE | A result has already matched that call ID |
| ORPHAN_TOOL_RESPONSE | Result does not match a pending call in the current group |
| MISSING_TOOL_RESPONSE | Call has no result before a group boundary or history end |

Outputs are deterministic in input traversal order. Each finding provides the
message index (when applicable), a logical path, an explanation and, when
available, the call ID and related message index.

## Python API

```python
from agent_history_doctor import validate_history

history = [
    {"role": "assistant", "tool_calls": [{"id": "call_01"}]},
    {"role": "tool", "tool_call_id": "call_01", "content": "Done"},
]

report = validate_history(history)
if not report.ok:
    for finding in report.findings:
        print(finding.code, finding.path)
print(report.to_dict())
```

`validate_history` returns an immutable `ValidationReport`.
It raises `InputFormatError` for an invalid outer payload. Input is never
mutated. `report.to_dict()` has a versioned machine-readable schema.

The implementation uses a single pass over messages and tool calls, tracking
the current group, outstanding calls, previously seen IDs and matched results.
See [DESIGN.md](DESIGN.md) for the state machine and trade-offs.

## Scope and limitations

- This is a **lifecycle linter**, not a full OpenAI API schema validator.
  Passing all checks is not a guarantee that a provider accepts the request.
- It does not parse tool arguments, validate tool schemas or inspect content.
- This version handles one saved message array, not streaming deltas, partial
  history slices, JSONL, the Responses API, Anthropic content blocks, MCP wire
  traffic, or legacy function-role messages.
- It relies on call IDs being unique in a history; some applications with
  nonstandard reused IDs may need their own adapter.
- It is not a secret scanner or redactor. Findings include call IDs, so review
  reports before sharing. Do not commit captured production histories.
- No automatic repair: fabricating a response could misrepresent whether a
  tool actually ran.

## Development

### Web interface

To run the optional Streamlit interface locally, from the project directory:

```bash
python -m pip install -r requirements.txt
streamlit run streamlit_app.py
```

Choose a synthetic example, paste JSON, or upload a UTF-8 JSON file (up to
1 MB). Do not submit confidential conversations, personal data, or credentials:
the input is sent to the server, and downloaded reports can contain tool call IDs.
The app processes inputs in memory and does not intentionally save or log them.
Streamlit is an optional web dependency and is not required by the CLI or library.

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
```

The tests also run with the standard-library runner, without pytest:

```bash
python -m unittest discover -s tests -v
```

The project includes a GitHub Actions workflow for testing Python 3.10, 3.12
and 3.14. The workflow is inactive until the repository is actually published.

## Background and related tools

- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
  documents linking tool results to calls.
- [LangChain LiteLLM issue #392](https://github.com/langchain-ai/langchain-litellm/issues/392)
  and [DeepAgents issue #270](https://github.com/langchain-ai/deepagents/issues/270)
  describe the kinds of history integrity failures motivating this project.
- [Tool Call Audit](https://github.com/thisbejim/tool-call-audit) audits captured
  tool calls against JSON schemas. This project instead checks relationships
  across an entire message history.

These are independent references, not partnerships or compatibility claims.
All included code and examples are independently written for this project.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, testing and possible
contribution areas. This is an initial, experimental release.

## License

MIT. See [LICENSE](LICENSE).
