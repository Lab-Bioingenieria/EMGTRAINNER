"""Copia las sesiones con los participantes reemplazados por 'Paciente N'.

Uso: python -m emg_audit.anonymize --src ../backend/storage/sessions --dst data/anonimizado
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import pandas as pd

from .data import participant_key, pseudonyms

KEEP = ["nombre", "edad", "emg1", "emg2", "emg3", "labels", "label"]


def anonymize(src: str, dst: str, drop_age: bool = False, seed: int = 0) -> dict[str, str]:
    files = sorted(glob.glob(os.path.join(src, "**", "*.csv"), recursive=True))
    keys = {f: participant_key(f, src) for f in files}
    names = pseudonyms(list(keys.values()), seed)
    counters: dict[str, int] = {}
    for path in files:
        who = names[keys[path]]
        df = pd.read_csv(path, encoding="latin1", dtype=str)
        df = df[[c for c in KEEP if c in df.columns]]
        if "nombre" in df.columns:
            df["nombre"] = who
        if drop_age and "edad" in df.columns:
            df = df.drop(columns="edad")
        counters[who] = counters.get(who, 0) + 1
        folder = os.path.join(dst, who)
        os.makedirs(folder, exist_ok=True)
        df.to_csv(os.path.join(folder, f"Sesion {counters[who]}.csv"), index=False, encoding="utf-8")
    return names


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--drop-age", action="store_true", help="omite tambien la columna edad")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--mapping-out", help="guarda la correspondencia real->Paciente N; mantenerla fuera del repositorio")
    args = ap.parse_args()
    names = anonymize(args.src, args.dst, args.drop_age, args.seed)
    if args.mapping_out:
        with open(args.mapping_out, "w", encoding="utf-8") as f:
            json.dump(names, f, ensure_ascii=False, indent=2)
    print(f"{len(names)} participantes anonimizados en {args.dst}")


if __name__ == "__main__":
    main()
