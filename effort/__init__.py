"""Локальная интеграция. Каталог model заменяется единым комплектом."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import logging
import math
import pandas as pd

COLUMN = "Прогноз трудозатрат, ч"
ROOT = Path(__file__).parent / "model"

def version():
    return tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size)
                 for f in sorted(ROOT.glob("*")) if f.is_file())

@lru_cache(maxsize=1)
def _load(stamp):
    from .hours_model import Hours
    return Hours(ROOT)

def estimate(card, content=None):
    from .hours_model import DOC, DATE
    from extract_features_from_folder import extract_features
    row = {name:card.get(key) or "unknown" for name,key in (
        ("Лидирующая команда","lead_team"),("Команда исполнитель","team_performer"),
        ("Заказчик","client"),("Stream инициатор","Stream"),("Information System","Information System"),
        ("Аналитик ини / исполнитель задачи","performer"))}
    row.update(Key="current", n_initiatives_window=card["n_initiatives_window"])
    row[DATE]=card["_date_taken"]
    if content is None:
        features=dict.fromkeys(DOC,0.)
    else:
        features=extract_features(BytesIO(content))
    docs=pd.DataFrame([dict(features,Key="current")])
    result=float(_load(version()).predict(pd.DataFrame([row]),docs)[0])
    if not math.isfinite(result):
        raise ValueError("Некорректный результат CatBoost")
    return round(result,2)

def optional(card,content):
    try:
        return estimate(card,content)
    except Exception:
        logging.exception("Ошибка расчета трудозатрат")
        return None
