from __future__ import annotations

import numpy as np
import pandas as pd

from .data import EMG, LoadInfo

REST = "Reposo"


def _q(values) -> dict:
    v = np.asarray(values, dtype=float)
    v = v[~np.isnan(v)]
    if len(v) == 0:
        return {"median": None, "q1": None, "q3": None}
    return {"median": float(np.median(v)), "q1": float(np.percentile(v, 25)), "q3": float(np.percentile(v, 75))}


def repeated_fraction(values: np.ndarray) -> float:
    """Fraccion de muestras consecutivas que repiten exactamente el valor anterior."""
    return float(np.mean(values[1:] == values[:-1])) if len(values) > 1 else float("nan")


def cohens_d(gesture: np.ndarray, rest: np.ndarray) -> float:
    if len(gesture) < 2 or len(rest) < 2:
        return float("nan")
    pooled = np.sqrt(
        ((len(gesture) - 1) * gesture.var(ddof=1) + (len(rest) - 1) * rest.var(ddof=1)) / (len(gesture) + len(rest) - 2)
    )
    return float((gesture.mean() - rest.mean()) / pooled) if pooled > 0 else float("nan")


def session_effect_sizes(df: pd.DataFrame, channel: str) -> list[float]:
    """d de Cohen gesto-reposo por sesion, con la senal en escala logaritmica."""
    out = []
    for _, g in df.groupby("session"):
        x = np.log1p(np.clip(g[channel].to_numpy(float), 0, None))
        is_rest = (g["label"] == REST).to_numpy()
        out.append(cohens_d(x[~is_rest], x[is_rest]))
    return out


def dataset_summary(df: pd.DataFrame, info: LoadInfo) -> dict:
    sessions = df.groupby("participant")["age"].first()
    blocks = df.groupby("block").size()
    return {
        "files": info.files,
        "files_without_valid_rows": info.files_without_valid_rows,
        "sessions_valid": int(df["session"].nunique()),
        "participants": int(df["participant"].nunique()),
        "age": {"n": int(sessions.notna().sum()), "mean": float(sessions.mean()), "std": float(sessions.std())}
        if sessions.notna().any()
        else None,
        "rows_loaded": info.rows_loaded,
        "rows_excluded": info.rows_excluded,
        "rows_valid": info.rows_valid,
        "rows_per_label": df["label"].value_counts().to_dict(),
        "blocks": int(len(blocks)),
        "block_length_median": float(blocks.median()),
    }


def block_coverage(df: pd.DataFrame, window: int) -> dict:
    """Bloques que alcanzan una ventana de longitud `window`, por etiqueta y participante."""
    sizes = df.groupby("block").agg(n=("label", "size"), label=("label", "first"), participant=("participant", "first"))
    kept = sizes[sizes["n"] >= window]
    return {
        "window": window,
        "blocks_total": int(len(sizes)),
        "blocks_with_window": int(len(kept)),
        "participants": int(kept["participant"].nunique()),
        "per_label": kept["label"].value_counts().to_dict(),
    }


def signal_quality(df: pd.DataFrame, outlier_threshold: float = 30000) -> dict:
    out = {}
    for channel in EMG:
        repeated = [repeated_fraction(g[channel].to_numpy()) for _, g in df.groupby("session")]
        effect = session_effect_sizes(df, channel)
        sessions_max = df.groupby("session")[channel].max()
        out[channel] = {
            "repeated_fraction": _q(repeated),
            "sessions_over_threshold": int((sessions_max > outlier_threshold).sum()),
            "max_value": float(df[channel].max()),
            "cohens_d": _q(effect),
            "sessions_abs_d_over_0_5": int(np.sum(np.abs(np.array(effect)[~np.isnan(effect)]) > 0.5)),
        }
    return out
