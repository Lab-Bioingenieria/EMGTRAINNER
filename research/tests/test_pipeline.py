import numpy as np
import pandas as pd

from conftest import session_frame
from emg_audit.data import clean_session, load_sessions
from emg_audit.diagnostics import block_coverage, cohens_d, repeated_fraction, signal_quality
from emg_audit.splits import group_folds, hold_out_groups, random_window_split
from emg_audit.windows import make_windows


def test_cleaning_rules(tmp_path):
    raw = session_frame("X", extra_rows=True).rename(columns={"labels": "label"})
    clean = clean_session(raw)
    assert clean[["emg1", "emg2", "emg3"]].notna().all().all()
    assert (clean[["emg1", "emg2", "emg3"]] != 0).all().all()
    assert "Esférico" not in set(clean["label"])
    assert "Diagnostics" not in set(clean["label"])
    assert set(clean["label"]) == {"Reposo", "Abrir", "Cerrar"}


def test_load_counts(sessions_dir):
    df, info = load_sessions(str(sessions_dir))
    assert info.files == 6
    assert df["participant"].nunique() == 3
    assert df["session"].nunique() == 6
    assert info.rows_excluded == 6 * 60
    assert df["block"].nunique() == 6 * 5


def test_window_count_matches_equation_2(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    w = make_windows(df, window=40, stride=5)
    per_block = (60 - 40) // 5 + 1
    assert len(w) == df["block"].nunique() * per_block


def test_skip_and_legacy_range(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    blocks = df["block"].nunique()
    assert len(make_windows(df, 40, 5, skip=10)) == blocks * ((50 - 40) // 5 + 1)
    assert len(make_windows(df, 40, 5, legacy_range=True)) == blocks * len(range(0, 60 - 40, 5))


def test_windows_never_cross_labels_or_sessions(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    w = make_windows(df, 40, 5)
    assert len(set(zip(w.block, w.y, w.session))) == len(set(w.block))


def test_participant_folds_do_not_share_participants(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    w = make_windows(df, 40, 5)
    for train, test in group_folds(w.participant, folds=3):
        assert not set(w.participant[train]) & set(w.participant[test])
        tr, va = hold_out_groups(train, w.participant, 0.34)
        assert not set(w.participant[tr]) & set(w.participant[va])


def test_block_folds_do_not_share_blocks(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    w = make_windows(df, 40, 5)
    for train, test in group_folds(w.block, folds=5):
        assert not set(w.block[train]) & set(w.block[test])


def test_random_split_leaks_overlapping_windows(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    w = make_windows(df, 40, 5)
    train, test = random_window_split(len(w))
    train_blocks = set(w.block[train])
    assert np.mean([b in train_blocks for b in w.block[test]]) == 1.0


def test_repeated_fraction_and_effect_size():
    assert repeated_fraction(np.array([1, 1, 1, 2, 2])) == 0.75
    rng = np.random.default_rng(0)
    d = cohens_d(rng.normal(1, 1, 2000), rng.normal(0, 1, 2000))
    assert abs(d - 1) < 0.1


def test_signal_quality_flags_corrupt_values(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    df.loc[0, "emg1"] = 2.4e11
    quality = signal_quality(df)
    assert quality["emg1"]["sessions_over_threshold"] == 1
    assert quality["emg2"]["sessions_over_threshold"] == 0
    assert quality["emg1"]["max_value"] == 2.4e11


def test_block_coverage(sessions_dir):
    df, _ = load_sessions(str(sessions_dir))
    assert block_coverage(df, 40)["blocks_with_window"] == df["block"].nunique()
    assert block_coverage(df, 157)["blocks_with_window"] == 0
