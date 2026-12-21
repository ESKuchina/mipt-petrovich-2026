import json
import unittest
from pipeline import ROOT, artifacts, prepare


class PipelineTest(unittest.TestCase):
    def test_card(self):
        artifacts()
        card = json.loads((ROOT / "example.json").read_text(encoding="utf8"))
        self.assertNotIn("target", card)
        with self.assertRaises(ValueError):
            prepare(ROOT / "examples/INITIATIVE-5446.docx", dict(card, n_initiatives_window=0))
