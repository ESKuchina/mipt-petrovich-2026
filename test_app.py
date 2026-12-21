import os
import unittest
from streamlit.testing.v1 import AppTest


class WebTest(unittest.TestCase):
    def test_empty_form(self):
        app = AppTest.from_file("app.py").run(timeout=30)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.warning)

    @unittest.skipUnless(os.getenv("RUN_MODEL_TEST"), "Требуется ruBERT")
    def test_real_case(self):
        app = AppTest.from_file("app.py").run(timeout=30)
        app.radio[0].set_value("Демонстрационный пример").run()
        self.assertFalse(app.metric)
        app.button[0].click().run(timeout=240)
        self.assertFalse(app.exception)
        result = app.get("html")[-1].proto.body
        self.assertIn("59,87", result)
        self.assertIn("22.09.2026", result)

    def test_repeat_demo(self):
        from unittest.mock import patch
        import streamlit as st
        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)
        with patch("pipeline.web_prediction", return_value=59.87) as run:
            app = AppTest.from_file("app.py").run(timeout=30)
            app.radio[0].set_value("Демонстрационный пример").run()
            for _ in range(2):
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertIn("59,87", app.get("html")[-1].proto.body)
            run.assert_called_once()

    def test_existing(self):
        app = AppTest.from_file("app.py").run(timeout=30)
        app.radio[0].set_value("Существующая инициатива").run()
        app.text_input[0].set_value("2832").run()
        self.assertFalse(app.exception)
        self.assertTrue(any("30 дней · 26" in s.value for s in app.markdown))
        app.text_input[0].set_value("9999999").run()
        self.assertTrue(app.warning)
        self.assertTrue(app.button[0].disabled)

    def test_auto_count(self):
        from datetime import date
        app = AppTest.from_file("app.py").run(timeout=30)
        app.date_input[0].set_value(date(2024,11,12)).run()
        self.assertFalse(app.exception)
        self.assertTrue(app.text_input[-1].disabled)
        self.assertEqual(len(app.multiselect), 2)
        self.assertEqual(len(app.selectbox), 4)
        app.date_input[0].set_value(date(2026,12,21)).run()
        self.assertIsNone(app.number_input[0].value)

    def test_csv(self):
        from io import BytesIO
        from catalog import parse_history, lookup
        f = BytesIO(b"Key,_date_taken\nINITIATIVE-1,2026-01-03\nINITIATIVE-2,2026-01-04")
        f.name = "history.csv"
        self.assertEqual(len(parse_history(f)),2)
        self.assertEqual(lookup("https://jira.petrovich.tech/browse/INITIATIVE-2832"),"INITIATIVE-2832")
