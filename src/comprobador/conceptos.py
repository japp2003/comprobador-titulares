"""Las cifras generales del INE, agrupadas por lo que miden.

Una tabla puede tener miles de series, casi todas de detalle. Aquí queda lo que suele citar un
político: la cifra nacional, con una concreción como mucho ("a tiempo parcial"). Si varias tablas
repiten la misma cifra, son versiones de un solo concepto.
"""

import gzip
import json
import re
from collections.abc import Iterable
from functools import cache
from itertools import zip_longest
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from .buscar import DATOS, Tabla, palabras
from .series import (
    CAMBIO,
    PROYECCIONES,
    RELLENO,
    Dicho,
    Serie,
    es_de_otro_alojamiento,
    es_de_otro_grupo,
    es_de_otro_origen,
    es_de_otro_sexo,
    limpiar,
    misma_unidad,
    no_es_el_cambio,
    nombre_unidad,
    sobrantes,
    solo_ventas,
    trozos,
)

CONCEPTOS = DATOS / "conceptos_ine.jsonl.gz"
MAX_VERSIONES = 8
ANTIGUAS = 4
NACIONAL = r"\b(?:total nacional|nacional|españa)\b"
LOCAL = (
    r"municip|provinci|comunidad|autonóm|\bislas?\b|insular|comarca|distrit|secci|ciudad|capital"
)
# Demasiado detalle para una frase: edades sueltas y pesos de cada producto en el IPC.
DETALLE = r"\d+ (?:años|y más)|ponderaci(?:ón|ones).*"
# Dicen en qué se mide, no de quién: no cuentan como detalle, pero distinguen una cifra de otra.
UNIDAD = r"porcentaje(?: respecto.*)?|índice general"
# Productos industriales, secciones del censo y comercio en valor añadido: nadie los cita.
FUERA = PROYECCIONES | {"EIAP", "CENSOP", "TIVA"}
TABLA_PEQUENA = 30
PESO_DETALLE = 0.02


class Version(BaseModel):
    codigo: str
    nombre: str
    tabla: str
    id_tabla: int
    periodo: int  # 1 mensual, 3 trimestral, 12 anual
    unidad: str = ""
    detalle: int = 0  # cuántas partes de su nombre concretan un grupo


class Concepto(BaseModel):
    operacion: str
    nombre_operacion: str
    tabla: str
    mide: str
    versiones: list[Version]

    @property
    def detalle(self) -> int:
        return min(v.detalle for v in self.versiones)

    @property
    def texto(self) -> str:
        return f"{self.mide}. {self.tabla}" if self.mide else self.tabla

    def serie(self, con_anio: bool) -> Serie:
        """La mejor versión y, detrás, las otras por si le falta el dato.

        Con año, primero la anual; sin año, la mensual o trimestral, que es más reciente.
        """
        orden = sorted(self.versiones, key=lambda v: (v.periodo == 12) != con_anio)
        primera, *otras = [self._serie(v) for v in orden]
        return primera.model_copy(update={"otras": otras})

    def _serie(self, v: Version) -> Serie:
        t = Tabla(
            operacion=self.operacion,
            nombre_operacion=self.nombre_operacion,
            tabla=v.tabla,
            ids=[v.id_tabla],
        )
        return Serie(
            codigo=v.codigo, nombre=v.nombre, tabla=t, anual=v.periodo == 12, unidad=v.unidad
        )


def generales(tabla: Tabla, crudas: list[dict]) -> list[Version]:
    """Las series nacionales de una tabla con una concreción como mucho."""
    if any(re.search(NACIONAL, c["Nombre"], re.I) for c in crudas):
        crudas = [c for c in crudas if re.search(NACIONAL, c["Nombre"], re.I)]
    elif re.search(LOCAL, tabla.tabla, re.I):
        return []
    series = [
        Version(
            codigo=c["COD"],
            nombre=re.sub(r"\s+", " ", c["Nombre"]).strip(),
            tabla=tabla.tabla,
            id_tabla=max(tabla.ids),
            periodo=c.get("FK_Periodicidad") or 0,
            unidad=nombre_unidad(c.get("FK_Unidad")),
        )
        for c in crudas
        # De las variaciones solo interesa la anual.
        if not re.search(r"error de muestreo", c["Nombre"], re.I)
        and (not re.search(CAMBIO, c["Nombre"], re.I) or re.search(r"anual", c["Nombre"], re.I))
    ]
    if not series:
        return []
    fijos = set.intersection(*(set(trozos(v.nombre)) for v in series))
    # En una tabla pequeña caben dos concreciones: "Viviendas. Número de hipotecas".
    maximo = 2 if len(series) <= TABLA_PEQUENA else 1
    for v in series:
        v.detalle = concreciones(v, tabla, fijos)
    return [v for v in series if v.detalle <= maximo]


def concreciones(v: Version, tabla: Tabla, fijos: set[str]) -> int:
    serie = Serie(codigo=v.codigo, nombre=v.nombre, tabla=tabla)
    vacias = f"{RELLENO}|{UNIDAD}"
    return sum(not re.fullmatch(vacias, p, re.I) for p in sobrantes(serie, fijos, set()))


