import numpy as np
import pandas as pd
import pytest

REAL_NAMES = ["Maria Lopez", "Juan Perez", "Ana Torres"]
LABELS = ["Esferico", "Rest", "Abrir", "Rest", "Cerrar", "Rest"]


def session_frame(name: str, block_len: int = 60, seed: int = 0, extra_rows: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for label in LABELS:
        base = 500 if label == "Rest" else 900
        for _ in range(block_len):
            rows.append([name, 25, *rng.normal(base, 20, 3).round(0), label])
    df = pd.DataFrame(rows, columns=["nombre", "edad", "emg1", "emg2", "emg3", "labels"])
    if extra_rows:
        df.loc[3, "emg2"] = np.nan
        df.loc[5, "emg1"] = 0
        df.loc[7, "labels"] = "Diagnostics"
    return df


@pytest.fixture
def sessions_dir(tmp_path):
    root = tmp_path / "sessions"
    for i, name in enumerate(REAL_NAMES):
        folder = root / name
        folder.mkdir(parents=True)
        for s in range(2):
            session_frame(name, seed=10 * i + s).to_csv(folder / f"session_2026010{s}_120000.csv", index=False, encoding="latin1")
    return root
