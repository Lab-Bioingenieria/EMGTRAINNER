"""Resumen del conjunto (Tabla 9) y diagnostico de la senal (Tabla 12, Sec. 5.4.3).

Uso: python -m emg_audit.signal_report --root data/anonimizado --out outputs
"""
from __future__ import annotations

import argparse
import json
import os

from .data import load_sessions
from .diagnostics import block_coverage, dataset_summary, signal_quality


def build(root: str, seed: int = 0) -> dict:
    df, info = load_sessions(root, seed)
    return {
        "dataset": dataset_summary(df, info),
        "coverage": {f"W{w}": block_coverage(df, w) for w in (157, 40)},
        "signal_quality": signal_quality(df),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    report = build(args.root, args.seed)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "signal_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
