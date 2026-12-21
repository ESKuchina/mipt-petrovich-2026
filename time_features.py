import pandas as pd
import numpy as np


def add_time_features(
    train: pd.DataFrame,
    test: pd.DataFrame,
    val: pd.DataFrame = None,
    date_col: str = "_date_taken",
    window_days: int = 30,
):
    """
    Добавляет временные признаки:
      - month
      - quarter
      - dayofweek
      - n_initiatives_window:
        количество инициатив за window_days до текущей даты включительно.

    Считает признаки на объединении train, val, test,
    но использует только даты, не превышающие дату текущей инициативы.

    Возвращает:
      - train, test — если val=None;
      - train, val, test — если val передан.
    """

    datasets = {"train": train.copy(), "test": test.copy()}

    if val is not None:
        datasets["val"] = val.copy()

    # Приводим даты и добавляем календарные признаки
    for df in datasets.values():
        d = pd.to_datetime(df[date_col], errors="coerce")

        df["month"] = d.dt.month
        df["quarter"] = d.dt.quarter
        df["dayofweek"] = d.dt.dayofweek

    # Объединяем все даты
    all_dates = pd.concat(
        [df[date_col] for df in datasets.values()],
        ignore_index=True,
    )

    all_dates = pd.to_datetime(all_dates, errors="coerce")
    valid_dates = all_dates.dropna().sort_values().to_numpy()

    # Для каждой даты считаем количество инициатив
    # в интервале [date - window_days, date].
    window = np.timedelta64(window_days, "D")

    left = np.searchsorted(
        valid_dates,
        valid_dates - window,
        side="left",
    )

    counts = np.arange(1, len(valid_dates) + 1) - left

    # Формируем соответствие дата -> количество инициатив
    date_to_count = (
        pd.DataFrame({
            "date": valid_dates,
            "count": counts,
        })
        .groupby("date")["count"]
        .last()
        .to_dict()
    )

    # Записываем признаки в каждый датасет
    for df in datasets.values():
        d = pd.to_datetime(df[date_col], errors="coerce")
        df["n_initiatives_window"] = (
            d.map(date_to_count)
            .fillna(0)
            .astype(int)
        )

    if val is not None:
        return datasets["train"], datasets["val"], datasets["test"]

    return datasets["train"], datasets["test"]
