import json
import unittest
from pipeline import ROOT, artifacts, prepare


class PipelineTest(unittest.TestCase):
    def test_card(self):
        artifacts()
        card = json.loads((ROOT / "example.json").read_text(encoding="utf8"))
        self.assertNotIn("target", card)
        with self.assertRaises(ValueError):
            prepare(ROOT / "data/concepts/INITIATIVE-5446.docx", dict(card, n_initiatives_window=0))

    def test_bundled_data(self):
        from catalog import CONCEPTS, DATA, document, load_catalog
        import pandas as pd
        df = load_catalog()
        self.assertTrue(df.index.is_unique)
        keys = {p.stem for p in CONCEPTS.glob("*.docx")}
        self.assertEqual(len(keys), 774)
        self.assertEqual(len(df), 934)
        self.assertTrue(keys.issubset(df.index))
        self.assertTrue(document("INITIATIVE-2832"))
        self.assertIsNone(document(next(iter(set(df.index) - keys))))
        check = pd.read_csv(DATA / "test_features.csv")
        self.assertEqual(set(check.Key), set(df.index[df.split == "test"]))
