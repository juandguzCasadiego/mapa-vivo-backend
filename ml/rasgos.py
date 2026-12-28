"""Convierte cada celda de 160 m en números para los modelos de tabla."""

import numpy as np
from scipy.ndimage import uniform_filter

from datos import CELDA_PX


def cociente(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a - b) / np.maximum(a + b, 1e-3)


def indices(imagen: np.ndarray) -> np.ndarray:
    azul, verde, rojo, nir, swir1, swir2 = imagen
    brillo = (azul + verde + rojo) / 3
    textura = np.sqrt(np.maximum(uniform_filter(brillo**2, 3) - uniform_filter(brillo, 3) ** 2, 0))
    extra = [
        cociente(nir, rojo),  # vegetación
        cociente(swir1, nir),  # construcción
        cociente(verde, swir1),  # agua
        cociente(swir1 + rojo, nir + azul),  # suelo desnudo
        brillo,
        textura,
    ]
    return np.concatenate([imagen, np.stack(extra)])


def rasgos(imagen: np.ndarray) -> np.ndarray:
    """Devuelve filas, columnas, rasgos."""
    capas = indices(imagen)
    canales, alto, ancho = capas.shape
    filas, columnas = alto // CELDA_PX, ancho // CELDA_PX
    bloques = capas.reshape(canales, filas, CELDA_PX, columnas, CELDA_PX).transpose(0, 1, 3, 2, 4)
    bloques = bloques.reshape(canales, filas, columnas, -1)
    media = bloques.mean(-1)
    p10, p90 = np.percentile(bloques, [10, 90], axis=-1)
    cerca = np.stack([uniform_filter(m, 3, mode="nearest") for m in media])
    lejos = np.stack([uniform_filter(m, 9, mode="nearest") for m in media])
    partes = [media, bloques.std(-1), p10, p90, bloques.max(-1), cerca, media - lejos]
    return np.concatenate(partes).transpose(1, 2, 0).astype(np.float32)
