import pandas as pd


def temporal_split(df, val_size=0.0, test_size=0.2, date_col="_date_taken"):
    """Temporal split. Если val_size > 0 — возвращает (train, val, test),
    иначе (train, test).
    """
    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col], format="%d/%b/%y %H:%M", errors="coerce")

    n_nat = df[date_col].isna().sum()
    if n_nat > 0:
        print(f"Внимание: NaT в {date_col}: {n_nat} из {len(df)} — отбрасываем")

    df = df.dropna(subset=[date_col]).sort_values(date_col).reset_index(drop=True)

    n = len(df)
    n_test = int(n * test_size)
    n_val = int(n * val_size)

    if n_val > 0:
        train = df.iloc[: n - n_val - n_test].reset_index(drop=True)
        val   = df.iloc[n - n_val - n_test : n - n_test].reset_index(drop=True)
        test  = df.iloc[n - n_test:].reset_index(drop=True)
        return train, val, test

    cut = n - n_test
    cut_date = df[date_col].iloc[cut]
    train = df[df[date_col] < cut_date]
    test  = df[df[date_col] >= cut_date]
    return train, test


def make_xy(df):
    drop_cols = ["target", "_date_taken"]
    X = df.drop(columns=[c for c in drop_cols if c in df.columns])
    y = df["target"]
    return X, y
