"""Clean URL datasets before model training."""

from typing import Any

import pandas as pd


def clean_dataset(
    dataset: pd.DataFrame,
    config: dict[str, Any],
) -> pd.DataFrame:
    """Apply configured cleaning rules without modifying the input."""

    cleaning = config["cleaning"]
    cleaned = dataset.copy()

    # 1. Supprimer les URLs vides
    if cleaning.get("drop_empty_urls", True):
        cleaned = cleaned.dropna(subset=["URL"])
        cleaned = cleaned.loc[
            cleaned["URL"].str.strip().ne("")
        ]

    # 2. Supprimer les URLs de longueur aberrante
# 2. Supprimer les URLs de longueur aberrante
    min_length = cleaning.get("min_url_length", 1)
    max_length = cleaning.get("max_url_length")

    if min_length < 1:
        raise ValueError("Longueur minimale URL invalide.")

    if max_length is not None and max_length < min_length:
        raise ValueError("Bornes de longueur URL invalides.")

    lengths = cleaned["URL"].str.len()

    cleaned = cleaned.loc[lengths.ge(min_length)]

    if max_length is not None:
        cleaned = cleaned.loc[
            cleaned["URL"].str.len().le(max_length)
        ]

    # 3. Supprimer les URLs dupliquées
    if cleaning.get("drop_duplicates", True):
        target = config["data"]["target"]

        # Refuser les URLs associées à des labels contradictoires
        conflicts = cleaned.groupby("URL")[target].nunique()

        if conflicts.gt(1).any():
            raise ValueError(
                "Des URLs possèdent des labels contradictoires."
            )

        cleaned = cleaned.drop_duplicates(subset=["URL"])

    # 4. Vérifier que le dataset reste exploitable
    if cleaned.empty:
        raise ValueError("Dataset vide après nettoyage.")

    return cleaned.reset_index(drop=True)