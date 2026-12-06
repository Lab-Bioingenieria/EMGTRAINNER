"""Evaluacion sin fuga de datos (Sec. 5.4.2, Tabla 11): particion aleatoria por ventana,
por bloque y por participante, con CNN-1D, LDA y bosque aleatorio, mas la tarea binaria
gesto-reposo.

Uso: python -m emg_audit.audit --root data/anonimizado --out outputs
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from .baselines import make_baseline, window_features
from .data import load_sessions
from .diagnostics import REST
from .metrics import balanced_class_weights, evaluate, summarize
from .model import predict_classes, train_cnn1d
from .splits import group_folds, hold_out_groups, random_window_split
from .windows import Windows, make_windows


def _fit_predict(name, X, y, tr, va, te, n_classes, epochs, seed):
    if name == "cnn":
        model = train_cnn1d(
            X[tr], y[tr], X[va], y[va], n_classes, balanced_class_weights(y[tr], n_classes), epochs=epochs, seed=seed
        )
        return predict_classes(model, X[te])
    model = make_baseline(name, seed)
    feats = window_features(X)
    model.fit(feats[tr], y[tr])
    return model.predict(feats[te])


def _splits(scheme: str, w: Windows, folds: int, seed: int):
    n = len(w)
    if scheme == "aleatoria":
        train, test = random_window_split(n, 0.2, 42)
        rng = np.random.default_rng(seed)
        perm = rng.permutation(train)
        cut = int(len(perm) * 0.15)
        yield perm[cut:], perm[:cut], test
        return
    groups = w.block if scheme == "bloque" else w.participant
    for train, test in group_folds(groups, folds, seed):
        tr, va = hold_out_groups(train, groups, 0.15, seed)
        yield tr, va, test


def evaluate_scheme(name, scheme, w, y, n_classes, folds, epochs, seed) -> dict:
    results = []
    for tr, va, te in _splits(scheme, w, folds, seed):
        pred = _fit_predict(name, w.X, y, tr, va, te, n_classes, epochs, seed)
        results.append(evaluate(y[te], pred, n_classes))
    return summarize(results)


def run(root, window=40, stride=5, skip=10, folds=5, epochs=60, models=("cnn", "lda", "rf"), binary=True, seed=0) -> dict:
    df, _ = load_sessions(root, seed)
    w = make_windows(df, window, stride, skip)
    classes = sorted(set(map(str, w.y)))
    y = np.array([classes.index(label) for label in w.y])
    report = {"window": window, "stride": stride, "skip": skip, "windows": len(y), "classes": classes, "multiclass": {}, "binary": {}}
    for scheme in ("aleatoria", "bloque", "participante"):
        for name in models:
            report["multiclass"][f"{scheme}/{name}"] = evaluate_scheme(name, scheme, w, y, len(classes), folds, epochs, seed)
    if binary:
        yb = (w.y != REST).astype(int)
        for name in models:
            report["binary"][f"participante/{name}"] = evaluate_scheme(name, "participante", w, yb, 2, folds, epochs, seed)
    return report


def to_markdown(report: dict) -> str:
    lines = ["| Esquema / modelo | Exactitud | F1 macro |", "| --- | --- | --- |"]
    for section in ("multiclass", "binary"):
        for key, r in report[section].items():
            tag = key if section == "multiclass" else f"binaria {key}"
            lines.append(
                f"| {tag} | {r['accuracy']['mean']:.3f} ± {r['accuracy']['std']:.3f} "
                f"| {r['f1_macro']['mean']:.3f} ± {r['f1_macro']['std']:.3f} |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--window", type=int, default=40)
    ap.add_argument("--stride", type=int, default=5)
    ap.add_argument("--skip", type=int, default=10)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--models", default="cnn,lda,rf")
    ap.add_argument("--skip-binary", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    report = run(
        args.root, args.window, args.stride, args.skip, args.folds, args.epochs,
        tuple(args.models.split(",")), not args.skip_binary, args.seed,
    )
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "audit.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    table = to_markdown(report)
    with open(os.path.join(args.out, "audit.md"), "w", encoding="utf-8") as f:
        f.write(table)
    print(table)


if __name__ == "__main__":
    main()
