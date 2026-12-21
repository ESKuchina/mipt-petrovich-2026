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
        self.assertTrue(any("По истории" in item.value for item in app.caption))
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

    def new_doc(self):
        from datetime import date
        from catalog import document
        app = AppTest.from_file("app.py").run(timeout=30)
        app.date_input[0].set_value(date(2026, 12, 21)).run()
        app.file_uploader[0].upload("concept.docx", document("INITIATIVE-6004")).run()
        self.assertFalse(app.exception)
        self.assertIn("Расширение", app.text_input[0].value)
        return app

    @unittest.skipUnless(os.getenv("RUN_MODEL_TEST"), "Требуется ruBERT")
    def test_minimal_real(self):
        app = self.new_doc()
        app.button[0].click().run(timeout=240)
        self.assertFalse(app.exception)
        self.assertIn("календарного дня", app.get("html")[-1].proto.body)
        self.assertIn("31 инициатива", app.caption[-1].value)

    def test_override(self):
        from unittest.mock import patch
        with patch("pipeline.web_prediction", return_value=42) as run:
            app = self.new_doc()
            app.text_input[0].set_value("Новое название").run()
            app.number_input[0].set_value(17).run()
            app.multiselect[0].select("B2B").run()
            app.button[0].click().run()
            card = run.call_args.args[1]
            self.assertEqual(card["n_initiatives_window"], 17)
            self.assertEqual(card["Summary"], "Новое название")
            self.assertEqual(card["team_performer"], "B2B")
            self.assertEqual(card["client"], "unknown")

    def test_no_title(self):
        from io import BytesIO
        from docx import Document
        from unittest.mock import patch
        doc = Document()
        doc.add_paragraph("Описание бизнес-процесса")
        buf = BytesIO()
        doc.save(buf)
        with patch("pipeline.web_prediction", return_value=20) as run:
            app = AppTest.from_file("app.py").run(timeout=30)
            app.file_uploader[0].upload("new.docx", buf.getvalue()).run()
            app.button[0].click().run()
            self.assertEqual(run.call_args.args[1]["Summary"], "unknown")
