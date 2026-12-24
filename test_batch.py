import os
import base64
from batch_input import accept
import unittest
from io import BytesIO
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest
from catalog import document

HOURS = "Трудозатраты (в часах)"


def load(folder=True, dates=("2024-11-12 15:00","2026-07-24 00:00"), count=2):
    app = AppTest.from_file("app.py",default_timeout=45).run()
    assert app.radio[0].value == "Несколько инициатив"
    app.radio[1].set_value("Папка" if folder else "Отдельные файлы").run()
    buf = BytesIO()
    rows = pd.DataFrame({"Key":["INITIATIVE-2832","INITIATIVE-6004"],"Summary":["Первая","Вторая"],
                  HOURS:[159,13],"Lead time":[136,59],
                  "Дата взятия в работу":dates if dates is not None else [None,None]})
    if dates is None:
        del rows["Дата взятия в работу"]
    rows.to_excel(
                      buf,engine="openpyxl",index=False)
    state = {}
    accept(state, dict(kind="reset", token="test"))
    accept(state, dict(kind="book", token="test", offset=0, last=True,
                       name="Инициативы.xlsx", body=base64.b64encode(buf.getvalue())))
    items = [(("Папка/" if folder else "")+k+".docx",base64.b64encode(document(k)))
             for k in ("INITIATIVE-6004","INITIATIVE-2832")]
    accept(state, dict(kind="docs", token="test", items=items[:count], offset=0, last=True))
    app.session_state["batch_upload"]=state
    return app.run()


