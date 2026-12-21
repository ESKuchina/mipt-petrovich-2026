BUCKET_ORDER = {"single": 0, "low": 1, "mid": 2, "high": 3, "very_high": 4}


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


class SingleCategoryEncoder:
    """Одиночная категория: share + top-K флаги + бакет (int) + special-флаги."""

    def __init__(
        self,
        col,
        prefix,
        top_ks=(1, 5),
        share_thresholds=(0.005, 0.01, 0.02, 0.04),
        special=("unknown",),
    ):
        self.col = col
        self.prefix = prefix
        self.top_ks = top_ks
        self.share_thresholds = share_thresholds
        self.special = set(special)

    def fit(self, X, y=None):
        s = X[self.col]
        vc = s.value_counts()
        vc = vc[~vc.index.isin(self.special)]
        total = len(s)
        self.share_map_ = (vc / total).to_dict()
        self.default_share_ = 1.0 / total
        self.top_sets_ = {k: set(vc.index[:k]) for k in self.top_ks}
        return self

    def transform(self, X):
        X = X.copy()
        p = self.prefix
        X[f"{p}_share"] = (
            X[self.col].map(self.share_map_).fillna(self.default_share_)
        )
        for k, names in self.top_sets_.items():
            X[f"is_{p}_top{k}"] = X[self.col].isin(names).astype(int)
        X[f"{p}_bucket"] = (
            X[f"{p}_share"]
            .apply(lambda v: _share_bucket(v, self.share_thresholds))
            .map(BUCKET_ORDER)
            .astype(int)
        )
        for sp in self.special:
            X[f"{p}_is_{sp}"] = (X[self.col] == sp).astype(int)
        return X.drop(columns=[self.col])


class SystemEncoder:
    """Мульти-лейбл: one-hot по топ-N систем + other + n_systems."""

    def __init__(self, col="Information System", top_n=8, prefix="sys"):
        self.col = col
        self.top_n = top_n
        self.prefix = prefix

    def fit(self, X, y=None):
        counter = {}
        for xs in X[self.col]:
            for s in xs:
                counter[s] = counter.get(s, 0) + 1
        self.top_systems_ = sorted(
            counter, key=lambda s: (-counter[s], str(s))
        )[: self.top_n]
        return self

    def transform(self, X):
        X = X.copy()
        p = self.prefix
        for s in self.top_systems_:
            X[f"{p}_{s}"] = X[self.col].apply(lambda xs: int(s in xs))
        X[f"{p}_other"] = X[self.col].apply(
            lambda xs: int(any(s not in self.top_systems_ for s in xs))
        )
        X["n_systems"] = X[self.col].apply(len)
        return X.drop(columns=[self.col])


class TopNOneHot:
    """One-hot по топ-N значений, остальные → other."""

    def __init__(self, col, prefix, top_n=10):
        self.col = col
        self.prefix = prefix
        self.top_n = top_n

    def fit(self, X, y=None):
        vc = X[self.col].value_counts()
        self.top_ = list(vc.index[: self.top_n])
        return self

    def transform(self, X):
        X = X.copy()
        for v in self.top_:
            X[f"{self.prefix}_{v}"] = (X[self.col] == v).astype(int)
        X[f"{self.prefix}_other"] = (~X[self.col].isin(self.top_)).astype(int)
        return X.drop(columns=[self.col])


def fit_feature_encoders(X_train, y_train=None):
    encoders = [
        SingleCategoryEncoder(
            "performer", "performer",
            top_ks=(1, 5),
            special=("unknown",),
        ),
        SingleCategoryEncoder(
            "team_performer", "team",
            top_ks=(1, 5),
            special=("multiteam", "unknown"),
        ),
        SingleCategoryEncoder(
            "client", "client",
            top_ks=(1, 5),
            special=("unknown",),
        ),
        SystemEncoder("Information System", top_n=8, prefix="sys"),
        TopNOneHot("Stream", "stream", top_n=10),
        TopNOneHot("lead_team", "lead", top_n=10),
    ]

    for encoder in encoders:
        encoder.fit(X_train, y_train)

    return encoders


def transform_features(X, encoders):
    X = X.copy()

    for encoder in encoders:
        X = encoder.transform(X)

    return X.drop(columns=["Key"], errors="ignore")
