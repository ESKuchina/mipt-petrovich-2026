import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from local_concepts import load_selected


class LocalRead(unittest.TestCase):
    def test_only_matches(self):
        with TemporaryDirectory() as name:
            folder=Path(name).resolve()
            nested=folder/"Концепции"
            nested.mkdir()
            doc=nested/"INITIATIVE-42_текст.DOCX"
            doc.write_bytes(b"selected")
            for n in ("INITIATIVE-420.docx","~$42.docx","._42.docx","нет номера.docx"):
                (folder/n).write_bytes(b"skip")
            (folder/"42.docx").symlink_to(doc)
            opened=[]
            original=Path.open
            def record(f,*args):
                opened.append(f)
                return original(f,*args)
            with patch.object(Path,"open",record):
                files=load_selected(folder,["INITIATIVE-42"])
            self.assertEqual(opened,[doc])
            self.assertEqual(files[0].getvalue(),b"selected")

    def test_empty(self):
        with TemporaryDirectory() as name:
            folder=Path(name).resolve()
            (folder/"42.docx").touch()
            self.assertEqual(load_selected(folder,["INITIATIVE-42"])[0].read_error,"Файл пуст")

    def test_project_catalog(self):
        from local_concepts import project_docs
        with TemporaryDirectory() as name:
            folder=Path(name).resolve()
            extra=folder/'extra'
            extra.mkdir()
            (folder/'INITIATIVE-1.docx').write_bytes(b"first")
            (extra/'INITIATIVE-2.docx').write_bytes(b"second")
            with patch('local_concepts.project_folders',return_value=[extra]):
                self.assertEqual([d.getvalue() for d in project_docs(["INITIATIVE-2"])],[b"second"])
                self.assertEqual(project_docs(["INITIATIVE-1"]),[])
