import copy
import json
import unittest
from pathlib import Path

from agent_history_doctor import InputFormatError, validate_history

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def user(content="demo"):
    return {"role": "user", "content": content}


def assistant_calls(*ids):
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": "demo", "arguments": "{}"},
            }
            for call_id in ids
        ],
    }


def tool(call_id, content="demo result"):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def codes(report):
    return [finding.code for finding in report.findings]


class ValidateHistoryTests(unittest.TestCase):
    def test_plain_conversation(self):
        report = validate_history(
            [
                {"role": "developer", "content": "Use tools when needed"},
                user(),
                {"role": "assistant", "content": "Done."},
            ]
        )
        self.assertTrue(report.ok)
        self.assertEqual(report.message_count, 3)
        self.assertEqual(report.tool_call_count, 0)

    def test_parallel_results_may_be_out_of_order(self):
        report = validate_history(
            {
                "messages": [
                    user(),
                    assistant_calls("a", "b"),
                    tool("b"),
                    tool("a"),
                    {"role": "assistant", "content": "Done."},
                ]
            }
        )
        self.assertTrue(report.ok)
        self.assertEqual(report.tool_call_count, 2)
        self.assertEqual(report.tool_response_count, 2)
        self.assertEqual(report.pending_call_count, 0)

    def test_sequential_groups(self):
        messages = [
            user(),
            assistant_calls("a"),
            tool("a"),
            assistant_calls("b"),
            tool("b"),
            user(),
        ]
        self.assertTrue(validate_history(messages).ok)

    def test_tool_response_at_end_is_complete(self):
        self.assertTrue(validate_history([user(), assistant_calls("a"), tool("a")]).ok)

    def test_assistant_null_and_empty_calls_are_allowed(self):
        messages = [
            user(),
            {"role": "assistant", "tool_calls": None},
            user(),
            {"role": "assistant", "tool_calls": []},
        ]
        self.assertTrue(validate_history(messages).ok)

    def test_missing_response_at_end(self):
        report = validate_history([user(), assistant_calls("a")])
        self.assertFalse(report.ok)
        self.assertEqual(codes(report), ["MISSING_TOOL_RESPONSE"])
        self.assertEqual(report.pending_call_count, 1)
        self.assertEqual(report.findings[0].path, "$[1].tool_calls[0]")
        self.assertEqual(report.findings[0].call_id, "a")

    def test_missing_response_before_next_message(self):
        report = validate_history(
            {"messages": [user(), assistant_calls("a", "b"), tool("a"), user()]}
        )
        self.assertEqual(codes(report), ["MISSING_TOOL_RESPONSE"])
        finding = report.findings[0]
        self.assertEqual(finding.path, "$.messages[1].tool_calls[1]")
        self.assertEqual(finding.call_id, "b")
        self.assertEqual(finding.related_message_index, 3)
        self.assertEqual(report.pending_call_count, 0)

    def test_pending_capture_allows_only_final_group(self):
        report = validate_history([user(), assistant_calls("a", "b"), tool("a")],
                                  allow_pending=True)
        self.assertTrue(report.ok)
        self.assertEqual(report.pending_call_count, 1)

    def test_pending_capture_does_not_hide_earlier_missing_response(self):
        report = validate_history(
            [user(), assistant_calls("a"), user(), assistant_calls("b")],
            allow_pending=True,
        )
        self.assertEqual(codes(report), ["MISSING_TOOL_RESPONSE"])
        self.assertEqual(report.findings[0].call_id, "a")
        self.assertEqual(report.pending_call_count, 1)

    def test_tool_result_without_call(self):
        report = validate_history([user(), tool("orphan")])
        self.assertEqual(codes(report), ["ORPHAN_TOOL_RESPONSE"])
        self.assertEqual(report.findings[0].message_index, 1)

    def test_late_result_is_orphan_not_a_repair(self):
        report = validate_history([user(), assistant_calls("a"), user(), tool("a")])
        self.assertEqual(codes(report), ["MISSING_TOOL_RESPONSE", "ORPHAN_TOOL_RESPONSE"])
        self.assertEqual(report.findings[1].related_message_index, 1)

    def test_unknown_result_does_not_clear_pending_call(self):
        report = validate_history([user(), assistant_calls("a"), tool("b")])
        self.assertEqual(codes(report), ["ORPHAN_TOOL_RESPONSE", "MISSING_TOOL_RESPONSE"])

    def test_duplicate_tool_response(self):
        report = validate_history([assistant_calls("a"), tool("a"), tool("a")])
        self.assertEqual(codes(report), ["DUPLICATE_TOOL_RESPONSE"])
        self.assertEqual(report.findings[0].call_id, "a")

    def test_duplicate_response_after_group_is_invalid(self):
        report = validate_history([assistant_calls("a"), tool("a"), user(), tool("a")])
        self.assertEqual(codes(report), ["DUPLICATE_TOOL_RESPONSE"])

    def test_duplicate_tool_call_id_in_group(self):
        report = validate_history([assistant_calls("a", "a"), tool("a")])
        self.assertEqual(codes(report), ["DUPLICATE_TOOL_CALL_ID"])
        self.assertEqual(report.tool_call_count, 2)

    def test_duplicate_tool_call_id_across_groups(self):
        report = validate_history(
            [assistant_calls("a"), tool("a"), assistant_calls("a"), tool("a")]
        )
        self.assertEqual(codes(report), ["DUPLICATE_TOOL_CALL_ID"])
        self.assertEqual(report.findings[0].related_message_index, 0)

    def test_bad_message_shape(self):
        report = validate_history([user(), "not a message"])
        self.assertEqual(codes(report), ["INVALID_MESSAGE"])

    def test_unsupported_roles(self):
        for role in (None, "function", 99, {"nested": "role"}):
            with self.subTest(role=role):
                report = validate_history([{"role": role}])
                self.assertEqual(codes(report), ["UNSUPPORTED_ROLE"])

    def test_unexpected_tool_calls_on_user(self):
        report = validate_history([{"role": "user", "tool_calls": []}])
        self.assertEqual(codes(report), ["UNEXPECTED_TOOL_CALLS"])

    def test_unexpected_tool_calls_on_tool_response(self):
        invalid = tool("a")
        invalid["tool_calls"] = []
        report = validate_history([assistant_calls("a"), invalid])
        self.assertEqual(codes(report), ["UNEXPECTED_TOOL_CALLS"])
        self.assertEqual(report.pending_call_count, 0)

    def test_invalid_tool_calls_shape(self):
        report = validate_history([{"role": "assistant", "tool_calls": {}}])
        self.assertEqual(codes(report), ["INVALID_TOOL_CALLS"])

    def test_invalid_tool_call_entry(self):
        report = validate_history([{"role": "assistant", "tool_calls": [1]}])
        self.assertEqual(codes(report), ["INVALID_TOOL_CALL"])

    def test_missing_or_invalid_call_id(self):
        for call in ({}, {"id": None}, {"id": ""}, {"id": " "}, {"id": 123}):
            with self.subTest(call=call):
                report = validate_history([{"role": "assistant", "tool_calls": [call]}])
                self.assertEqual(codes(report), ["INVALID_TOOL_CALL_ID"])

    def test_invalid_tool_response_id(self):
        for response in ({"role": "tool"}, tool(""), tool(None), tool(123)):
            with self.subTest(response=response):
                report = validate_history([response])
                self.assertEqual(codes(report), ["INVALID_TOOL_RESPONSE_ID"])

    def test_invalid_outer_payload(self):
        for payload in ({}, {"messages": {}}, "not a list", None, 1):
            with self.subTest(payload=payload):
                with self.assertRaises(InputFormatError):
                    validate_history(payload)

    def test_empty_history(self):
        self.assertEqual(codes(validate_history([])), ["EMPTY_HISTORY"])

    def test_json_report_omits_message_contents(self):
        payload = [user("sensitive content"), assistant_calls("a"), tool("orphan", "secret")]
        report = validate_history(payload)
        data = report.to_dict()
        encoded = json.dumps(data)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["error_count"], 2)
        self.assertNotIn("sensitive content", encoded)
        self.assertNotIn("secret", encoded)

    def test_input_not_mutated_and_output_is_deterministic(self):
        payload = [user(), assistant_calls("a", "b"), tool("b"), user()]
        original = copy.deepcopy(payload)
        self.assertEqual(validate_history(payload), validate_history(payload))
        self.assertEqual(payload, original)

    def test_examples(self):
        valid = json.loads((EXAMPLES / "valid.json").read_text(encoding="utf-8"))
        broken = json.loads((EXAMPLES / "broken.json").read_text(encoding="utf-8"))
        self.assertTrue(validate_history(valid).ok)
        self.assertEqual(codes(validate_history(broken)),
                         ["ORPHAN_TOOL_RESPONSE", "MISSING_TOOL_RESPONSE"])


if __name__ == "__main__":
    unittest.main()
