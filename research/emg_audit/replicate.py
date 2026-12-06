"""Replica del resultado de la etapa de diseno (Sec. 5.4.1): W=157, S=5, particion
aleatoria por ventana 80/20 y conjunto de prueba usado tambien como validacion.

Uso: python -m emg_audit.replicate --root data/anonimizado --out outputs
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from .data import load_sessions
from .metrics import evaluate
from .model import predict_classes, train_cnn1d
from .splits import random_window_split
from .windows import make_windows


def run(root: str, window: int = 157, stride: int = 5, epochs: int = 60, batch_size: int = 64, seed: int = 0) -> dict:
    df, _ = load_sessions(root, seed)
    w = make_windows(df, window, stride, legacy_range=True)
    classes = sorted(set(map(str, w.y)))
    y = np.array([classes.index(label) for label in w.y])
    train, test = random_window_split(len(y), 0.2, 42)
    model = train_cnn1d(w.X[train], y[train], w.X[test], y[test], len(classes), epochs=epochs, batch_size=batch_size, seed=seed)
    result = evaluate(y[test], predict_classes(model, w.X[test]), len(classes))
    return {"windows": len(y), "classes": classes, "window": window, "stride": stride, **result}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    result = run(args.root, epochs=args.epochs, batch_size=args.batch_size, seed=args.seed)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "replicate.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"ventanas={result['windows']} clases={result['classes']}")
    print(f"exactitud={result['accuracy']:.3f} F1 ponderado={result['f1_weighted']:.3f} F1 macro={result['f1_macro']:.3f}")


if __name__ == "__main__":
    main()
