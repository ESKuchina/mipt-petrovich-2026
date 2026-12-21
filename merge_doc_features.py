import pandas as pd


def merge_doc_features(df, doc_feats, fillna_value=0):
    """
    Мержит doc-фичи в основной df по Key.
    NaN (нет документа) → fillna_value.
    """
    doc_feats = doc_feats.drop(columns=["source_file"], errors="ignore")
    merged = df.merge(doc_feats, on="Key", how="left")

    doc_cols = [c for c in doc_feats.columns if c != "Key"]
    merged[doc_cols] = merged[doc_cols].fillna(fillna_value)

    return merged
