"""The four models, with the same way to train and predict."""

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

from datos import CELDA_PX

SEMILLA = 7
PARCHE_PX = CELDA_PX * 3


def modelos_de_tabla() -> dict:
    return {
        "Regresión logística": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=600, C=0.1, class_weight="balanced")
        ),
        "Bosque aleatorio": RandomForestClassifier(
            300, min_samples_leaf=3, class_weight="balanced_subsample", n_jobs=-1, random_state=SEMILLA
        ),
        "Árboles potenciados": HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.06, l2_regularization=1.0, class_weight="balanced", random_state=SEMILLA
        ),
    }


class Red(nn.Module):
    """Small convolutional network. It sees the cell and 160 m on each side."""

    def __init__(self, canales: int):
        super().__init__()

        def bloque(a: int, b: int) -> list[nn.Module]:
            return [nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(), nn.MaxPool2d(2)]

        self.capas = nn.Sequential(*bloque(canales, 24), *bloque(24, 48), *bloque(48, 96), nn.Conv2d(96, 96, 3, padding=1), nn.ReLU())
        self.salida = nn.Sequential(nn.Dropout(0.3), nn.Linear(192, 1))

    def forward(self, x):
        x = self.capas(x)
        return self.salida(torch.cat([x.mean((2, 3)), x.amax((2, 3))], 1)).squeeze(1)


class Parches:
    """Cuts the patches on the fly, to avoid storing millions of repeated pixels."""

    def __init__(self, imagenes: list[np.ndarray]):
        borde = CELDA_PX
        self.imagenes = [np.pad(i, ((0, 0), (borde, borde), (borde, borde)), mode="reflect") for i in imagenes]

    def tomar(self, indices: np.ndarray) -> np.ndarray:
        lote = np.empty((len(indices), self.imagenes[0].shape[0], PARCHE_PX, PARCHE_PX), np.float32)
        for k, (zona, fila, columna) in enumerate(indices):
            y, x = fila * CELDA_PX, columna * CELDA_PX
            lote[k] = self.imagenes[zona][:, y : y + PARCHE_PX, x : x + PARCHE_PX]
        return lote


class RedEntrenada:
    def __init__(self, parches: Parches, epocas: int = 6, lote: int = 128):
        self.parches, self.epocas, self.lote = parches, epocas, lote

    def fit(self, donde, y, donde_control, y_control):
        torch.manual_seed(SEMILLA)
        azar = np.random.default_rng(SEMILLA)
        muestra = self.parches.tomar(donde[azar.choice(len(donde), min(2000, len(donde)), replace=False)])
        self.media = muestra.mean((0, 2, 3), keepdims=True)
        self.desvio = muestra.std((0, 2, 3), keepdims=True) + 1e-6
        self.red = Red(muestra.shape[1])
        optimizador = torch.optim.AdamW(self.red.parameters(), lr=2e-3, weight_decay=1e-3)
        pasos = self.epocas * int(np.ceil(len(donde) / self.lote))
        ritmo = torch.optim.lr_scheduler.OneCycleLR(optimizador, 4e-3, total_steps=pasos)
        peso = torch.tensor(float((y == 0).sum() / max(1, (y == 1).sum())) ** 0.5)
        perdida = nn.BCEWithLogitsLoss(pos_weight=peso)
        mejor, guardado = -1.0, None
        for _ in range(self.epocas):
            self.red.train()
            orden = azar.permutation(len(donde))
            for i in range(0, len(orden), self.lote):
                elegidos = orden[i : i + self.lote]
                x = self._tensor(donde[elegidos])
                # A settlement does not change if the image is rotated or mirrored.
                x = torch.rot90(x, int(azar.integers(4)), (2, 3))
                if azar.random() < 0.5:
                    x = torch.flip(x, (3,))
                optimizador.zero_grad()
                perdida(self.red(x), torch.from_numpy(y[elegidos].astype(np.float32))).backward()
                optimizador.step()
                ritmo.step()
            puntaje = average_precision_score(y_control, self.predict(donde_control))
            if puntaje > mejor:
                mejor = puntaje
                guardado = {k: v.clone() for k, v in self.red.state_dict().items()}
        self.red.load_state_dict(guardado)
        return self

    def _tensor(self, indices):
        return torch.from_numpy((self.parches.tomar(indices) - self.media) / self.desvio)

    @torch.no_grad()
    def predict(self, donde) -> np.ndarray:
        self.red.eval()
        partes = [torch.sigmoid(self.red(self._tensor(donde[i : i + 512]))).numpy() for i in range(0, len(donde), 512)]
        return np.concatenate(partes)


def mejor_umbral(y: np.ndarray, p: np.ndarray) -> float:
    precision, cobertura, cortes = precision_recall_curve(y, p)
    f1 = 2 * precision * cobertura / np.maximum(precision + cobertura, 1e-9)
    return float(cortes[np.argmax(f1[:-1])])


def calibrar(y: np.ndarray, p: np.ndarray) -> IsotonicRegression:
    """Turns the model score into the real frequency of settlements in the control areas."""
    return IsotonicRegression(y_min=0, y_max=1, out_of_bounds="clip").fit(p, y)


def umbral_preciso(y: np.ndarray, p: np.ndarray, precision_minima: float) -> float:
    """The threshold that finds the most settlements without falling below the requested precision."""
    precision, _, cortes = precision_recall_curve(y, p)
    sirven = np.flatnonzero(precision[:-1] >= precision_minima)
    return float(cortes[sirven[0]]) if len(sirven) else mejor_umbral(y, p)
