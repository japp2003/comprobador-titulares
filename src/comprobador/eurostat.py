"""Acceso a Eurostat: instantánea local (reproducible) y API en vivo."""

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import httpx

from .modelos import PORCENTAJES, Indicador, Punto

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"

# Filtros que dejan una única serie anual por país.
SERIES: dict[Indicador, tuple[str, dict[str, str]]] = {
    Indicador.PARO: ("une_rt_a", {"age": "Y15-74", "unit": "PC_ACT", "sex": "T"}),
    Indicador.INFLACION: ("prc_hicp_aind", {"coicop": "CP00", "unit": "RCH_A_AVG"}),
    Indicador.PIB: ("nama_10_gdp", {"unit": "CLV_PCH_PRE", "na_item": "B1GQ"}),
    Indicador.VIVIENDA: ("prc_hpi_a", {"purchase": "TOTAL", "unit": "RCH_A_AVG"}),
}


class DatoNoDisponible(LookupError):
    pass


def leer_jsonstat(doc: dict) -> dict[str, str]:
    """Convierte una respuesta JSON-stat de una sola serie en {año: valor}."""
    *otras, ultima = zip(doc["id"], doc["size"], strict=True)
    if ultima[0] != "time" or any(n != 1 for _, n in otras):
        raise ValueError("La consulta debe devolver una sola serie temporal")
    indice = doc["dimension"]["time"]["category"]["index"]
    valores = doc["value"]
    return {a: str(valores[str(i)]) for a, i in indice.items() if str(i) in valores}


def descargar(
    indicador: Indicador, geo: str, desde: int = 2019, cliente: httpx.Client | None = None
) -> dict:
    conjunto, filtros = SERIES[indicador]
    params = {"format": "JSON", "geo": geo, "sinceTimePeriod": str(desde), **filtros}
    pedir = cliente.get if cliente else httpx.get
    respuesta = pedir(f"{API}/{conjunto}", params=params, timeout=30)
    respuesta.raise_for_status()
    doc = respuesta.json()
    return {
        "indicador": indicador.value,
        "geo": geo,
        "conjunto": conjunto,
        "actualizado": doc.get("updated"),
        "valores": leer_jsonstat(doc),
    }


class Instantanea:
    """Datos congelados de Eurostat (anuales) y del INE (meses y trimestres de España)."""

    def __init__(self, series: list[dict]):
        # Las claves de los valores no chocan: "2025" es de Eurostat y "2025-T4", del INE.
        self._valores = {
            (s["indicador"], s["geo"], s.get("variacion", "anual"), fecha): valor
            for s in series
            for fecha, valor in s["valores"].items()
        }

    @classmethod
    def cargar(cls, *rutas: Path) -> "Instantanea":
        return cls([s for r in rutas for s in json.loads(r.read_text(encoding="utf-8"))["series"]])

    def filtrar(self, vale: Callable[[tuple[str, str, str, str]], bool]) -> "Instantanea":
        """Otra copia solo con las claves (indicador, país, variación, fecha) que valen."""
        copia = Instantanea([])
        copia._valores = {k: v for k, v in self._valores.items() if vale(k)}
        return copia

    def ultimo(self, indicador: Indicador, geo: str) -> Punto:
        """El periodo más reciente con dato."""
        fechas = [f for i, g, v, f in self._valores if (i, g, v) == (indicador, geo, "anual")]
        if not fechas:
            raise DatoNoDisponible(f"{indicador.value} {geo}")
        # Un trimestre o un mes es más reciente que la media de su propio año.
        anio, _, periodo = max(fechas).partition("-")
        return Punto(geo=geo, anio=int(anio), periodo=periodo or None)

    def dato(self, indicador: Indicador, punto: Punto) -> Decimal:
        if indicador in PORCENTAJES:
            total = self.dato(Indicador.POBLACION, punto)
            return (100 * self.dato(PORCENTAJES[indicador], punto) / total).quantize(
                Decimal("0.01")
            )
        try:
            clave = (indicador.value, punto.geo, punto.variacion, punto.fecha)
            return Decimal(self._valores[clave])
        except KeyError as e:
            raise DatoNoDisponible(f"{indicador.value} {punto.geo} {punto.fecha}") from e
