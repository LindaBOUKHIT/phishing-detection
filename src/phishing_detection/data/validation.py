"""Shared, read-only validation before ingestion and model training."""

from __future__ import annotations

from collections.abc import Mapping
from numbers import Real

import pandas as pd
from pandas.api import types as ptypes

from . import ConfigurationError, DataConfig, DatasetValidationError, load_data_config

_SUPPORTED_TYPES = frozenset({"string", "integer", "number", "boolean"})


class DataValidator:
    """Validate configured columns without modifying the input DataFrame.

    Defaults come from the shared C3 loader. Missing-value limits are applied
    per required column; URL and target must always be present and non-null.
    No dataset-specific row or class counts are imposed here.
    """

    def __init__(self, config: DataConfig | None = None) -> None:
        settings = config if config is not None else load_data_config()
        columns = settings.required_columns
        target = settings.target
        ratio = settings.max_missing_ratio
        if (
            not isinstance(columns, (tuple, list))
            or not columns
            or any(not isinstance(col, str) or not col.strip() for col in columns)
            or len(set(columns)) != len(columns)
        ):
            raise ConfigurationError("validation.required_columns doit être une liste unique")
        if not isinstance(target, str) or not target or target == "URL":
            raise ConfigurationError("data.target doit désigner une colonne cible distincte")
        if not {"URL", target}.issubset(columns):
            raise ConfigurationError("validation.required_columns doit inclure URL et la cible")
        if isinstance(ratio, bool) or not isinstance(ratio, Real) or not 0 <= ratio <= 1:
            raise ConfigurationError("validation.max_missing_ratio doit être compris entre 0 et 1")

        column_types = {"URL": "string", target: "integer"}
        if settings.column_types is not None:
            if not isinstance(settings.column_types, Mapping):
                raise ConfigurationError("validation.column_types doit être un mapping")
            for col, kind in settings.column_types.items():
                if col not in columns or not isinstance(kind, str) or kind not in _SUPPORTED_TYPES:
                    raise ConfigurationError("validation.column_types contient une règle invalide")
                column_types[col] = kind
        if column_types["URL"] != "string" or column_types[target] != "integer":
            raise ConfigurationError("URL doit être string et la cible integer")

        labels = settings.allowed_labels
        if (
            not isinstance(labels, (list, tuple))
            or len(labels) != 2
            or any(type(label) is not int for label in labels)
            or set(labels) != {0, 1}
        ):
            raise ConfigurationError("validation.allowed_labels doit contenir exactement 0 et 1")

        self.required_columns = tuple(columns)
        self.target = target
        self.max_missing_ratio = float(ratio)
        self.column_types = column_types
        self.allowed_labels = tuple(labels)
        self.settings = settings

    @staticmethod
    def _matches_type(series: pd.Series, kind: str) -> bool:
        values = series.dropna()
        if values.empty:
            return True
        if kind == "string":
            return ptypes.infer_dtype(values, skipna=True) == "string"
        if kind == "integer":
            return ptypes.is_integer_dtype(series.dtype)
        if kind == "boolean":
            return ptypes.is_bool_dtype(series.dtype)
        return (
            ptypes.is_numeric_dtype(series.dtype)
            and not ptypes.is_bool_dtype(series.dtype)
            and not ptypes.is_complex_dtype(series.dtype)
        )

    def validate(self, dataframe: pd.DataFrame) -> None:
        """Return None on success; raise DatasetValidationError on invalid data."""
        if not isinstance(dataframe, pd.DataFrame):
            raise DatasetValidationError("Un DataFrame pandas est requis")
        if not dataframe.columns.is_unique:
            raise DatasetValidationError("Noms de colonnes dupliqués")
        missing = [col for col in self.required_columns if col not in dataframe.columns]
        if missing:
            raise DatasetValidationError(f"Colonnes obligatoires absentes: {missing}")
        if dataframe.empty:
            raise DatasetValidationError("Dataset vide")

        for col in self.required_columns:
            series = dataframe[col]
            missing_count = int(series.isna().sum())
            limit = 0.0 if col in {"URL", self.target} else self.max_missing_ratio
            ratio = missing_count / len(dataframe)
            if ratio > limit:
                raise DatasetValidationError(
                    f"Colonne {col}: valeurs manquantes {missing_count}/{len(dataframe)} "
                    f"({ratio:.6f}), seuil {limit:.6f}"
                )
            kind = self.column_types.get(col)
            if kind is not None and not self._matches_type(series, kind):
                raise DatasetValidationError(
                    f"Colonne {col}: type attendu {kind}, reçu {series.dtype}"
                )
            if ptypes.is_numeric_dtype(series.dtype):
                infinite = int(series.isin([float("inf"), float("-inf")]).sum())
                if infinite:
                    raise DatasetValidationError(f"Colonne {col}: {infinite} valeur(s) infinie(s)")

        empty_urls = int(dataframe["URL"].str.strip().eq("").sum())
        if empty_urls:
            raise DatasetValidationError(f"Colonne URL: {empty_urls} URL vide(s)")
        invalid_labels = int((~dataframe[self.target].isin(self.allowed_labels)).sum())
        if invalid_labels:
            raise DatasetValidationError(
                f"Colonne {self.target}: {invalid_labels} label(s) hors de 0 et 1"
            )

        if self.settings.dataset_version == "v1":
            self.validate_partitions(dataframe)

    def validate_partitions(self, dataframe: pd.DataFrame) -> None:
        """Check the frozen C1 v1 split and provenance invariants."""
        if not {"source", "group", "split"}.issubset(dataframe.columns):
            raise DatasetValidationError("Colonnes source/group/split obligatoires en v1")
        for column in ("source", "group", "split"):
            values = dataframe[column]
            if (
                values.isna().any()
                or not self._matches_type(values, "string")
                or values.str.strip().eq("").any()
            ):
                raise DatasetValidationError(f"Colonne {column}: valeurs invalides")
        if not dataframe["URL"].is_unique:
            raise DatasetValidationError("URL dupliquées ou labels contradictoires en v1")
        if set(dataframe["split"]) != {"train", "validation", "test"}:
            raise DatasetValidationError("Partitions v1 invalides")
        if set(dataframe["source"]) != {"PhiUSIIL", "ISCX", "OWS", "LegitPhish"}:
            raise DatasetValidationError("Sources v1 invalides")
        if dataframe.groupby("group")["split"].nunique().gt(1).any():
            raise DatasetValidationError("Fuite de groupes entre partitions v1")
        if dataframe.groupby("split")[self.target].nunique().ne(2).any():
            raise DatasetValidationError("Chaque partition v1 doit contenir les deux labels")
        for column, expected in (
            ("split", self.settings.expected_split_counts),
            ("source", self.settings.expected_source_counts),
        ):
            if expected is not None and dataframe[column].value_counts().to_dict() != expected:
                raise DatasetValidationError(f"Effectifs v1 invalides pour {column}")
