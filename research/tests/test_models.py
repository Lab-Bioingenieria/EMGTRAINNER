import numpy as np
import pytest

from emg_audit.baselines import make_baseline, window_features
from emg_audit.metrics import balanced_class_weights, evaluate, summarize


def test_window_features_shape_and_slope():
    t = np.arange(40, dtype=float)
    X = np.stack([2 * t, np.zeros(40), -t], axis=1)[None]
    f = window_features(X)
    assert f.shape == (1, 12)
    assert np.allclose(f[0, 9:], [2, 0, -1])


@pytest.mark.parametrize("name", ["lda", "rf"])
def test_baselines_learn_separable_data(name):
    rng = np.random.default_rng(0)
    X = np.concatenate([rng.normal(0, 1, (60, 40, 3)), rng.normal(3, 1, (60, 40, 3))])
    y = np.array([0] * 60 + [1] * 60)
    model = make_baseline(name).fit(window_features(X), y)
    assert (model.predict(window_features(X)) == y).mean() > 0.95


def test_metrics_and_weights():
    y = np.array([0, 0, 0, 1])
    assert evaluate(y, y, 2)["f1_macro"] == 1.0
    chance = evaluate(y, np.zeros(4, dtype=int), 2)
    assert chance["accuracy"] == 0.75 and chance["f1_macro"] < 0.5
    assert summarize([chance, chance])["accuracy"]["std"] == 0.0
    w = balanced_class_weights(y, 3)
    assert w[1] > w[0] and w[2] == 1.0


def test_cnn_matches_paper_architecture():
    pytest.importorskip("tensorflow")
    from emg_audit.model import build_cnn1d, train_cnn1d

    model = build_cnn1d(40, 3, 8)
    assert model.output_shape == (None, 8)
    kinds = [type(layer).__name__ for layer in model.layers]
    assert kinds.count("Conv1D") == 2 and kinds.count("Dense") == 3
    assert [layer.filters for layer in model.layers if type(layer).__name__ == "Conv1D"] == [64, 128]
    rng = np.random.default_rng(0)
    X = np.concatenate([rng.normal(0, 1, (80, 40, 3)), rng.normal(3, 1, (80, 40, 3))]).astype("float32")
    y = np.array([0] * 80 + [1] * 80)
    trained = train_cnn1d(X, y, X, y, 8, epochs=3)
    assert trained.predict(X[:2], verbose=0).shape == (2, 8)
