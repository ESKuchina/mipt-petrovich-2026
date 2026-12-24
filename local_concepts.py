"""Веб-форма не принимает пути. Каталог задается при локальном запуске."""
import os
import re
from io import BytesIO
from pathlib import Path
from stat import S_ISREG

LIMIT = 15 * 1024**2


def local_folder():
    path = os.environ.get("PETROVICH_LOCAL_CONCEPTS")
    return Path(path) if path else None


def concept_paths(folder):
    def fail(error):
        raise error
    for parent, _, names in os.walk(folder, onerror=fail, followlinks=False):
        for name in sorted(names):
            if name.startswith(("~$", "._")) or not name.lower().endswith(".docx"):
                continue
            path = Path(parent) / name
            if not path.is_symlink() and path.is_file():
                yield path


def load_selected(folder, keys):
    wanted = set(keys)
    docs = []
    for path in concept_paths(folder):
        stem = path.stem.upper()
        ids = set(re.findall(r"(?<![A-Z0-9])INITIATIVE-\d+(?![A-Z0-9])", stem))
        if stem.isdecimal():
            ids.add("INITIATIVE-" + stem)
        if not ids.intersection(wanted):
            continue
        reason, content = "", b""
        try:
            if not path.resolve(strict=True).is_relative_to(folder):
                continue
            with path.open('rb') as stream:
                info = os.fstat(stream.fileno())
                if not S_ISREG(info.st_mode):
                    continue
                content = stream.read(LIMIT+1) if info.st_size<=LIMIT else b''
                if info.st_size>LIMIT or len(content)>LIMIT:
                    reason,content="Размер файла превышает 15 МБ",b""
                elif not content:
                    reason="Файл пуст"
        except PermissionError:
            reason="Нет доступа к файлу на диске"
        except OSError:
            reason="Не удалось открыть файл на диске"
        doc = BytesIO(content)
        doc.name = str(path.relative_to(folder))
        doc.read_error = reason
        docs.append(doc)
    return docs


def project_folders():
    from catalog import CONCEPTS, DATA
    extra = DATA / "extra_concepts"
    return [CONCEPTS, extra] if extra.is_dir() and not extra.is_symlink() else [CONCEPTS]


def project_docs(keys):
    return [doc for directory in project_folders() for doc in load_selected(directory, keys)]
