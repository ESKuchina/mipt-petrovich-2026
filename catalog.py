"""Справочники и история инициатив. Фактический срок хранится отдельно от входа модели."""
from datetime import timedelta
from pathlib import Path
import re
import pandas as pd
from common_dataset_cleaning import RENAME_MAP

ROOT = Path(__file__).resolve().parent
FIELDS = ["Summary", "team_performer", "lead_team", "Stream", "client", "performer", "Information System"]
MULTI = {"team_performer", "Information System"}
SPLITS = {"train":"Обучающая выборка", "test":"Тестовая выборка", "val":"Валидационная выборка"}


def lookup(value):
    match = re.fullmatch(r"(?:https?://[^/]+/browse/)?(?:INITIATIVE-)?(\d+)/?(?:[?#].*)?", value.strip(), re.I)
    return "INITIATIVE-" + match[1] if match else ""


def load_catalog():
    df = pd.read_csv(ROOT / "examples/initiatives.csv", keep_default_na=False, dtype=str)
    df["_date_taken"] = pd.to_datetime(df["_date_taken"])
    return df.set_index("Key", verify_integrity=True)


def options(df, name):
    values = df[name].str.split(",").explode() if name in MULTI else df[name]
    return sorted({v.strip() for v in values if v.strip() and v.strip().lower() != "unknown"}, key=str.casefold)


def window(history, end, extra=0):
    return int(history.between(end - timedelta(days=30), end).sum()) + extra


def existing(df, key):
    row = df.loc[key]
    card = {k: row[k].strip() or "unknown" for k in FIELDS}
    card["_date_taken"] = row["_date_taken"].date().isoformat()
    card["n_initiatives_window"] = window(df["_date_taken"], row["_date_taken"])
    return card


def parse_history(file):
    if file.name.lower().endswith(".xls"):
        df = pd.read_excel(file, sheet_name=1, dtype=str)
    else:
        df = pd.read_csv(file, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    df = df.rename(columns=RENAME_MAP)
    if "issuetype" in df:
        df = df[df.issuetype.str.strip().str.lower()=="initiative"]
    df = df[["Key", "_date_taken"]].dropna().copy()
    df["Key"] = df.Key.map(lookup)
    df = df[df.Key != ""]
    df["_date_taken"] = pd.to_datetime(df["_date_taken"], format="mixed", dayfirst=False, errors="coerce")
    if df.empty or df["_date_taken"].isna().any() or df.Key.duplicated().any():
        raise ValueError("Проверьте даты и уникальность идентификаторов")
    return df.set_index("Key")["_date_taken"]


def document(key):
    if not re.fullmatch("INITIATIVE-[0-9]+", key):
        return None
    for folder in (ROOT / "examples", ROOT / "data/concepts"):
        path = folder / (key + ".docx")
        if path.is_file():
            return path.read_bytes()
    return None
