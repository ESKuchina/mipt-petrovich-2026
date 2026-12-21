import os
import gc
from collections import defaultdict

import numpy as np
import pandas as pd
import torch
import bert_score
from transformers import AutoModel, AutoTokenizer

MODEL_NAME = os.getenv("RUBERT_PATH", "ai-forever/ruBERT-base")
BERT_LAYER = 9
BATCH_SIZE = 8

_bert_model = None
_bert_tokenizer = None
_idf_dict = None

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

def _ensure_model_loaded():
    """
    Загружает ruBERT и токенизатор при первом вызове.
    Модель и словарь сохраняются в глобальные переменные, чтобы
    повторные вызовы add_bert_score_column() не грузили модель заново.
    """
    global _bert_model, _bert_tokenizer, _idf_dict

    # модель уже загружена - выходим
    if _bert_model is not None:
        return

    print(f"Загрузка модели {MODEL_NAME} на {DEVICE} ...")

    # Токенизатор переводит текст в id-шки для BERT
    _bert_tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    _bert_tokenizer.model_max_length = 512

    # Сама модель (экодер BERT); в eval-режиме и без градиентов
    _bert_model = AutoModel.from_pretrained(MODEL_NAME)
    _bert_model.to(DEVICE)
    _bert_model.eval()

    # Пустой idf-словарь: все токены получают одинаковый вес 1.0
    _idf_dict = defaultdict(lambda: 1.0)

    print("Модель загружена.")
    if DEVICE != "cuda":
        print("ВНИМАНИЕ: GPU не найден, расчёт пойдёт на CPU (медленно).")


def _safe_text(value) -> str | None:
    """
    Приводит значение ячейки к строке или возвращает None.
    - None/NaN -> None (метрика для строки не считается);
    - пустая/из одних пробелов строка -> None;
    - всё остальное -> str(value).strip().
    """
    # NaN (float) и None сюда не попадут текстом
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    s = str(value).strip()
    return s if s else None


def compute_bert_score(
    df: pd.DataFrame,
    col_a: str = "tf_as_is",
    col_b: str = "tf_to_be",
    new_col: str = "bert_score",
    batch_size: int = BATCH_SIZE,
) -> pd.DataFrame:
    """Считает построчный BERTScore между двумя текстовыми колонками.
    Для каждой строки: BERTScore(F1, слой BERT_LAYER) между
    df[col_a][i] (текст "как есть") и df[col_b][i] (текст "как будет").
    Если оба текста есть - в колонку пишется число от 0 до 1
    (семантическая близость AS IS и TO BE: чем сильнее задуманное
    изменение процесса, тем НИЖЕscore).
    Если хотя бы одного текста нет - пишется 0,5.
    Работает на GPU (device="cuda"); возвращает НОВЫЙ df
    """

    # Проверка наличия нужных колонок
    for col in (col_a, col_b):
        if col not in df.columns:
            raise KeyError(f"В DataFrame нет колонки '{col}'")

    # Пары текстов; индексы строк с полными парами
    scores = np.full(len(df), 0.5, dtype=np.float64)   # 0,5 по умолчанию
    idx_valid = []  # индексы строк, где оба текста непусты
    refs, hyps = [], [] # тексты "как есть" и "как будет"

    for i, (a, b) in enumerate(zip(df[col_a], df[col_b])):
        t_a, t_b = _safe_text(a), _safe_text(b)
        if t_a is not None and t_b is not None:
            idx_valid.append(i)
            refs.append(t_a)
            hyps.append(t_b)

    # Граничный случай: пар нет просто колонка из 0,5
    if not refs:
        df = df.copy()
        df[new_col] = 0.5
        return df

    _ensure_model_loaded()
    # Расчёт bert_cos_score_idf
    all_scores_tensor = bert_score.bert_cos_score_idf(
        _bert_model,
        refs,
        hyps,
        _bert_tokenizer,
        _idf_dict,
        device=DEVICE,
        batch_size=batch_size,
        all_layers=True,
    )
    bert_f1_tensor = all_scores_tensor[BERT_LAYER, :, 2]

    # Перенос значения из GPU-тензора в numpy
    # Раскладываю по заранее собранным индексам; строки без пары остаются 0,5
    bert_f1_values = bert_f1_tensor.detach().cpu().numpy()
    for pos, row_idx in enumerate(idx_valid):
        scores[row_idx] = bert_f1_values[pos]

    # Новый DataFrame с добавленной колонкой
    df = df.copy()
    df[new_col] = scores
    return df


def add_bert_score_column(df: pd.DataFrame) -> pd.DataFrame:
    """
    Добавляет колонку 'bert_score' в df.
    """
    return compute_bert_score(df, "tf_as_is", "tf_to_be", "bert_score")


def release_memory():
    """
    Освобождает GPU-память: выгружает модель и сбрасывает кэш CUDA.
    """
    global _bert_model, _bert_tokenizer, _idf_dict
    _bert_model = None
    _bert_tokenizer = None
    _idf_dict = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
