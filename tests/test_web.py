"""Exercise the optional Streamlit interface when its dependency is installed."""

import importlib.util
import unittest
from pathlib import Path

HAS_STREAMLIT = importlib.util.find_spec("streamlit") is not None
APP = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")


@unittest.skipUnless(HAS_STREAMLIT, "Streamlit is an optional dependency")
class WebTests(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.app = AppTest.from_file(APP).run()

    def test_valid_and_broken_examples(self):
        self.app.button[0].click().run()
        self.assertTrue(self.app.success)
        self.assertEqual([m.value for m in self.app.metric], ["5", "2", "2", "0"])
        self.app.radio[0].set_value("Broken example").run()
        self.app.button[0].click().run()
        self.assertTrue(self.app.error)
        self.assertEqual(self.app.metric[3].value, "2")
        self.assertTrue(any("ORPHAN_TOOL_RESPONSE" in m.value for m in self.app.markdown))

    def test_invalid_and_oversized_input(self):
        self.app.radio[0].set_value("Paste JSON").run()
        for value in ("{", "42", "NaN", " " * 1_000_001 + "[]"):
            self.app.text_area[0].set_value(value).run()
            self.app.button[0].click().run()
            self.assertTrue(self.app.error, value[:20])

    def test_manual_valid_input_and_download(self):
        self.app.radio[0].set_value("Paste JSON").run()
        self.app.text_area[0].set_value('[{"role":"user","content":"hi"}]').run()
        self.app.button[0].click().run()
        self.assertTrue(self.app.success)
        self.assertEqual(len(self.app.get("download_button")), 1)
        self.assertFalse(self.app.exception)
