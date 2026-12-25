import os
import unittest
from streamlit.testing.v1 import AppTest


class WebTest(unittest.TestCase):
    def test_empty_form(self):
        app = AppTest.from_file("app.py").run(timeout=30)
        app.radio[0].set_value("Новая инициатива").run()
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
        self.assertIn("74,69 ч", result)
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
        app.radio[0].set_value("Новая инициатива").run()
        app.date_input[0].set_value(date(2024,11,12)).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("По истории" in item.value for item in app.caption))
        self.assertEqual(len(app.multiselect), 2)
        self.assertEqual(len(app.selectbox), 4)
        app.date_input[0].set_value(date(2026,12,21)).run()
        self.assertIsNone(app.number_input[0].value)

    def test_csv(self):
        from io import BytesIO
        from catalog import lookup
        from intake import read_history as parse_history
        f = BytesIO(b"Key,_date_taken\nINITIATIVE-1,2026-01-03\nINITIATIVE-2,2026-01-04")
        f.name = "history.csv"
        self.assertEqual(len(parse_history(f)),2)
        self.assertEqual(lookup("https://jira.petrovich.tech/browse/INITIATIVE-2832"),"INITIATIVE-2832")

    def new_doc(self):
        from datetime import date
        from catalog import document
        app = AppTest.from_file("app.py").run(timeout=30)
        app.radio[0].set_value("Новая инициатива").run()
        app.date_input[0].set_value(date(2026, 12, 21)).run()
        app.file_uploader[0].upload("concept.docx", document("INITIATIVE-6004")).run()
        self.assertFalse(app.exception)
        self.assertIn("Расширение", app.text_input[-1].value)
        return app

    @unittest.skipUnless(os.getenv("RUN_MODEL_TEST"), "Требуется ruBERT")
    def test_minimal_real(self):
        app = self.new_doc()
        app.checkbox[0].check().run()
        app.button[0].click().run(timeout=240)
        self.assertFalse(app.exception)
        self.assertIn("Срок реализации, календарных дней", app.get("html")[-1].proto.body)
        self.assertIn("31 инициатива", app.caption[-1].value)

    def test_override(self):
        from unittest.mock import patch
        with patch("pipeline.web_prediction", return_value=42) as run:
            app = self.new_doc()
            app.text_input[-1].set_value("Новое название").run()
            app.number_input[0].set_value(17).run()
            next(w for w in app.multiselect if w.label == "Команды-исполнители").select("B2B").run()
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
            app.radio[0].set_value("Новая инициатива").run()
            app.file_uploader[0].upload("new.docx", buf.getvalue()).run()
            app.number_input[0].set_value(22).run()
            app.button[0].click().run()
            self.assertEqual(run.call_args.args[1]["Summary"], "unknown")

    def test_roma_6205(self):
        from intake import workload
        from catalog import load_catalog
        dates = load_catalog()["_date_taken"]
        key = "INITIATIVE-6205"
        self.assertEqual(workload(dates, dates.at[key], key), 26)

    def test_exact_window(self):
        import pandas as pd
        from intake import workload
        t = pd.Timestamp("2026-08-21 13:54")
        dates = pd.Series([t + pd.Timedelta(minutes=m) for m in (-43201,-43200,-1,0,0,1)],
                          index=list("abcdef"))
        self.assertEqual(workload(dates,t), 5)
        self.assertEqual(workload(dates,t,"d"), 4)
        self.assertEqual(workload(dates,t,"b"), 4)

    def test_confirmation(self):
        from unittest.mock import patch
        with patch("pipeline.web_prediction", return_value=42) as run:
            app = self.new_doc()
            app.button[0].click().run()
            run.assert_not_called()
            self.assertTrue(app.warning)
            app.checkbox[0].check().run()
            app.button[0].click().run()
            self.assertEqual(run.call_args.args[1]["n_initiatives_window"],31)

    def test_upload_choices(self):
        from catalog import document
        from datetime import date
        from unittest.mock import patch
        history=("Key,_date_taken,client,team_performer,target\n"
                 "INITIATIVE-1,2026-07-01 03:00,A,Team,50\n"
                 "INITIATIVE-6205,2026-08-21 13:54,Client B,NewTeam,999\n"
                 "INITIATIVE-2,2026-08-22 12:00,C,Team,1")
        with patch("pipeline.web_prediction",return_value=42) as run:
            app=AppTest.from_file("app.py").run(timeout=30)
            app.radio[0].set_value("Новая инициатива").run()
            app.date_input[0].set_value(date(2026,8,21)).run()
            app.file_uploader[0].upload("new.docx",document("INITIATIVE-6205")).run()
            app.file_uploader[1].upload("history.csv",history.encode()).run()
            self.assertFalse(app.exception)
            app.button[0].click().run()
            card=run.call_args.args[1]
            self.assertEqual(card["client"],"Client B")
            self.assertEqual(card["team_performer"],"NewTeam")
            self.assertEqual(card["n_initiatives_window"],26)
            self.assertNotIn("target",card)
            next(w for w in app.checkbox if "заказчик" in w.label).check().run()
            app.button[0].click().run()
            self.assertIn("Шевяков",run.call_args.args[1]["client"])

    def test_histories(self):
        import pandas as pd
        from intake import covers, combine_histories, workload
        from catalog import load_catalog
        base = load_catalog()
        dates = base["_date_taken"]
        moment = pd.Timestamp("2026-10-25 12:00")
        late = pd.Series(pd.to_datetime(["2026-10-12","2026-10-26"]))
        self.assertFalse(covers(dates, moment, late))
        bridge = pd.Series(pd.to_datetime(["2026-10-01","2026-10-15"]))
        self.assertTrue(covers(dates, moment, late, bridge))
        update = base.loc[["INITIATIVE-6205"]].copy()
        update["client"] = "Новый заказчик"
        update["_date_taken"] = moment
        merged = combine_histories(base,update)
        self.assertEqual(len(merged),len(base))
        self.assertEqual(merged.at["INITIATIVE-6205","client"],"Новый заказчик")
        self.assertEqual(workload(merged["_date_taken"],moment),workload(dates,moment)+1)

    def test_excel_and_extra(self):
        from io import BytesIO
        from catalog import document
        from datetime import date
        import pandas as pd
        buf = BytesIO()
        pd.DataFrame({"Key":["INITIATIVE-6205","INITIATIVE-9999"],
                      "issuetype":["Initiative","Sub-task"],
                      "Заказчик":["Из Excel","Другой"],
                      "Дата взятия в работу":[None,"2026-12-01"]}).to_excel(
                          buf, sheet_name="Детализация",index=False,engine="openpyxl")
        app=AppTest.from_file("app.py").run(timeout=30)
        app.radio[0].set_value("Новая инициатива").run()
        app.date_input[0].set_value(date(2026,12,21)).run()
        app.file_uploader[0].upload("new.docx",document("INITIATIVE-6205")).run()
        app.file_uploader[1].upload("data.xlsx",buf.getvalue()).run()
        self.assertFalse(app.exception)
        self.assertEqual(next(w for w in app.selectbox if w.label=="Заказчик").value,"Из Excel")
        self.assertTrue(app.info)
        history=b"Key,_date_taken\n11,2026-11-18\n12,2026-12-04\n13,2026-12-22"
        app.file_uploader[2].upload("extra.csv",history).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("По истории · 2 " in w.value for w in app.caption))
        self.assertEqual(next(w for w in app.selectbox if w.label=="Заказчик").value,"Из Excel")

    def test_numbers_export(self):
        import pandas as pd
        from io import BytesIO
        from intake import read_history
        buf = BytesIO()
        buf.name = "test.xlsx"
        with pd.ExcelWriter(buf,engine="openpyxl") as writer:
            pd.DataFrame({"Info":["Numbers"]}).to_excel(writer,sheet_name="Обзор экспорта",index=False)
            pd.DataFrame({"Key":["INITIATIVE-4619","INITIATIVE-1"],
                          "Заказчик":["Из реестра","Новый"]}).to_excel(
                              writer,sheet_name="инициативы 2024-2026",index=False)
            pd.DataFrame({"Key":["INITIATIVE-1","DEV-4619"],"issuetype":["Initiative","Story"],
                          "Заказчик":["Старый","Другой"],"Дата взятия в работу":["2026-03-01","2026-03-02"]}).to_excel(
                              writer,sheet_name="детализация",index=False)
        rows = read_history(buf)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows.at["INITIATIVE-4619","client"],"Из реестра")
        self.assertTrue(pd.isna(rows.at["INITIATIVE-4619","_date_taken"]))
        self.assertEqual(rows.at["INITIATIVE-1","client"],"Новый")
        self.assertEqual(rows.at["INITIATIVE-1","_date_taken"],pd.Timestamp("2026-03-01"))
