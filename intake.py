"""Данные новой инициативы. В форму передаются только входные признаки."""
import re
from io import BytesIO
from datetime import timedelta
import pandas as pd
from docx import Document
from docx.oxml.ns import qn
from catalog import FIELDS, lookup, RENAME_MAP
from time_features import add_time_features

DEFAULT_LOAD = 31  # Медиана n_initiatives_window в dataset_train.csv


def read_history(file, *, with_targets=False):
    file.seek(0)
    if file.name.lower().endswith((".xls", ".xlsx")):
        with pd.ExcelFile(file) as book:
            tables = []
            for name in book.sheet_names:
                headers = book.parse(name, nrows=0).rename(columns=RENAME_MAP).columns
                if "Key" not in headers or (not with_targets and not set(headers).intersection([*FIELDS, "_date_taken"])):
                    continue
                data = book.parse(name, dtype=str)
                if "issuetype" in data:
                    data = data[data.issuetype.str.strip().str.lower().eq("initiative")]
                if data.dropna(how="all").empty:
                    continue
                tables.append((name.strip().casefold().startswith("инициатив"), normalize_rows(data)))
            if not tables:
                raise ValueError("Нет листа с инициативами")
            # Для полей формы предпочитаем реестр инициатив, для дат — детализацию.
            frames = [frame for _,frame in sorted(tables,key=lambda item:item[0])]
            merged = combine_histories(*frames)
            merged["_date_taken"] = pd.concat([f["_date_taken"] for f in frames]).groupby(level=0).first()
            if with_targets:
                registers = [frame for primary, frame in tables if primary]
                keys = list(dict.fromkeys(k for frame in (registers or frames) for k in frame.index))
                return merged, keys
            return merged
    first = file.readline().decode("utf-8-sig").strip()
    file.seek(0)
    data = pd.read_csv(file, sep="," if first.strip('"') == "Key" else None,
                       engine="python", dtype=str, encoding="utf-8-sig")
    rows = normalize_rows(data)
    return (rows, list(rows.index)) if with_targets else rows


def normalize_rows(data):
    data = data.rename(columns=RENAME_MAP)
    if "issuetype" in data:
        data = data[data.issuetype.str.strip().str.lower().eq("initiative")]
    data = data.dropna(how="all").copy()
    data["Key"] = data.Key.fillna("").map(lookup)
    if data.empty or data.Key.eq("").any() or data.Key.duplicated().any():
        raise ValueError("Нужны уникальные номера инициатив")
    raw = data.get("_date_taken", pd.Series("",index=data.index)).fillna("").astype(str).str.strip()
    ru = raw.str.match(r"^\d{1,2}\.\d{1,2}\.\d{4}", na=False)
    dates = pd.to_datetime(raw.mask(ru), format="mixed", errors="coerce")
    if ru.any():
        dates.loc[ru] = pd.to_datetime(raw[ru], format="mixed", dayfirst=True, errors="coerce")
    if (dates.isna() & raw.ne("")).any() or dates.dt.tz is not None:
        raise ValueError("Проверьте даты начала работ")
    data["_date_taken"] = dates
    return data.set_index("Key").reindex(columns=["_date_taken", *FIELDS]).fillna(dict.fromkeys(FIELDS, ""))


def workload(history, moment, key=""):
    # Удаляем прежний старт этого же ключа и добавляем выбранный старт один раз.
    dates = history.drop(index=key, errors="ignore") if key else history
    events = dates.rename("_date_taken").to_frame()
    current = pd.DataFrame({"_date_taken":[pd.Timestamp(moment)]})
    _, result = add_time_features(events, current, window_days=30)
    return int(result["n_initiatives_window"].iloc[0])


def combine_histories(*frames):
    # Приоритет непустых полей у последнего источника. У каждой инициативы один старт.
    rows = pd.concat([frame[["_date_taken", *FIELDS]] for frame in frames])
    rows[FIELDS] = rows[FIELDS].replace(r"(?i)^\s*(?:unknown)?\s*$", pd.NA, regex=True)
    return rows.groupby(level=0, sort=False).last().fillna(dict.fromkeys(FIELDS, ""))


def covers(history, moment, *others):
    # Между разными выгрузками может быть период без данных.
    ranges = []
    for dates in (history, *others):
        valid = dates.dropna()
        if len(valid) >= 2 and valid.min() < valid.max():
            ranges.append((valid.min(), valid.max()))
    edge = moment - timedelta(days=30)
    for left, right in sorted(ranges):
        if left > edge:
            break
        edge = max(edge, right)
        if edge >= moment:
            return True
    return False


def clean(text):
    return " ".join(text.split()).strip(" :;*")


def concept(content):
    doc = Document(BytesIO(content))
    paras = [clean("".join(t.text or "" for t in p.iter(qn("w:t"))))
             for p in doc.element.body.iter(qn("w:p"))]
    paras = [p for p in paras if p]
    title = key = client = systems = ""
    for line in paras[:10]:
        match = re.match(r"^(INITIATIVE-\d+)\s*[-–—]\s*(.+)", line, re.I)
        if match:
            key = match[1].upper()
            title = re.split(r"\.?\s*Источник концепции\s*:", match[2], maxsplit=1, flags=re.I)[0].strip()
            break
        if re.match("Инициатива в Jira", line, re.I):
            found = re.search(r"INITIATIVE-\d+", line, re.I)
            if found:
                key = found[0].upper()
        if line.casefold().startswith("название инициативы:"):
            title = clean(line.split(":",1)[1])
    if not title:
        title = next((p.text.strip() for p in doc.paragraphs[:10]
                      if p.style and p.style.name == "Title" and p.text.strip()), "")
    for i, line in enumerate(paras):
        nxt = paras[i+1] if i+1 < len(paras) else ""
        m = re.fullmatch(r"Заказчик(?:\s*:\s*(.+))?", line, re.I)
        if m and not client:
            value = m[1] or nxt
            if re.fullmatch(r"[А-Яа-яЁёA-Za-z. -]{3,85}", value) and not re.search(
                    r"инициатор|исполнитель|заказчик|владелец|куратор|роль|согласован",value,re.I):
                client = value
        m = re.fullmatch(r"(?:4[.)]?\s*)?(?:Какие )?информационные системы(?: задействованы[^:]*)?(?:\s*:\s*(.+))?",line,re.I)
        if m and not systems:
            value = m[1] or nxt
            if len(value)<160 and not re.match(r"^\d+[.)]|^https?://",value,re.I):
                systems = value
    return key, title, client, systems


def matched(value, choices):
    # Не подставляем региональные экземпляры по общему названию семейства.
    words = clean(value).casefold().replace("ё","е")
    for item in choices:
        if clean(item).casefold().replace("ё","е") == words:
            return item
    return clean(value)
