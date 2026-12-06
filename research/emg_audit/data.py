from __future__ import annotations

import glob
import os
import random
import re
import unicodedata
from dataclasses import dataclass

import numpy as np
import pandas as pd

EMG = ["emg1", "emg2", "emg3"]
Z = ["z1", "z2", "z3"]
PSEUDONYM = re.compile(r"Paciente \d+")
PREFIX = {
    "abr": "Abrir",
    "cer": "Cerrar",
    "lik": "Like",
    "apu": "Apuntar",
    "pin": "Pinza",
    "cil": "Cilíndrico",
    "esf": "Esférico",
    "res": "Reposo",
    "rep": "Reposo",
}


@dataclass
class LoadInfo:
    files: int
    files_without_valid_rows: int
    rows_loaded: int
    rows_valid: int

    @property
    def rows_excluded(self) -> int:
        return self.rows_loaded - self.rows_valid


def canonical_label(raw: object) -> str | None:
    """Etiqueta canonica; None para registros de diagnostico."""
    key = unicodedata.normalize("NFKD", str(raw)).encode("ascii", "ignore").decode().lower().strip()
    if key.startswith("diag"):
        return None
    return PREFIX.get(key[:3], str(raw).strip())


def participant_key(path: str, root: str) -> str:
    parts = os.path.relpath(path, root).split(os.sep)
    return parts[0] if len(parts) > 1 else os.path.splitext(parts[0])[0]


def pseudonyms(keys: list[str], seed: int = 0) -> dict[str, str]:
    """Asigna 'Paciente N' en orden aleatorio, para que el orden alfabetico no se recupere."""
    keys = sorted(set(keys))
    if all(PSEUDONYM.fullmatch(k) for k in keys):
        return {k: k for k in keys}
    order = list(range(1, len(keys) + 1))
    random.Random(seed).shuffle(order)
    return {k: f"Paciente {n}" for k, n in zip(keys, order)}


def read_session(path: str) -> pd.DataFrame | None:
    df = pd.read_csv(path, encoding="latin1")
    df = df.rename(columns={"labels": "label"})
    if df.empty or "label" not in df.columns or not set(EMG) <= set(df.columns):
        return None
    return df


def clean_session(df: pd.DataFrame) -> pd.DataFrame:
    """Reglas de depuracion de la Sec. 5.2, en el mismo orden que el paper."""
    df = df.copy()
    df[EMG] = df[EMG].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=EMG)
    df = df[~(df[EMG] == 0).any(axis=1)]
    df["label"] = df["label"].map(canonical_label)
    df = df.dropna(subset=["label"])
    block = (df["label"] != df["label"].shift()).cumsum()
    tutorial = block[df["label"] == "Esférico"]
    if not tutorial.empty:
        df = df[block != tutorial.iloc[0]]
    return df


def load_sessions(root: str, seed: int = 0) -> tuple[pd.DataFrame, LoadInfo]:
    files = sorted(glob.glob(os.path.join(root, "**", "*.csv"), recursive=True))
    keys = [participant_key(f, root) for f in files]
    names = pseudonyms(keys, seed)
    counters: dict[str, int] = {}
    frames, loaded, empty = [], 0, 0
    for path, key in zip(files, keys):
        raw = read_session(path)
        if raw is None:
            empty += 1
            continue
        loaded += len(raw)
        df = clean_session(raw)
        if df.empty:
            empty += 1
            continue
        who = names[key]
        counters[who] = counters.get(who, 0) + 1
        age = pd.to_numeric(raw["edad"], errors="coerce").dropna().iloc[:1] if "edad" in raw else []
        out = df[["label", *EMG]].reset_index(drop=True)
        out.insert(0, "session", f"{who}/S{counters[who]}")
        out.insert(0, "participant", who)
        out["age"] = float(age.iloc[0]) if len(age) else np.nan
        for c, z in zip(EMG, Z):
            out[z] = (out[c] - out[c].mean()) / (out[c].std() + 1e-8)
        frames.append(out)
    if not frames:
        raise ValueError(f"No hay sesiones validas en {root}")
    data = pd.concat(frames, ignore_index=True)
    change = (data["label"] != data["label"].shift()) | (data["session"] != data["session"].shift())
    data["block"] = change.cumsum()
    return data, LoadInfo(len(files), empty, loaded, len(data))
