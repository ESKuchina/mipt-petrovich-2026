import re
from pathlib import Path
from collections.abc import Iterable

import pandas as pd
from docx import Document


KEY_RE = re.compile(r"(INITIATIVE-\d+)", re.I)

SECTION_PATTERNS = {
    "problem":        r"1\.?\s*Проблемы?\s+и\s+цели|текущая\s+проблема",
    "goals":          r"1\.2|цели\s+бизнеса|метрики",
    "requirements":   r"2\.?\s*Пользовательские\s+требования",
    "stakeholders":   r"3\.?\s*Стейкхолдеры|заинтересованные",
    "systems":        r"4\.?\s*Какие\s+информационные\s+системы|информационные\s+системы",
    "as_is":          r"как\s+процесс\s+выглядит\s+сейчас|as[-_]?is",
    "to_be":          r"как\s+должен\s+выглядеть|to[-_]?be",
    "business_rules": r"5\.2|бизнес[- ]?правила",
    "constraints":    r"5\.3|ограничения",
    "risks":          r"5\.4|риски|предполагаемые\s+риски",
}

STRONG_IMPACT = {
    "сильное", "высокое", "высокая", "высокий", "сильная"
}

HIGH_PROB = {"высокая", "высокий", "высокое"}


def _extract_key(path: Path) -> str | None:
    m = KEY_RE.search(path.stem)
    return m.group(1).upper() if m else None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _is_heading(paragraph) -> bool:
    return bool(
        paragraph.style
        and "Heading" in (paragraph.style.name or "")
    )


def _find_table_by_header(doc, header_keywords: Iterable[str]):
    kws = [_norm(k) for k in header_keywords]

    for table in doc.tables:
        if not table.rows:
            continue

        first = [_norm(c.text) for c in table.rows[0].cells]
        first_join = " | ".join(first)

        if any(kw in first_join for kw in kws):
            return table

    return None


def _table_rows(table, min_cols=1):
    if table is None:
        return

    for row in table.rows[1:]:
        cells = [c.text.strip() for c in row.cells]

        if len(cells) >= min_cols and any(cells):
            yield cells


def _extract_section_stats(paras):
    """
    Агрегированные признаки заполненности известных разделов.

    Заголовки должны иметь стиль Word Heading.
    """

    markers = []

    for i, p in enumerate(paras):
        if not _is_heading(p):
            continue

        txt = p.text.strip()

        for name, pattern in SECTION_PATTERNS.items():
            if re.search(pattern, txt, re.I):
                markers.append((i, name))
                break

    section_lengths = {}

    for j, (start, name) in enumerate(markers):
        end = (
            markers[j + 1][0]
            if j + 1 < len(markers)
            else len(paras)
        )

        body = [
            p.text.strip()
            for p in paras[start + 1:end]
            if p.text.strip()
        ]

        length = sum(len(text) for text in body)

        # Если один и тот же раздел встретился повторно,
        # суммируем его содержимое.
        section_lengths[name] = (
            section_lengths.get(name, 0) + length
        )

    n_found = len(section_lengths)
    n_filled = sum(
        length > 0 for length in section_lengths.values()
    )

    return {
        "doc_section_coverage": round(
            n_found / len(SECTION_PATTERNS), 3
        ),
        "doc_section_fill_ratio": round(
            n_filled / n_found if n_found else 0, 3
        ),
        "doc_section_text_len": sum(section_lengths.values()),
        "doc_n_sections_filled": n_filled,
    }


def _extract_optional_section_len(paras):
    """
    Общая длина текста опциональных разделов,
    кроме раздела рисков.
    """

    opt_started = False
    opt_text = []

    for p in paras:
        txt = p.text.strip()

        if not txt:
            continue

        is_heading = _is_heading(p)

        is_opt_start = bool(
            re.match(r"5\.?\s*Опциональные", txt, re.I)
        )

        is_risk = bool(
            re.search(SECTION_PATTERNS["risks"], txt, re.I)
        )

        if is_opt_start:
            opt_started = True
            continue

        if opt_started and is_heading:
            if is_risk:
                opt_started = False
            continue

        if opt_started:
            opt_text.append(txt)

    return len("\n".join(opt_text))


