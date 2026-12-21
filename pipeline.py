"""Локальный прогноз Lead time по концепции или готовым признакам."""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from common_dataset_cleaning import normalize_card
from extract_features_from_folder import extract_features
from initial_text_fields import extract_text_fields

ROOT = Path(__file__).resolve().parent


def artifacts(archive=None):
    for line in (ROOT / "checksums.txt").read_text().splitlines():
        digest, name = line.split()
        path = ROOT / name
        if archive:
            with ZipFile(archive) as z:
                data = z.read("widedeep_model_inference/" + name)
        else:
            data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Файл отличается от оригинала: {name}")
        if archive:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)


def prepare(doc, card):
    for key in json.loads((ROOT / "example.json").read_text(encoding="utf8")):
        if key != "n_initiatives_window" and (
            not isinstance(card.get(key), str) or not card[key].strip()
        ):
            raise ValueError(f"Заполните поле {key}")
    count = card.get("n_initiatives_window")
    if type(count) is not int or count < 1:
        raise ValueError("n_initiatives_window должно быть целым числом от 1")
    month = date.fromisoformat(card["_date_taken"]).month
    features = extract_features(doc)
    fields = extract_text_fields(doc)
    if not features["doc_n_words"] and not features["doc_n_tables"]:
        raise ValueError("В документе нет текста или таблиц")
    row = normalize_card(pd.DataFrame([{**card, **features, **fields,
                                       "month": month, "quarter": (month-1)//3+1}]))
    if fields["tf_as_is"] and fields["tf_to_be"]:
        from before_after import add_bert_score_column
        return add_bert_score_column(row)
    print("Нет пары описаний процесса. Использовано исходное значение bert_score = 0.5")
    return row.assign(bert_score=0.5)


def predict(frame):
    artifacts()
    meta = json.loads((ROOT / "models/wd_reg_meta.json").read_text())
    cols = sum((meta[k] for k in ("wide_cols", "deep_cat_cols", "deep_cont_cols", "text_cols")), [])
    x = frame[cols].copy()
    if x.empty or x.isna().any().any():
        raise ValueError("Есть незаполненные признаки")
    from widedeep_regression import WideDeepRegression
    reg = WideDeepRegression(ROOT / "models", device="cpu").model_composition()
    y = reg.predict(x)
    if len(y) != len(x) or not np.isfinite(y).all():
        raise ValueError("Некорректный результат модели")
    return y


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("install").add_argument("archive", type=Path)
    commands.add_parser("check").add_argument("csv", type=Path)
    one = commands.add_parser("predict")
    one.add_argument("docx", type=Path)
    one.add_argument("card", type=Path)
    args = parser.parse_args()
    if args.action == "install":
        artifacts(args.archive)
        print("Пять файлов модели проверены и установлены")
    elif args.action == "check":
        df = pd.read_csv(args.csv)
        actual = df.pop("target").to_numpy(float)
        err = predict(df) - actual
        print(f"N={len(df)} MAE={np.abs(err).mean():.4f} RMSE={np.sqrt(np.mean(err**2)):.4f}")
    else:
        card = json.loads(args.card.read_text(encoding="utf8"))
        y = predict(prepare(args.docx, card))
        print(f"Прогноз Lead time (календарные дни): {y[0]:.2f}")


if __name__ == "__main__":
    main()
