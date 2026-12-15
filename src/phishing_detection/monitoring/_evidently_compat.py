"""Compatibilité Evidently 0.7.23 / pandas 3.

Evidently 0.7.23 (dernière version publiée) importe `infer_dtype_from_object`, une fonction
interne retirée de pandas 3. Le projet impose pandas >= 3.1 : on remet la fonction avant
d'importer Evidently. À supprimer dès qu'une version d'Evidently compatible avec pandas 3 sort.
"""

import numpy as np
import pandas.core.dtypes.common as pandas_common


def _infer_dtype_from_object(dtype: object) -> type:
    """Équivalent minimal de l'ancienne fonction pandas : renvoie le type NumPy du dtype."""
    return np.dtype(dtype).type  # type: ignore[arg-type]


if not hasattr(pandas_common, "infer_dtype_from_object"):
    pandas_common.infer_dtype_from_object = _infer_dtype_from_object  # type: ignore[attr-defined]