def extract_features(docx_path: str | Path) -> dict:
    doc = Document(docx_path)

    paras = [
        p for p in doc.paragraphs
        if p.text.strip()
    ]

    full_text = "\n".join(p.text for p in paras)
    full_lower = full_text.lower()

    # --------------------------------------------------
    # 1. Общий объём и структура документа
    # --------------------------------------------------

    n_paras = len(paras)
    n_tables = len(doc.tables)
    n_words = len(full_text.split())

    headings = [
        p for p in paras
        if _is_heading(p)
    ]

    n_headings = len(headings)

    heading_lens = []

    for i, h in enumerate(headings):
        start = paras.index(h) + 1

        end = (
            paras.index(headings[i + 1])
            if i + 1 < len(headings)
            else len(paras)
        )

        chunk = "\n".join(
            p.text for p in paras[start:end]
            if p.text.strip()
        )

        if chunk:
            heading_lens.append(len(chunk))

    doc_heading_avg_len = round(
        sum(heading_lens) / len(heading_lens),
        1
    ) if heading_lens else 0

    # --------------------------------------------------
    # 2. Заполненность разделов
    # --------------------------------------------------

    section_stats = _extract_section_stats(paras)

    # --------------------------------------------------
    # 3. Требования
    # --------------------------------------------------

    req_table = _find_table_by_header(
        doc,
        ["описание требования", "требование", "приоритет"]
    )

    n_reqs = 0
    n_reqs_p1 = 0
    req_lens = []

    if req_table is not None:
        for cells in _table_rows(req_table, min_cols=3):
            desc = cells[2] if len(cells) >= 3 else cells[-1]

            if not desc:
                continue

            n_reqs += 1

            if len(cells) >= 2 and cells[1].strip() == "1":
                n_reqs_p1 += 1

            req_lens.append(len(desc))

    doc_req_avg_len = round(
        sum(req_lens) / len(req_lens),
        1
    ) if req_lens else 0

    # --------------------------------------------------
    # 4. Стейкхолдеры
    # --------------------------------------------------

    st_table = _find_table_by_header(
        doc,
        ["стейкхолдер", "роль в процессе", "заинтересованные"]
    )

    n_stakeholders = (
        sum(1 for _ in _table_rows(st_table, min_cols=2))
        if st_table else 0
    )

    # --------------------------------------------------
    # 5. Риски
    # --------------------------------------------------

    risk_table = _find_table_by_header(
        doc,
        ["описание риска", "риск", "вероятность"]
    )

    n_risks = 0
    n_risks_strong = 0

    if risk_table is not None:
        for cells in _table_rows(risk_table, min_cols=2):
            desc = cells[1] if len(cells) >= 2 else ""

            if not desc:
                continue

            n_risks += 1

            impact = _norm(cells[2]) if len(cells) >= 3 else ""
            prob = _norm(cells[3]) if len(cells) >= 4 else ""

            if (
                any(k in impact for k in STRONG_IMPACT)
                or any(k in prob for k in HIGH_PROB)
            ):
                n_risks_strong += 1

    doc_risk_strong_share = (
        round(n_risks_strong / n_risks, 3)
        if n_risks else 0
    )

    # --------------------------------------------------
    # 6. Опциональные разделы
    # --------------------------------------------------

    doc_opt_text_len = _extract_optional_section_len(paras)

    # --------------------------------------------------
    # 7. Системы и связи
    # --------------------------------------------------

    system_pattern = r"ут\s+\w+|зуп|wms\s+\w+|цфс"

    n_systems_mentioned = len(
        set(re.findall(system_pattern, full_lower))
    )

    n_jira_links = len(
        re.findall(
            r"jira\.petrovich\.tech/browse/\w+",
            full_text,
            re.I
        )
    )

    n_conf_links = len(
        re.findall(
            r"confluence\.petrovich\.tech",
            full_text,
            re.I
        )
    )

    n_initiative_refs = len(
        re.findall(r"INITIATIVE-\d+", full_text, re.I)
    )

    n_instructions = len(
        re.findall(r"ИН[-_]?\d+", full_text)
    )

    # --------------------------------------------------
    # 8. Итоговый набор признаков
    # --------------------------------------------------

    return {
        # Объём и структура
        "doc_n_paras": n_paras,
        "doc_n_tables": n_tables,
        "doc_n_words": n_words,
        "doc_n_headings": n_headings,
        "doc_heading_avg_len": doc_heading_avg_len,

        # Заполненность
        **section_stats,

        # Требования
        "doc_n_reqs": n_reqs,
        "doc_n_reqs_p1": n_reqs_p1,
        "doc_req_avg_len": doc_req_avg_len,

        # Стейкхолдеры
        "doc_n_stakeholders": n_stakeholders,

        # Риски
        "doc_n_risks": n_risks,
        "doc_risk_strong_share": doc_risk_strong_share,

        # Опциональные разделы
        "doc_opt_text_len": doc_opt_text_len,

        # Системы и связи
        "doc_n_systems_mentioned": n_systems_mentioned,
        "doc_n_jira_links": n_jira_links,
        "doc_n_conf_links": n_conf_links,
        "doc_n_initiative_refs": n_initiative_refs,
        "doc_n_instructions": n_instructions,
    }


def extract_features_from_folder(
    folder: str | Path,
    recursive: bool = False,
    extensions: Iterable[str] = (".docx",),
) -> pd.DataFrame:

    folder = Path(folder)
    pattern = "**/*" if recursive else "*"

    files = [
        p for p in folder.glob(pattern)
        if (
            p.is_file()
            and p.suffix.lower() in extensions
            and not p.name.startswith("~$")
        )
    ]

    rows = []
    errors = []

    for path in sorted(files):
        key = _extract_key(path)

        try:
            feats = extract_features(path)
            feats["Key"] = key
            feats["source_file"] = path.name
            rows.append(feats)

        except Exception as e:
            errors.append({
                "Key": key,
                "source_file": path.name,
                "error": str(e),
            })

    df = pd.DataFrame(rows)

    if not df.empty:
        cols = (
            ["Key", "source_file"]
            + [
                c for c in df.columns
                if c not in ("Key", "source_file")
            ]
        )
        df = df[cols]

    if errors:
        print(f"Failed on {len(errors)} files:")

        for err in errors:
            print(
                f"  {err['source_file']}: {err['error']}"
            )

    return df
