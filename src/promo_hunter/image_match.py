"""OPTIONEEL: productherkenning via afbeelding (Keras/TensorFlow). Nog niet getest met echte data.

Idee: MobileNetV2-embeddings van referentiefoto's per catalogusproduct; een gevonden
afbeelding wordt toegewezen aan het product met de hoogste cosine-similariteit.
Installeren met:  pip install "promo-hunter[image]"
"""
from __future__ import annotations

import numpy as np


class ImageMatcher:
    def __init__(self):
        from keras.applications import MobileNetV2  # lazy: zware dependency
        self._model = MobileNetV2(include_top=False, pooling="avg", weights="imagenet")
        self._refs: dict[str, np.ndarray] = {}

    def _embed(self, img: np.ndarray) -> np.ndarray:
        from keras.applications.mobilenet_v2 import preprocess_input
        from keras.preprocessing.image import smart_resize
        x = preprocess_input(smart_resize(img, (224, 224))[None].astype("float32"))
        v = self._model.predict(x, verbose=0)[0]
        return v / (np.linalg.norm(v) + 1e-9)

    def add_reference(self, naam: str, img: np.ndarray) -> None:
        self._refs[naam] = self._embed(img)

    def match(self, img: np.ndarray, min_score: float = 0.7) -> tuple[str, float] | None:
        v = self._embed(img)
        naam, score = max(((n, float(v @ r)) for n, r in self._refs.items()), key=lambda t: t[1])
        return (naam, score) if score >= min_score else None
