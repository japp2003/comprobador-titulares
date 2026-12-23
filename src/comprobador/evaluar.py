"""Métricas de un fichero de predicciones contra los titulares etiquetados."""

from collections import Counter
from math import sqrt

from .modelos import Veredicto


def wilson(aciertos: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        raise ValueError("No hay casos")
    p = aciertos / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    radio = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centro - radio, centro + radio


def metricas(reales: dict[str, str], predichos: dict[str, str]) -> dict:
    """Un titular sin predicción cuenta como fallo; una predicción de más es un error."""
    if sobran := predichos.keys() - reales.keys():
        raise ValueError(f"Predicciones con id desconocido: {sorted(sobran)}")
    pares = Counter((r, predichos.get(i, "sin_respuesta")) for i, r in reales.items())
    n = len(reales)
    aciertos = sum(c for (r, p), c in pares.items() if r == p)
    f1 = {}
    for v in Veredicto:
        vp = pares[v, v]
        total = sum(c for (r, _), c in pares.items() if r == v)
        total += sum(c for (_, p), c in pares.items() if p == v)
        f1[v.value] = 2 * vp / total if total else 0.0
    return {
        "n": n,
        "acierto": aciertos / n,
        "ic95": wilson(aciertos, n),
        "f1_macro": sum(f1.values()) / len(f1),
        "f1": f1,
        "base_mayoritaria": max(Counter(reales.values()).values()) / n,
        "confusion": {f"{r} -> {p}": c for (r, p), c in sorted(pares.items())},
    }
