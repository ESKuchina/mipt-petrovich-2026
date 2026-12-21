import re
from pathlib import Path
from typing import Iterable
import pandas as pd
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

# Переиспользование утилит из extract_features_from_folder
try:
    # импортирую, чтобы ключ INITIATIVE-XXXX извлекался одинаково в обоих скриптах
    from extract_features_from_folder import KEY_RE, _norm, _extract_key
except ImportError:
    # запасные определения на случай, когда модуль лежит не рядом
    KEY_RE = re.compile(r"(INITIATIVE-\d+)", re.I)     # ключ в имени файла

    def _norm(s: str) -> str:
        """
        Нижний регистр + схлопывание пробелов
        """
        return re.sub(r"\s+", " ", (s or "")).strip().lower()

    def _extract_key(path: Path):
        m = KEY_RE.search(path.stem)
        return m.group(1).upper() if m else None

# --- 2. Классификация заголовков ------------------------------------------
# Список кортежей (имя раздела, скомпилированный якорный регэксп).
# ПОРЯДОК КРИТИЧЕН: as_is/to_be проверяются раньше sec1, иначе заголовок
# «5.1.1 Как процесс выглядит сейчас» совпал бы с правилом раздела 1.
CLASSIFY = [
    # AS IS: "5.1.1 ..." | "Как процесс выглядит сейчас" | "AS IS" / "AS-IS"
    ("as_is", re.compile(r"^(5\.1\.1|как\s+процесс\s+выглядит\s+сейчас|as[\s_-]*is)", re.I)),
    # TO BE: "5.1.2 ..." | "Как должен выглядеть ..." | "TO BE" / "TO-BE"
    ("to_be", re.compile(r"^(5\.1\.2|как\s+должен\s+выглядеть|to[\s_-]*be)", re.I)),
    # Раздел 1: "Пункт 1." (шаблон Б) | "Текущая проблема" (подраздел 1.1)
    # | "Цели бизнеса" (подраздел 1.2) | "1. Проблемы" (номер + слово заголовка).
    ("sec1",  re.compile(
        r"^(пункт\s*1\b|текущая\s+проблема|цели\s+бизнеса"
        r"|1[\.\s]\s*проблемы)", re.I)),
    # Раздел требований: "Пункт 4." (шаблон Б) | ключевые слова заголовков
    # | "2. Пользовательские" (номер + слово заголовка).
    ("sec2",  re.compile(
        r"^(пункт\s*4|пользовательские\s+требования|бизнес[- ]?требования"
        r"|2[\.\s]\s*пользовательские)", re.I)),
    # Разделы 3-6: ТОЛЬКО по ключевым словам заголовков (не по цифре!) -
    # абзац "5. Приоритеты" внутри TO BE не должен гасить сбор.
    ("other", re.compile(
        r"^(пункт\s*[235-9]\b|участники|опциональные|какие\s+информационные|"
        r"список\s+информационных|модели\s+бизнес|бизнес\s*[-–]?\s*правила|"
        r"ограничения\s+проекта|риски)", re.I)),
]

# маркеры маркированных списков: строки оглавлений и перечисления
# (защита от оглавлений и перечислений)
BULLET_RE = re.compile(r"^[•·▪●◦\-–]\s*")


def classify(text: str) -> str | None:
    """
    Определяет, является ли абзац заголовком известного раздела.

    Аргумент: text - исходный текст абзаца.
    Возвращает: имя раздела ('as_is'/'to_be'/'sec1'/'sec2'/'other')
    или None, если абзац не заголовок.
    """
    # нижний регистр + схлопнутые пробелы
    t = _norm(text)
    # реальные заголовки: "* 1. Проблемы..." -> "1. ..."
    t = t.lstrip("*").strip()
    # пустой или буллет -> точно не заголовок
    if not t or BULLET_RE.match(t):
        return None
    # первый совпавший шаблон выигрывает
    for name, rx in CLASSIFY:
        # match: паттерн обязан совпасть с НАЧАЛА строки
        if rx.match(t):
            return name
    # обычный абзац-контент
    return None


def clean_100(text: str, max_words: int = 100) -> str:
    """
    Пост-обработка полей 1-2: удалить пунктуацию, взять 100 слов.
    """
    # всё, что не буква/цифра/_ -> пробел
    t = re.sub(r"[^\w\s]", " ", text)
    # первые 100 слов
    return " ".join(t.split()[:max_words])


