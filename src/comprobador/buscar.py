"""Busca en el catálogo del INE qué tabla corresponde a una frase.

`PorPalabras` es la referencia sin IA (BM25). El buscador semántico tiene que mejorarla.
"""

import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

DATOS = Path(__file__).parents[2] / "datos"
CATALOGO = DATOS / "catalogo_ine.jsonl"
DESCRIPCIONES = DATOS / "operaciones_ine.json"
VACIAS = set(
    "a al ante con cual de del desde e el en entre es esta este ha han hay la las lo los mas me no "
    "nos o para pero por que se segun ser si sin sobre su sus tan un una uno unos y ya".split()
)


class Tabla(BaseModel):
    operacion: str
    nombre_operacion: str
    tabla: str
    ids: list[int]
    descripcion: str = ""  # de la operación, igual en todas sus tablas

    @property
    def texto(self) -> str:
        return f"{self.nombre_operacion}. {self.tabla}"

    @property
    def url(self) -> str:
        return f"https://www.ine.es/jaxiT3/Tabla.htm?t={max(self.ids)}"


class Buscador(Protocol):
    def buscar(self, frase: str, k: int = 10) -> list[Tabla]: ...


def cargar_catalogo(ruta: Path = CATALOGO) -> list[Tabla]:
    descripciones = json.loads(DESCRIPCIONES.read_text(encoding="utf-8"))
    with ruta.open(encoding="utf-8") as f:
        tablas = [Tabla.model_validate_json(linea) for linea in f]
    for t in tablas:
        t.descripcion = descripciones.get(t.operacion, "")
    return tablas


def palabras(texto: str) -> list[str]:
    """Minúsculas, sin tildes ni palabras vacías, y con la raíz aproximada (6 letras)."""
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [re.sub(r"(?:es|s)$", "", p)[:6] for p in re.findall(r"[a-z]+", t) if p not in VACIAS]


class PorPalabras:
    """BM25 con los parámetros habituales."""

    def __init__(
        self, tablas: list[Tabla], k1: float = 1.5, b: float = 0.75, descripcion: bool = False
    ):
        self.tablas, self.k1, self.b = tablas, k1, b
        self.docs = [
            Counter(palabras(f"{t.texto} {t.descripcion if descripcion else ''}")) for t in tablas
        ]
        self.largos = [sum(d.values()) for d in self.docs]
        self.media = sum(self.largos) / len(self.largos)
        presentes = Counter(p for d in self.docs for p in d)
        n = len(tablas)
        self.idf = {p: math.log(1 + (n - c + 0.5) / (c + 0.5)) for p, c in presentes.items()}

    def buscar(self, frase: str, k: int = 10) -> list[Tabla]:
        consulta = [p for p in set(palabras(frase)) if p in self.idf]
        puntos = []
        for i, (doc, largo) in enumerate(zip(self.docs, self.largos, strict=True)):
            freno = self.k1 * (1 - self.b + self.b * largo / self.media)
            p = sum(
                self.idf[q] * doc[q] * (self.k1 + 1) / (doc[q] + freno)
                for q in consulta
                if q in doc
            )
            if p:
                puntos.append((-p, i))
        return [self.tablas[i] for _, i in sorted(puntos)[:k]]


def es_buena(tabla: Tabla, validas: dict[str, str]) -> bool:
    patron = validas.get(tabla.operacion)
    return patron is not None and re.search(patron, tabla.tabla, re.I) is not None


def medir(buscador: Buscador, casos: list[dict], k: int = 10) -> list[dict]:
    """Por caso, la posición de la primera tabla válida (None si no sale entre las k)."""
    filas = []
    for c in casos:
        hallado = buscador.buscar(c["frase"], k)
        puesto = next((i for i, t in enumerate(hallado, 1) if es_buena(t, c["tablas"])), None)
        filas.append({"id": c["id"], "frase": c["frase"], "puesto": puesto, "hallado": hallado})
    return filas


def leer_casos(ruta: Path, parte: str) -> list[dict]:
    with ruta.open(encoding="utf-8") as f:
        return [c for c in map(json.loads, f) if c["parte"] == parte]
