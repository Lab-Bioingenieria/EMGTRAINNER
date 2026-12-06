from __future__ import annotations

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.ensemble import RandomForestClassifier


def window_features(X: np.ndarray) -> np.ndarray:
    """Media, desviacion estandar, longitud de onda y pendiente por canal (Sec. 5.4.2)."""
    t = np.arange(X.shape[1], dtype=float)
    t -= t.mean()
    slope = np.einsum("t,ntc->nc", t, X) / np.sum(t**2)
    waveform = np.abs(np.diff(X, axis=1)).sum(axis=1)
    return np.concatenate([X.mean(axis=1), X.std(axis=1), waveform, slope], axis=1)


def make_baseline(name: str, seed: int = 0):
    if name == "lda":
        return LinearDiscriminantAnalysis()
    if name == "rf":
        return RandomForestClassifier(n_estimators=200, class_weight="balanced", n_jobs=-1, random_state=seed)
    raise ValueError(f"Linea base desconocida: {name}")