def iter_blocks(doc):
    """
    Итератор по телу документа: абзацы И таблицы в реальном порядке.
    doc.paragraphs и doc.tables отдают их раздельно - контекст теряется.
    Поэтому проход напрямую по XML: <w:p> - абзац, <w:tbl> - таблица.
    """
    # прямой обход детей body
    for child in doc.element.body.iterchildren():
        # элемент-абзац
        if child.tag.endswith("}p"):
            yield Paragraph(child, doc)
        # элемент-таблица
        elif child.tag.endswith("}tbl"):
            yield Table(child, doc)


def table_column_text(table: Table, header_keyword: str) -> str:
    """
    Ищет в шапке таблицы колонку по ключевому слову и склеивает её строки.
    """
    # пустая таблица - выход
    if not table.rows:
        return ""
    # нормализованная шапка
    headers = [_norm(c.text) for c in table.rows[0].cells]
    # перебор ячеек шапки
    for i, h in enumerate(headers):
        # найдена колонка, например, "описание требования"
        if header_keyword in h:
            # склейка строк колонки через пробел
            return " ".join(
                _norm(row.cells[i].text)
                # [1:] - пропуск строки шапки
                for row in table.rows[1:]
                # отбрасываю пустые ячейки
                if _norm(row.cells[i].text)
            )
    # колонка не найдена
    return ""


def extract_text_fields(docx_path) -> dict:
    """
    Разбор одного документа.
    """
    doc = Document(docx_path)

    # накопители текста
    buffers = {"sec1": [], "sec2": [], "as_is": [], "to_be": []}
    # требования (таблицы + абзацы)
    requirements: list[str] = []
    current = None
    passed_sec1 = passed_sec2 = False # флаги "раздел уже пройден"

    # обход в реальном порядке следования
    for block in iter_blocks(doc):
        # Абзац
        if isinstance(block, Paragraph):
            # заголовок?
            kind = classify(block.text)
            # да - обработка смены состояния
            if kind:
                if (kind == "sec1" and passed_sec1) or \
                   (kind == "sec2" and passed_sec2):
                    current = None
                    continue
                if kind == "sec1":
                    passed_sec1 = True
                if kind == "sec2":
                    passed_sec2 = True
                current = kind if kind in buffers else None
                continue
            # обычный абзац-контент
            if current and block.text.strip():
                # текст внутри раздела требований
                if current == "sec2":
                    requirements.append(block.text.strip())
                else:
                    buffers[current].append(block.text.strip())
        # Таблица
        else:
            # таблица в разделе требований
            if current == "sec2":
                requirements.append(
                    table_column_text(block, "описание требования")
                    or table_column_text(block, "описание")
                )
            # таблицы внутри описаний процесса
            elif current in ("as_is", "to_be"):
                # каждая строка - как текст
                for row in block.rows:
                    buffers[current].append(" ".join(_norm(c.text) for c in row.cells))

    # Поля 1-2: очистка от пунктуации + обрезка до 100 слов.
    # Поля 3-4: исходный текст.
    return {
        "tf_problems_goals": clean_100(" ".join(buffers["sec1"])),
        "tf_requirements":   clean_100(" ".join(x for x in requirements if x)),
        "tf_as_is":          "\n".join(buffers["as_is"]).strip(),
        "tf_to_be":          "\n".join(buffers["to_be"]).strip(),
    }


def extract_text_fields_from_folder(
        folder, recursive=False,
        extensions=(".docx",)
) -> pd.DataFrame:
    """
    Обход папки и сборка DataFrame: одна строка = один документ.
    """
    folder = Path(folder)
    pattern = "**/*" if recursive else "*"
    # отбор подходящих файлов:
    files = [
        p for p in folder.glob(pattern)
        if p.is_file()
        and p.suffix.lower() in extensions
        and not p.name.startswith("~$")
    ]

    rows, errors = [], []
    for path in sorted(files):
        try:
            # 4 текстовых поля документа
            feats = extract_text_fields(path)
            feats["Key"] = _extract_key(path)
            feats["source_file"] = path.name
            rows.append(feats)
        except Exception as e:
            errors.append((path.name, str(e)))

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[["Key", "source_file",
                 "tf_problems_goals", "tf_requirements",
                 "tf_as_is", "tf_to_be"]]
    for name, err in errors:
        print(f"Ошибка обработки {name}: {err}")
    return df


if __name__ == "__main__":
    print(extract_text_fields_from_folder("."))
