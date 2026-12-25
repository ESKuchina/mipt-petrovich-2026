import unittest
from unittest.mock import patch
import pandas as pd
import effort
from catalog import document,existing,load_catalog
from streamlit.testing.v1 import AppTest
from test_batch import load

class Both(unittest.TestCase):
    def test_hours(self):
        card=existing(load_catalog(),'INITIATIVE-6004')
        a=effort.estimate(card)
        b=effort.estimate(card,document('INITIATIVE-6004'))
        self.assertGreater(a,0)
        self.assertEqual(b,74.69)
        self.assertEqual(a,effort.estimate(dict(card,target=9999,**{'Трудозатраты (в часах)':10})))

    def test_export(self):
        from batch import result_csv,excel_text
        app=load(count=1)
        with patch("pipeline.predict",return_value=[38.1]),patch("pipeline.web_prediction",return_value=59.87):
            app.button[0].click().run()
        frame=app.dataframe[0].value
        self.assertEqual(frame[effort.COLUMN].count(),2)
        self.assertEqual(frame.iloc[:,1].tolist(),[38.1,59.87])
        for data,sep in [(result_csv(frame).decode('utf-8-sig'),';'),(excel_text(frame),'\t')]:
            self.assertEqual(data.splitlines()[0].split(sep)[2],effort.COLUMN)
            self.assertIn(f"{frame.iloc[0,2]:.2f}".replace(".",","),data.splitlines()[1])
    def test_no_hours(self):
        app=load()
        with patch('effort.estimate',side_effect=ValueError),patch("pipeline.web_prediction",return_value=5),self.assertLogs(level='ERROR'):
            app.button[0].click().run()
        df=app.dataframe[0].value
        self.assertEqual(df.iloc[:,1].count(),2)
        self.assertEqual(df[effort.COLUMN].count(),0)
    def test_demo(self):
        app=AppTest.from_file('app.py',default_timeout=45).run()
        app.radio[0].set_value('Демонстрационный пример').run()
        with patch("pipeline.web_prediction",return_value=59.87):
            app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Прогноз трудозатрат" in x.proto.body and " ч</strong>" in x.proto.body for x in app.get("html")))
