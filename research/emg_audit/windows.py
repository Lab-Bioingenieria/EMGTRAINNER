from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import Z


@dataclass
class Windows:
    X: np.ndarray
    y: np.ndarray
    participant: np.ndarray
    session: np.ndarray
    block: np.ndarray

    def __len__(self) -> int:
        return len(self.y)


def make_windows(
    df: pd.DataFrame,
    window: int,
    stride: int,
    skip: int = 0,
    legacy_range: bool = False,
    channels: list[str] = Z,
) -> Windows:
    """Ventanas dentro de cada bloque continuo, nunca entre dos etiquetas ni dos sesiones.

    Por defecto el numero de ventanas por bloque es floor((L - W) / S) + 1 (Ec. 2).
    legacy_range=True reproduce el bucle range(0, L - W, S) del cuaderno de diseno, que
    descarta la ultima ventana, y no aplica skip.
    """
    xs, ys, ps, ss, bs = [], [], [], [], []
    for block, g in df.groupby("block", sort=False):
        a = g[channels].to_numpy(float)
        if not legacy_range:
            a = a[skip:]
        n = len(a)
        if n < window:
            continue
        starts = np.arange(0, n - window, stride) if legacy_range else np.arange(0, n - window + 1, stride)
        if len(starts) == 0:
            continue
        xs.append(a[starts[:, None] + np.arange(window)])
        k = len(starts)
        ys += [g["label"].iloc[0]] * k
        ps += [g["participant"].iloc[0]] * k
        ss += [g["session"].iloc[0]] * k
        bs += [block] * k
    if not xs:
        return Windows(np.empty((0, window, len(channels))), *(np.array([]) for _ in range(4)))
    return Windows(np.concatenate(xs), np.array(ys), np.array(ps), np.array(ss), np.array(bs))
