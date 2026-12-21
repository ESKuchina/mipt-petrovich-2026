"""Подключение исходных DOCX из архива участника команды."""
import argparse
from zipfile import ZipFile
from pathlib import Path
import re
from catalog import ROOT, load_catalog


def install(path):
    ids = set(load_catalog().index)
    dest = ROOT / "data/concepts"
    dest.mkdir(parents=True, exist_ok=True)
    found = set()
    with ZipFile(path) as archive:
        for item in archive.infolist():
            name = Path(item.filename).name
            if name.startswith((".", "~")) or not name.lower().endswith(".docx"):
                continue
            match = re.search(r"INITIATIVE-\d+", name, re.I)
            if not match or match[0].upper() not in ids:
                continue
            key = match[0].upper()
            if key in found or item.file_size > 15 * 1024**2:
                raise ValueError(f"Дубликат или слишком большой файл {key}")
            found.add(key)
            target = dest / (key + ".docx")
            if not (ROOT / "examples" / target.name).exists() and not target.exists():
                target.write_bytes(archive.read(item))
    print("Найдено концепций", len(found))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    install(parser.parse_args().archive)
