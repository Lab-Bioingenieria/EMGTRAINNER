from __future__ import annotations

from typing import Iterator

import numpy as np
from sklearn.model_selection import GroupKFold, train_test_split


def random_window_split(n: int, test_size: float = 0.2, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    train, test = train_test_split(np.arange(n), test_size=test_size, random_state=seed)
    return train, test


def group_folds(groups: np.ndarray, folds: int = 5, seed: int = 0) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Pliegues sin ningun grupo (participante o bloque) en ambos lados."""
    kfold = GroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    yield from kfold.split(np.zeros(len(groups)), groups=groups)


def hold_out_groups(
    train_idx: np.ndarray, groups: np.ndarray, fraction: float = 0.15, seed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Reserva una fraccion de los grupos de entrenamiento para validacion."""
    ids = np.unique(groups[train_idx])
    rng = np.random.default_rng(seed)
    rng.shuffle(ids)
    val_ids = set(ids[: max(1, round(len(ids) * fraction))])
    in_val = np.array([g in val_ids for g in groups[train_idx]])
    return train_idx[~in_val], train_idx[in_val]
