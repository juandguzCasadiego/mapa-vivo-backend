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


def normalizar(imagen: np.ndarray) -> np.ndarray:
    """Mide cada capa respecto a lo habitual en su zona.

    La bruma y la luz cambian los colores de un lugar a otro. Sin este paso, los
    modelos confunden una zona clara con techos.
    """
    capas = indices(imagen)
    muestra = capas[:, ::4, ::4].reshape(len(capas), -1)
    bajo, medio, alto = np.percentile(muestra, [16, 50, 84], axis=1)
    escala = np.maximum((alto - bajo) / 2, 1e-4)
    return np.clip((capas - medio[:, None, None]) / escala[:, None, None], -20, 20).astype(np.float32)


def rasgos(capas: np.ndarray) -> np.ndarray:
    """Resume las capas normalizadas. Devuelve filas, columnas, rasgos."""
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
