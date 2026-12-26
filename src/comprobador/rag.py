"""Buscador semántico del catálogo del INE con LangChain, Ollama y pgvector.

sh scripts/base_datos.sh arrancar
python -m comprobador.rag          # convierte tablas y cifras en vectores
python -m comprobador.rag falta    # solo si faltan o están a medias (lo usa Docker)
"""

import json
import os
import sys
from pathlib import Path

from langchain_ollama import OllamaEmbeddings
from langchain_postgres import PGEngine, PGVectorStore
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from .buscar import Tabla, cargar_catalogo
from .conceptos import PESO_DETALLE, Concepto, cargar
from .extraer import SERVIDOR

SOCKET = Path.home() / ".comprobador"
BASE_DATOS = os.environ.get("COMPROBADOR_BD", f"postgresql+psycopg:///comprobador?host={SOCKET}")
MODELO = os.environ.get("COMPROBADOR_VECTORES", "bge-m3")
DIMENSIONES = 1024
TABLA = "catalogo_ine"
TABLA_CONCEPTOS = "conceptos_ine"
PESO_DESCRIPCION = 0.3


def _vectores() -> OllamaEmbeddings:
    return OllamaEmbeddings(model=MODELO, base_url=SERVIDOR)


class Semantico:
    """Compara el significado de la frase con el de cada tabla (distancia del coseno)."""

    def __init__(self) -> None:
        self.almacen = PGVectorStore.create_sync(
            PGEngine.from_connection_string(BASE_DATOS), _vectores(), TABLA
        )

    def buscar(self, frase: str, k: int = 10) -> list[Tabla]:
        return [
            Tabla.model_validate(d.metadata) for d in self.almacen.similarity_search(frase, k=k)
        ]


def mezclar(tabla: list[float], operacion: list[float] | None) -> list[float]:
    """Suma al vector de la tabla el de la descripción de su operación.

    "Defunciones por causas" no menciona el cáncer, pero la descripción de la operación ayuda.
    Los vectores de bge-m3 ya vienen con longitud 1.
    """
    if operacion is None:
        return tabla
    p = PESO_DESCRIPCION
    return [(1 - p) * a + p * b for a, b in zip(tabla, operacion, strict=True)]


def indexar(tablas: list[Tabla], lote: int = 64) -> None:
    """Rehace la tabla de vectores desde cero."""
    vectores = _vectores()
    motor = PGEngine.from_connection_string(BASE_DATOS)
    motor.init_vectorstore_table(TABLA, DIMENSIONES, overwrite_existing=True)
    almacen = PGVectorStore.create_sync(motor, vectores, TABLA)
    descripciones = {t.operacion: t.descripcion for t in tablas if t.descripcion}
    por_operacion = dict(
        zip(descripciones, vectores.embed_documents(list(descripciones.values())), strict=True)
    )
    for i in range(0, len(tablas), lote):
        grupo = tablas[i : i + lote]
        propios = vectores.embed_documents([t.texto for t in grupo])
        almacen.add_embeddings(
            texts=[t.texto for t in grupo],
            embeddings=[
                mezclar(v, por_operacion.get(t.operacion))
                for t, v in zip(grupo, propios, strict=True)
            ],
            metadatas=[t.model_dump() for t in grupo],
        )
        print(f"\r{min(i + lote, len(tablas))}/{len(tablas)}", end="", flush=True)
    print()


class SemanticoConceptos:
    """Lo mismo, pero busca cifras concretas en vez de tablas."""

    def __init__(self) -> None:
        self.almacen = PGVectorStore.create_sync(
            PGEngine.from_connection_string(BASE_DATOS),
            _vectores(),
            TABLA_CONCEPTOS,
        )

    def buscar(self, frase: str, k: int = 10) -> list[Concepto]:
        """A igual parecido, antes la cifra más general."""
        puntuados = []
        for i, (d, distancia) in enumerate(
            self.almacen.similarity_search_with_score(frase, k=2 * k)
        ):
            c = Concepto.model_validate(d.metadata)
            puntuados.append((distancia + PESO_DETALLE * c.detalle, i, c))
        return [c for *_, c in sorted(puntuados, key=lambda x: x[:2])[:k]]


def indexar_conceptos(conceptos: list[Concepto], lote: int = 128) -> None:
    """Rehace los vectores de las cifras. Aprovecha los de los textos que ya estaban."""
    hechos = _vectores_guardados()
    vectores = _vectores()
    motor = PGEngine.from_connection_string(BASE_DATOS)
    nuevos = list(dict.fromkeys(c.texto for c in conceptos if c.texto not in hechos))
    for i in range(0, len(nuevos), lote):
        grupo = nuevos[i : i + lote]
        hechos |= dict(zip(grupo, vectores.embed_documents(grupo), strict=True))
        print(f"\r{min(i + lote, len(nuevos))}/{len(nuevos)}", end="", flush=True)
    print()
    motor.init_vectorstore_table(TABLA_CONCEPTOS, DIMENSIONES, overwrite_existing=True)
    almacen = PGVectorStore.create_sync(motor, vectores, TABLA_CONCEPTOS)
    for i in range(0, len(conceptos), 1000):
        grupo = conceptos[i : i + 1000]
        almacen.add_embeddings(
            texts=[c.texto for c in grupo],
            embeddings=[hechos[c.texto] for c in grupo],
            metadatas=[c.model_dump() for c in grupo],
        )


def _vectores_guardados() -> dict[str, list[float]]:
    try:
        with create_engine(BASE_DATOS).connect() as c:
            filas = c.execute(text(f"select content, embedding::text from {TABLA_CONCEPTOS}"))
            return {t: json.loads(v) for t, v in filas}
    except ProgrammingError:  # la primera vez no hay tabla
        return {}


def contar(tabla: str = TABLA) -> int:
    with create_engine(BASE_DATOS).connect() as c:
        return c.execute(text(f"select count(*) from {tabla}")).scalar_one()


def completa(tabla: str, filas: int) -> bool:
    """Si se cortó a medias, el número de filas no cuadra y hay que rehacerla."""
    try:
        return contar(tabla) == filas
    except ProgrammingError:  # la primera vez no hay tabla
        return False


def main() -> None:
    solo_si_falta = "falta" in sys.argv[1:]
    tablas, conceptos = cargar_catalogo(), cargar()
    if not (solo_si_falta and completa(TABLA, len(tablas))):
        indexar(tablas)
    if not (solo_si_falta and completa(TABLA_CONCEPTOS, len(conceptos))):
        indexar_conceptos(conceptos)
    print(f"{contar()} tablas y {contar(TABLA_CONCEPTOS)} cifras indexadas")


if __name__ == "__main__":
    main()