def agrupar(por_tabla: Iterable[tuple[Tabla, list[Version]]]) -> list[Concepto]:
    grupos: dict[tuple, Concepto] = {}
    for tabla, versiones in por_tabla:
        if tabla.operacion in FUERA:
            continue
        for v in versiones:
            mide = limpiar(v.nombre)
            # Si el nombre no dice qué mide ("Total Nacional. Total"), lo dice la tabla.
            if any(re.fullmatch(DETALLE, p, re.I) for p in trozos(mide)):
                continue
            medido = frozenset(palabras(mide)) or tabla.tabla
            clave = (tabla.operacion, medido, tuple(numeros(mide)), v.unidad)
            c = grupos.setdefault(
                clave,
                Concepto(
                    operacion=tabla.operacion,
                    nombre_operacion=tabla.nombre_operacion,
                    tabla=tabla.tabla,
                    mide=mide,
                    versiones=[],
                ),
            )
            if v.codigo not in {x.codigo for x in c.versiones}:
                c.versiones.append(v)
            if len(tabla.tabla) < len(c.tabla):
                c.tabla = tabla.tabla  # el título más corto suele ser el más general
    for c in grupos.values():
        # Las tablas con número más alto son las más nuevas.
        orden = sorted(c.versiones, key=lambda v: -v.id_tabla)
        # Y las más viejas detrás: al abrir una serie nueva, solo ellas llegan a 2018.
        c.versiones = orden[:MAX_VERSIONES] + orden[MAX_VERSIONES:][-ANTIGUAS:]
    return list(grupos.values())


def numeros(texto: str) -> list[str]:
    return sorted(re.findall(r"\d+", texto))


class BuscadorConceptos(Protocol):
    def buscar(self, frase: str, k: int = 10) -> list[Concepto]: ...


def tema_de(frase: str) -> str:
    """Todo es de España: decirlo solo acerca series que llevan "España" en el nombre."""
    t = re.sub(r"\b[Ee]n España\b|\bde España\b|\bEspaña\b", " ", frase)
    t = re.sub(r"^\s*[Ee]n (?=\d{4})|\ben (?=\d{4}\b)", " ", t)
    return " ".join(re.sub(r"\d[\d.,]*", " ", t).split())


def unir(a: list[Serie], b: list[Serie], k: int = 24) -> list[Serie]:
    """Alterna las dos listas sin repetir: cada búsqueda encuentra lo que a la otra se le va."""
    vistas, salida = set(), []
    for s in (s for par in zip_longest(a, b) for s in par if s):
        codigos = {s.codigo, *(o.codigo for o in s.otras)}
        if not codigos & vistas:
            salida.append(s)
        vistas |= codigos
    return salida[:k]


def series_posibles(
    consulta: str, frase: str, dicho: Dicho, buscador: BuscadorConceptos, k: int = 20
) -> list[Serie]:
    """Las series que se enseñan al LLM. Las cifras y los años despistan: solo importa el tema."""
    tema = tema_de(consulta)
    series = [
        c.serie(dicho.anio is not None and not dicho.periodo)
        for c in buscador.buscar(tema, 5 * k)
        if c.operacion not in PROYECCIONES
        and bool(re.search(CAMBIO, c.versiones[0].nombre, re.I)) == dicho.quiere_variacion
    ]
    # Antes de recortar: si no, las series de toda la población ocupan el sitio de las del grupo.
    series = [
        s
        for s in series
        if misma_unidad(s, dicho)
        and not es_de_otro_origen(frase, s)
        and not es_de_otro_sexo(frase, s)
        and not es_de_otro_grupo(frase, s)
        and not no_es_el_cambio(frase, s)
        and not es_de_otro_alojamiento(frase, s)
    ]
    return solo_ventas(frase, series)[:k]


def guardar(conceptos: list[Concepto], ruta: Path = CONCEPTOS) -> None:
    with gzip.open(ruta, "wt", encoding="utf-8") as f:
        f.writelines(c.model_dump_json() + "\n" for c in conceptos)


def cargar(ruta: Path = CONCEPTOS) -> list[Concepto]:
    with gzip.open(ruta, "rt", encoding="utf-8") as f:
        return [Concepto.model_validate(json.loads(linea)) for linea in f]


@cache
def _por_codigo() -> dict[str, Concepto]:
    return {v.codigo: c for c in cargar() for v in c.versiones}


def con_versiones(serie: Serie) -> Serie:
    """Le añade las otras series que miden lo mismo, para cuando a esta le falta el dato.

    El INE abrió en 2026 series de cifras que ya publicaba: para una frase de antes, vale la vieja.
    """
    if serie.otras or not (c := _por_codigo().get(serie.codigo)):
        return serie
    otras = [c._serie(v) for v in c.versiones if v.codigo != serie.codigo]
    otras.sort(key=lambda s: s.anual != serie.anual)
    return serie.model_copy(update={"otras": otras})
