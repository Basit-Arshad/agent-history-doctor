"""Streamlit interface for checking synthetic conversation histories."""

import json
from pathlib import Path

import streamlit as st

from agent_history_doctor import validate_history

MAX_INPUT_BYTES = 1_000_000
EXAMPLES = Path(__file__).parent / "examples"


def reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


st.set_page_config(page_title="Agent History Doctor", page_icon="🩺", layout="centered")
st.title("🩺 Agent History Doctor")
st.write("Check AI conversation histories for missing, orphaned, or duplicate tool responses.")
st.warning(
    "Privacy: Do not upload or paste confidential conversations, credentials, or personal data. "
    "Inputs are sent to the server for processing. Reports may include tool call IDs."
)

source = st.radio(
    "Choose an input", ["Valid example", "Broken example", "Paste JSON", "Upload JSON"],
    horizontal=True,
)
raw = None
if source in ("Valid example", "Broken example"):
    example = "valid.json" if source == "Valid example" else "broken.json"
    raw = (EXAMPLES / example).read_text(encoding="utf-8")
    st.code(raw, language="json")
elif source == "Paste JSON":
    raw = st.text_area("Conversation JSON", height=250, placeholder='{"messages": [...]}')
else:
    upload = st.file_uploader("Choose a JSON file (maximum 1 MB)", type=["json"])
    if upload is not None:
        if upload.size > MAX_INPUT_BYTES:
            st.error("Input exceeds the 1 MB limit.")
        else:
            try:
                raw = upload.getvalue().decode("utf-8-sig")
            except UnicodeDecodeError:
                st.error("The file must be UTF-8 encoded JSON.")

if st.button("Validate Conversation", type="primary"):
    if not raw or not raw.strip():
        st.error("Provide a JSON conversation to validate.")
    elif len(raw.encode("utf-8")) > MAX_INPUT_BYTES:
        st.error("Input exceeds the 1 MB limit.")
    else:
        try:
            payload = json.loads(raw, parse_constant=reject_constant)
            report = validate_history(payload)
        except (ValueError, RecursionError):
            st.error(
                "Invalid input. Provide valid JSON containing an array of messages "
                "or an object with a messages array."
            )
        else:
            if report.ok:
                st.success("Validation passed: no lifecycle errors found.")
            else:
                st.error("Validation failed: lifecycle errors found.")
            columns = st.columns(4)
            for column, label, count in zip(
                columns,
                ("Messages", "Tool calls", "Responses", "Errors"),
                (report.message_count, report.tool_call_count, report.tool_response_count,
                 len(report.findings)),
            ):
                column.metric(label, count)
            if report.findings:
                st.subheader("Detailed errors")
                for finding in report.findings:
                    st.markdown(f"**{finding.code}**")
                    st.code(finding.path, language=None)
                    st.write(finding.message)
            st.download_button(
                "Download JSON report", json.dumps(report.to_dict(), indent=2),
                file_name="validation-report.json", mime="application/json",
            )