class BatchTest(unittest.TestCase):
    def test_folder_transport(self):
        state={}
        accept(state, dict(kind="reset",token="new"))
        with self.assertRaises(ValueError):
            accept(state, dict(kind="docs",token="old"))
        msg=dict(kind="book",token="new",offset=0,last=False,body="S2V5")
        accept(state,msg)
        with self.assertRaises(ValueError):
            accept(state,msg)
        accept(state,dict(msg,offset=3,last=True,name="выгрузка.csv",
                          body=base64.b64encode(b",Summary\n2832,Test\n")))
        self.assertEqual(state["keys"],["INITIATIVE-2832"])
        self.assertFalse(state.get("done"))

    def test_forecast_table(self):
        for folder in (True,False):
            app = load(folder)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["batch_input_mode"],"Папка" if folder else "Отдельные файлы")
            self.assertFalse(app.dataframe)
            self.assertNotIn("Показатель", [w.label for w in app.radio])
            with patch("pipeline.web_prediction", side_effect=[59.87,44.48]) as run:
                app.button[0].click().run()
                self.assertEqual(run.call_count,2)
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe),1)
            df = app.dataframe[0].value
            self.assertEqual(df.shape,(2,3))
            self.assertEqual(df.iloc[:,1].tolist(),[59.87,44.48])
            self.assertTrue(df.iloc[0,0].startswith("INITIATIVE-2832"))

    def test_independent_results(self):
        app = load()
        with patch("pipeline.web_prediction",side_effect=[ValueError(),44.48]) as run:
            with self.assertLogs("root",level="ERROR"):
                app.button[0].click().run()
            self.assertEqual(run.call_count,2)
            card = run.call_args_list[0].args[1]
            self.assertEqual(card["n_initiatives_window"],26)
            self.assertFalse({"target",HOURS} & card.keys())
            self.assertEqual(app.dataframe[0].value.iloc[1,1],44.48)
            self.assertTrue(pd.isna(app.dataframe[0].value.iloc[0,1]))
            app.session_state["batch_upload"]={}
            app.run()
            self.assertFalse(app.dataframe)

    def test_matching_errors(self):
        from batch import match
        files = []
        for name in ["a.docx","b.docx","INITIATIVE-2832.docx","bad.docx"]:
            f = BytesIO(document("INITIATIVE-6004") if name!="bad.docx" else b"bad")
            f.name = name
            files.append(f)
        keys = ["INITIATIVE-6004","INITIATIVE-2832","INITIATIVE-123"]
        indexes, rows, skipped = match(files,pd.DataFrame(index=keys),keys)
        self.assertFalse(indexes)
        self.assertFalse(rows)
        self.assertEqual([k for k,_ in skipped],keys)

    def test_register_drives_selection(self):
        from intake import read_history
        from batch import match
        buf = BytesIO()
        buf.name = "test.xlsx"
        with pd.ExcelWriter(buf,engine="openpyxl") as writer:
            pd.DataFrame({"Key":["INITIATIVE-2832","INITIATIVE-6004","INITIATIVE-6205"],
                          "Summary":["A","B","C"]}).to_excel(writer,sheet_name="Детализация",index=False)
            pd.DataFrame({"Key":["6004","77777","2832"]}).to_excel(writer,sheet_name="Инициативы 2026",index=False)
        sheet, keys = read_history(buf,with_targets=True)
        files = []
        for key in ["2832","6205","6004"]:
            f = BytesIO(document("INITIATIVE-"+key))
            f.name = key+".docx"
            files.append(f)
        files[1].close()
        indexes, items, skipped = match(files,sheet,keys)
        self.assertEqual(indexes,[2,0])
        self.assertEqual([k for k,_,_ in items],["INITIATIVE-6004","INITIATIVE-2832"])
        self.assertEqual(skipped,[("INITIATIVE-77777","Документ не найден")])

    @unittest.skipUnless(os.getenv("RUN_MODEL_TEST"),"Требуется ruBERT")
    def test_batch_model(self):
        app = load()
        app.button[0].click().run(timeout=420)
        self.assertFalse(app.exception)
        self.assertEqual(app.dataframe[0].value.iloc[:,1].count(),2)

    def test_partial_dates(self):
        from datetime import date
        app = load(dates=["2024-11-12 15:00",None])
        self.assertEqual(len(app.date_input),1)
        self.assertTrue(app.button[0].disabled)
        app.date_input[0].set_value(date(2026,7,23)).run()
        with patch("pipeline.web_prediction",return_value=13) as run:
            app.button[0].click().run()
            self.assertEqual([x.args[1]["_date_taken"] for x in run.call_args_list],
                             ["2024-11-12","2026-07-23"])
            app.date_input[0].set_value(date(2026,7,24)).run()
            self.assertFalse(app.dataframe)

    def test_missing_column(self):
        from datetime import date
        app = load(dates=None)
        self.assertTrue(app.button[0].disabled)
        app.date_input[0].set_value(date(2026,7,22)).run()
        with patch("pipeline.web_prediction",return_value=13) as run:
            app.button[0].click().run()
            self.assertEqual([x.args[1]["_date_taken"] for x in run.call_args_list],
                             ["2026-07-22","2026-07-22"])
            app.multiselect[0].select("INITIATIVE-2832").run()
            self.assertTrue(app.button[0].disabled)
            app.date_input[1].set_value(date(2026,7,25)).run()
            app.button[0].click().run()
            self.assertEqual([x.args[1]["_date_taken"] for x in run.call_args_list[-2:]],
                             ["2026-07-25","2026-07-22"])

    def test_folder_list_before_excel(self):
        app = AppTest.from_file("app.py",default_timeout=45).run()
        self.assertEqual(app.radio[0].value,"Несколько инициатив")
        self.assertEqual(app.session_state["batch_input_mode"],"Из проекта")
        self.assertFalse(app.exception)
        self.assertFalse(app.dataframe)
        self.assertFalse(app.button)

    def test_only_excel(self):
        from datetime import date
        app = load(dates=None, count=0)
        self.assertTrue(app.button[0].disabled)
        app.date_input[0].set_value(date(2024,11,12)).run()
        with patch("pipeline.predict",return_value=[20.12]) as model, patch("pipeline.web_prediction") as doc:
            app.button[0].click().run()
            self.assertFalse(app.exception)
            doc.assert_not_called()
            self.assertEqual(model.call_count,2)
            row = model.call_args.args[0].iloc[0]
            self.assertEqual([row.month,row.quarter,row.doc_n_words,row.doc_n_sections_filled,
                              row.doc_n_reqs,row.doc_n_risks,row.doc_n_systems_mentioned,
                              row.doc_req_avg_len,row.bert_score], [11,4,258,3,1,0,1,98.5,0.5])
            self.assertFalse({"target","Lead time",HOURS} & set(row.index))
            self.assertEqual(app.dataframe[0].value.iloc[:,1].tolist(),[20.12,20.12])

    def test_mixed_order(self):
        app = load(count=1)
        with patch("pipeline.predict",return_value=[10.5]), patch("pipeline.web_prediction",return_value=59.87):
            app.button[0].click().run()
        self.assertFalse(app.exception)
        df = app.dataframe[0].value
        self.assertEqual(df.iloc[:,1].tolist(),[10.5,59.87])
        self.assertEqual(df.iloc[:,2].tolist(),["Выгрузка + медианы","Выгрузка + DOCX"])
        self.assertTrue(df.iloc[0,0].startswith("INITIATIVE-2832"))

    def test_bad_doc_is_not_absent(self):
        from batch import plan
        from catalog import load_catalog
        base = load_catalog()
        f = BytesIO(b"bad")
        f.name = "INITIATIVE-6004.docx"
        keys = ["INITIATIVE-6004","INITIATIVE-2832"]
        _, rows = plan([f],base.loc[keys],keys,base)
        self.assertIn("DOCX",rows[0][2])
        self.assertFalse(rows[1][2])

    def test_missing_history_separate(self):
        app = load(dates=["2030-05-01","2030-05-01"],count=0)
        with patch("pipeline.predict",return_value=[10.5]) as model:
            app.button[0].click().run()
            model.assert_not_called()
            app.checkbox[0].check().run()
            self.assertFalse(app.dataframe)
            app.button[0].click().run()
            self.assertEqual(model.call_count,2)
            self.assertEqual(model.call_args.args[0].iloc[0].n_initiatives_window,31)

    def test_csv_results(self):
        from batch import result_csv
        import csv
        data = pd.DataFrame({"Инициатива": ['INITIATIVE-1 · "А;Б"', "INITIATIVE-2"],
                             "Прогноз": pd.array([15.3,None],dtype="Float64"),
                             "Источник": ["Выгрузка + DOCX","Пропущено"]})
        raw = result_csv(data)
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(raw.decode("utf-8-sig").splitlines(), delimiter=";"))
        self.assertEqual(rows[0],list(data.columns))
        self.assertEqual(rows[1],['INITIATIVE-1 · "А;Б"',"15,30","Выгрузка + DOCX"])
        self.assertEqual(rows[2],["INITIATIVE-2","","Пропущено"])
