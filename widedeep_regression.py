"""
Инференс-обёртка над обученной WideDeep-моделью регрессии.

Артефакты, которые долны лежать в models_dir:
  wd_reg_meta.json - метаданные архитектуры
  wd_regression.pt - веса модели
  wide_preprocessor.pkl - wide-препроцессор
  tab_preprocessor.pkl - табличный препроцессор (эмбеддинги + стандартизация)
  text_preprocessor_{col}.pkl - текстовые препроцессоры
"""

import json
import pickle
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from pytorch_widedeep import Trainer
from pytorch_widedeep.models import Wide, TabMlp, BasicRNN, WideDeep


class WideDeepRegression:
    """
    Загрузка обученной WideDeep-модели регрессии + инференс на новых данных.
    """

    def __init__(self, models_dir, datasets_dir=None, device=None):
        self.models_dir = Path(models_dir)
        self.datasets_dir = Path(datasets_dir) if datasets_dir else None

        if device is None:
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device

        self.meta = None
        self.wide_preprocessor = None
        self.tab_preprocessor = None
        self.text_preprocessors = None
        self.model = None
        self.trainer = None

    def model_composition(self):
        """Сборка модели из артефактов:
        meta -> препроцессоры -> архитектура -> веса -> Trainer.
        Вызывается один раз перед predict."""
        # метаданные архитектуры
        with open(self.models_dir / "wd_reg_meta.json", encoding="utf-8") as f:
            self.meta = json.load(f)

        # препроцессоры из pickle ---
        with open(self.models_dir / "wide_preprocessor.pkl", "rb") as f:
            self.wide_preprocessor = pickle.load(f)
        with open(self.models_dir / "tab_preprocessor.pkl", "rb") as f:
            self.tab_preprocessor = pickle.load(f)
        self.text_preprocessors = {}
        for col in self.meta["text_cols"]:
            with open(self.models_dir / f"text_preprocessor_{col}.pkl", "rb") as f:
                self.text_preprocessors[col] = pickle.load(f)

        # пересборка архитектуры, как при обучении
        wide = Wide(
            input_dim=self.meta["wide_input_dim"],
            pred_dim=self.meta["pred_dim"],
        )
        tab_mlp = TabMlp(
            column_idx=self.tab_preprocessor.column_idx,
            cat_embed_input=self.tab_preprocessor.cat_embed_input,
            continuous_cols=self.meta["deep_cont_cols"],
            mlp_hidden_dims=self.meta["mlp_hidden_dims"],
            mlp_dropout=self.meta["mlp_dropout"],
        )
        basic_rnns = [
            BasicRNN(
                vocab_size=len(self.text_preprocessors[col].vocab.itos),
                embed_dim=self.meta["text_config"][col]["embed_dim"],
                n_layers=self.meta["text_config"][col]["n_layers"],
                hidden_dim=self.meta["text_config"][col]["hidden_dim"],
                rnn_dropout=self.meta["text_config"][col]["rnn_dropout"],
            )
            for col in self.meta["text_cols"]
        ]
        self.model = WideDeep(
            wide=wide,
            deeptabular=tab_mlp,
            deeptext=basic_rnns,
            head_hidden_dims=self.meta["head_hidden_dims"],
            pred_dim=self.meta["pred_dim"],
            head_dropout=self.meta["head_dropout"],
        )

        # загрузка весов
        state_dict = torch.load(
            self.models_dir / "wd_regression.pt",
            map_location=self.device,
            weights_only=True,
        )
        self.model.load_state_dict(state_dict)
        self.model.to(self.device)
        self.model.eval()

        # сборка трэйнера
        self.trainer = Trainer(
            self.model,
            objective=self.meta.get("objective", "rmse"),
            device=self.device,
            num_workers=0,
        )

        n_params = sum(p.numel() for p in self.model.parameters())
        print(f"Модель загружена ({self.device}). Параметров: {n_params}")
        return self

    def predict(self, test_df: pd.DataFrame) -> np.ndarray:
        """
        Предсказание непрерывного таргета для тестового DataFrame.
        """
        # защита от повторного вызова predict без model_composition
        if self.trainer is None:
            raise RuntimeError("Сначала вызовите model_composition()")

        test_df = test_df.copy()
        for col in self.meta["text_cols"]:
            test_df[col] = test_df[col].fillna("").astype(str)

        # препроцессинг
        X_wide_te = self.wide_preprocessor.transform(test_df)
        X_tab_te = self.tab_preprocessor.transform(test_df)
        X_text_te = [
            self.text_preprocessors[col].transform(test_df)
            for col in self.meta["text_cols"]
        ]

        # предсказание
        y_pred_te = np.asarray(
            self.trainer.predict(
                X_wide=X_wide_te,
                X_tab=X_tab_te,
                X_text=X_text_te,
                batch_size=self.meta.get("batch_size", 8),
            )
        ).ravel()
        return y_pred_te
