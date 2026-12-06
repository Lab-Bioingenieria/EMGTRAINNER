from __future__ import annotations

import numpy as np


def build_cnn1d(window: int, channels: int, n_classes: int):
    """CNN-1D de la Fig. 12 y la Tabla 10 del paper."""
    from tensorflow.keras import Input, Sequential
    from tensorflow.keras.layers import (
        Activation,
        BatchNormalization,
        Conv1D,
        Dense,
        Dropout,
        Flatten,
        MaxPooling1D,
    )
    from tensorflow.keras.regularizers import l2

    reg = l2(1e-3)
    model = Sequential(
        [
            Input(shape=(window, channels)),
            Conv1D(64, 3, padding="same", kernel_regularizer=reg),
            BatchNormalization(),
            Activation("relu"),
            MaxPooling1D(2),
            Dropout(0.3),
            Conv1D(128, 3, padding="same", kernel_regularizer=reg),
            BatchNormalization(),
            Activation("relu"),
            MaxPooling1D(2),
            Dropout(0.4),
            Flatten(),
            Dense(128, kernel_regularizer=reg),
            BatchNormalization(),
            Activation("relu"),
            Dropout(0.5),
            Dense(64, activation="relu", kernel_regularizer=reg),
            Dense(n_classes, activation="softmax"),
        ]
    )
    model.compile(optimizer="adam", loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    return model


def train_cnn1d(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
    n_classes: int,
    class_weight: dict[int, float] | None = None,
    epochs: int = 60,
    batch_size: int = 64,
    seed: int = 0,
):
    import tensorflow as tf
    from tensorflow.keras.callbacks import EarlyStopping, ReduceLROnPlateau

    tf.keras.backend.clear_session()
    tf.keras.utils.set_random_seed(seed)
    model = build_cnn1d(X_train.shape[1], X_train.shape[2], n_classes)
    model.fit(
        X_train,
        y_train,
        validation_data=(X_val, y_val),
        epochs=epochs,
        batch_size=batch_size,
        class_weight=class_weight,
        callbacks=[
            EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True),
            ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=4, min_lr=1e-5),
        ],
        verbose=0,
    )
    return model


def predict_classes(model, X: np.ndarray) -> np.ndarray:
    return np.argmax(model.predict(X, verbose=0), axis=1)
