import os
import re

from conftest import REAL_NAMES
from emg_audit.anonymize import anonymize
from emg_audit.data import load_sessions


def _all_text(root):
    chunks = []
    for folder, dirs, files in os.walk(root):
        chunks += [folder, *dirs, *files]
        for f in files:
            with open(os.path.join(folder, f), encoding="utf-8") as fh:
                chunks.append(fh.read())
    return "\n".join(chunks)


def test_output_has_no_real_names(sessions_dir, tmp_path):
    dst = tmp_path / "anon"
    names = anonymize(str(sessions_dir), str(dst), seed=3)
    text = _all_text(dst)
    for real in REAL_NAMES:
        assert real not in text
        assert real.split()[0] not in text
    assert set(names.values()) == {"Paciente 1", "Paciente 2", "Paciente 3"}


def test_nombre_column_is_pseudonym(sessions_dir, tmp_path):
    dst = tmp_path / "anon"
    anonymize(str(sessions_dir), str(dst))
    for folder in os.listdir(dst):
        for f in os.listdir(dst / folder):
            with open(dst / folder / f, encoding="utf-8") as fh:
                rows = fh.read().splitlines()[1:]
            assert all(r.split(",")[0] == folder for r in rows)


def test_loader_never_exposes_real_names(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    assert all(re.fullmatch(r"Paciente \d", p) for p in df["participant"].unique())
    assert all(s.startswith("Paciente ") for s in df["session"].unique())


def test_drop_age(sessions_dir, tmp_path):
    dst = tmp_path / "anon"
    anonymize(str(sessions_dir), str(dst), drop_age=True)
    first = next(iter(dst.rglob("*.csv")))
    assert "edad" not in first.read_text(encoding="utf-8").splitlines()[0]


def test_anonymized_dataset_loads_identically(sessions_dir, tmp_path):
    dst = tmp_path / "anon"
    anonymize(str(sessions_dir), str(dst))
    original, _ = load_sessions(str(sessions_dir))
    again, _ = load_sessions(str(dst))
    assert len(original) == len(again)
    assert original["label"].value_counts().to_dict() == again["label"].value_counts().to_dict()
