"""Los datos que había publicados el día en que se dijo la frase.

El INE da el calendario de cada estadística, con el día de cada publicación. Aquí se quita lo que
salió después, y todo lo demás funciona igual sin saberlo.

Solo cambia hasta dónde llegan los datos. Si el INE corrigió una cifra más tarde, se usa la
corregida: la API no guarda las anteriores.
"""

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import ine as fijas
from .eurostat import SERIES as DE_EUROSTAT
from .eurostat import Instantanea
from .modelos import Indicador
from .series import INE

# El calendario empieza en 2010 o después, según la estadística.
PRIMERA = date(2011, 1, 1)
# Día aproximado en que Eurostat ya ha publicado la media del año anterior. Puesto a mano y tirando
# a tarde: es mejor no tener un dato que juzgar con uno que no había salido.
EUROSTAT_SALE = {
    Indicador.INFLACION: (1, 31),
    Indicador.PARO: (3, 1),
    Indicador.PIB: (3, 1),
    Indicador.VIVIENDA: (4, 15),
}


def orden(anio: int, periodo: int) -> tuple[int, int]:
    """El mes en que acaba un periodo del INE. Lo que no se conoce cuenta como el año entero."""
    if 1 <= periodo <= 12:
        return anio, periodo
    if 19 <= periodo <= 22:
        return anio, 3 * (periodo - 18)
    return anio, 6 if periodo == 26 else 12


def dia_de(milisegundos: int) -> date:
    """El INE da las fechas en milisegundos desde 1970."""
    return datetime.fromtimestamp(milisegundos / 1000, ZoneInfo("Europe/Madrid")).date()


class INEEnFecha(INE):
    """El INE tal como estaba un día: mismas consultas, sin lo publicado después."""

    def __init__(self, ine: INE, fecha: date):
        self.ine, self.fecha = ine, fecha

    @property
    def hoy(self) -> date:
        return self.fecha

    def pedir(self, ruta: str):
        doc = self.ine.pedir(ruta)
        if not (m := re.match(r"DATOS_SERIE/(\w+)", ruta)):
            return doc
        tope = self.publicado_hasta(m[1])
        datos = [d for d in doc["Data"] if tope and orden(d["Anyo"], d["FK_Periodo"]) <= tope]
        return doc | {"Data": datos}

    def publicado_hasta(self, codigo: str) -> tuple[int, int] | None:
        """El último periodo que había salido de una serie, o nada si no consta."""
        ficha = self.ine.pedir(f"SERIE/{codigo}?det=1")
        publicacion = (ficha.get("Publicacion") or {}).get("Id")
        if publicacion is None:
            return None
        # El adelanto del IPC solo trae el índice general; el del PIB, casi todo.
        adelanto = codigo.startswith("CNTR") or "índice general" in ficha["Nombre"].lower()
        return max(
            (
                orden(p["Anyo"], p["FK_Periodo"])
                for p in self.ine.pedir(f"PUBLICACIONFECHA_PUBLICACION/{publicacion}")
                # Las futuras pueden no tener día, solo el mes previsto.
                if p.get("Fecha")
                and dia_de(p["Fecha"]) <= self.fecha
                and (adelanto or "avance" not in p["Nombre"].lower())
            ),
            default=None,
        )


def datos_en_fecha(datos: Instantanea, ine: INEEnFecha) -> Instantanea:
    """Lo mismo para las series fijas, que están guardadas."""
    topes = {}

    def habia_salido(clave: tuple[str, str, str, str]) -> bool:
        nombre, geo, variacion, cuando = clave
        indicador = Indicador(nombre)
        anio, _, periodo = cuando.partition("-")
        if not periodo and indicador in DE_EUROSTAT:
            if date(int(anio) + 1, *EUROSTAT_SALE[indicador]) <= ine.fecha:
                return True
            # El dato español de Eurostat es el del INE, que lo publica antes, a finales de enero.
            if indicador != Indicador.PIB or geo != "ES":
                return False
            periodo = "T4"
        codigo = fijas.SERIES[indicador, variacion][0]
        if codigo not in topes:
            topes[codigo] = ine.publicado_hasta(codigo)
        n = int(periodo[1:]) if periodo else 28
        tope = topes[codigo]
        return bool(tope) and orden(int(anio), n + 18 if periodo[:1] == "T" else n) <= tope

    return datos.filtrar(habia_salido)


def valida(fecha: date | None) -> date | None:
    """Sin fecha o con la de hoy se usa todo. ValueError si no se puede saber qué había."""
    if fecha is None or fecha == date.today():
        return None
    if not PRIMERA <= fecha < date.today():
        raise ValueError(f"La fecha tiene que estar entre {PRIMERA.year} y hoy.")
    return fecha
