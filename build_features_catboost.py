import pandas as pd

BUCKET_ORDER = {
    "single": 0,
    "low": 1,
    "mid": 2,
    "high": 3,
    "very_high": 4
}


def _share_bucket(share, t):
    if share >= t[3]:
        return "very_high"
    if share >= t[2]:
        return "high"
    if share >= t[1]:
        return "mid"
    if share >= t[0]:
        return "low"
    return "single"


class CatSingleCategoryEncoder:
    """Категория строкой + числовые share и bucket."""

    def __init__(
        self,
        col,
        prefix,
        share_thresholds=(0.005, 0.01, 0.02, 0.04)
    ):
        self.col = col
        self.prefix = prefix
        self.share_thresholds = share_thresholds

    def fit(self, X, y=None):
        s = X[self.col].fillna("unknown").astype(str)

        vc = s.value_counts()
        total = len(s)

        self.share_map_ = (vc / total).to_dict()
        self.default_share_ = 1.0 / total if total else 0.0

        return self

    def transform(self, X):
        X = X.copy()
        p = self.prefix

        # Нормализуем категорию один раз
        s = X[self.col].fillna("unknown").astype(str)

        # Строковый категориальный признак
        X[f"{p}_cat"] = s

        # Числовые производные
        X[f"{p}_share"] = (
            s.map(self.share_map_)
            .fillna(self.default_share_)
        )

        X[f"{p}_bucket"] = (
            X[f"{p}_share"]
            .apply(lambda v: _share_bucket(v, self.share_thresholds))
            .map(BUCKET_ORDER)
            .astype(int)
        )

        return X.drop(columns=[self.col])


class CatMultiCategoryEncoder:
    """Список систем → строковая категория + количество систем."""

    def __init__(self, col="Information System", prefix="sys"):
        self.col = col
        self.prefix = prefix

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X = X.copy()
        p = self.prefix

        def normalize(xs):
            if not isinstance(xs, (list, tuple)):
                return []

            return [
                str(s).strip()
                for s in xs
                if pd.notna(s) and str(s).strip()
            ]

        values = X[self.col].apply(normalize)

        X[f"{p}_cat"] = values.apply(
            lambda xs: "|".join(sorted(xs)) if xs else "unknown"
        )

        X["n_systems"] = values.apply(len)

        return X.drop(columns=[self.col])


def fit_feature_encoders_catboost(X_train, y_train=None):
    """Создаёт и обучает энкодеры только на train."""
    encoders = [
        CatSingleCategoryEncoder("performer", "performer"),
        CatSingleCategoryEncoder("team_performer", "team"),
        CatSingleCategoryEncoder("client", "client"),
        CatMultiCategoryEncoder("Information System", prefix="sys"),
    ]

    for encoder in encoders:
        encoder.fit(X_train, y_train)

    return encoders


def transform_features_catboost(X, encoders, cat_cols=None):
    """
    Применяет ранее обученные энкодеры.

    Если cat_cols не переданы, определяет категориальные
    признаки по преобразованному X.
    """
    X = X.copy()

    for encoder in encoders:
        X = encoder.transform(X)

    X = X.drop(
        columns=["Key", "Summary"],
        errors="ignore"
    )

    # При первом вызове определяем категориальные признаки.
    if cat_cols is None:
        cat_cols = X.select_dtypes(
            include=["object", "category", "string"]
        ).columns.tolist()

    # Приводим категории к строковому типу.
    for col in cat_cols:
        X[col] = X[col].fillna("unknown").astype(str)

    return X, cat_cols
