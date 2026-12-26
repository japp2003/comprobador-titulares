"""Juzga una cifra con las tablas del INE que encuentra el buscador.

El código busca las series candidatas y hace la cuenta. El LLM solo elige cuál mide lo que dice la
frase. No ve ni los datos ni la cifra de la frase, para que no escoja la que le cuadra.
Ante la duda, no hay veredicto.
"""

import json
import math
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from functools import cache
from itertools import product
from typing import Literal

import httpx
from pydantic import BaseModel

from .buscar import DATOS, Buscador, Tabla, palabras
from .extraer import CAMBIO as VERBOS
from .extraer import (
    LUGARES,
    MESES,
    MODELO,
    OLLAMA,
    buscar_periodos,
    es_aproximada,
    normalizar,
    sin_contexto,
)
from .letras import a_cifras
from .verificar import TOLERANCIA_APROXIMADA

API = "https://servicios.ine.es/wstempus/js/ES"
# Proyecciones: no son datos observados.
PROYECCIONES = {"PROP", "PROH"}
# Operaciones cuyos meses o trimestres se suman para dar el año. En las demás no se suma.
SE_SUMAN = {
    "FR", "EG", "HPT", "ETDP", "EH", "SM", "EOH", "ECM", "ENSD", "EMCR",
    "MNPN", "MNPD", "MNPM", "MNP_RP", "ANES", "TV", "TF", "EOAC", "EOAP", "EOTR", "EOA", "OAT",
    "EMN",
}  # fmt: skip
# Operaciones que cuentan lo que hay en un momento: en el año se usa la media.
SE_PROMEDIAN = {"EPA", "ECP", "VTE", "ETCL", "PERE"}
# Cuentan a la población el primer día del trimestre: el "2026-T3" es el 1 de julio.
AL_EMPEZAR = {"ECP"}
GENERICAS = set(
    palabras(
        "total nacional españa ambos sexos ambas nacionalidades todas edades grupos dato base "
        "valor absoluto numero personas mensual anual trimestral nueva general media porcentaje "
        "todos paises continentes categorias conjunto poblacion"
    )
)
CAMBIO = r"variaci|acumulad|diferencia|incremento"
MAX_SERIES = 3000
# Años que puede tener el último dato para hablar de «ahora». La encuesta de salarios sale con casi
# dos de retraso; con más de tres, la serie suele estar cerrada.
ANTIGUEDAD = 3
AL_DIA = 6  # meses de retraso que se admiten a un índice de precios para hablar de hoy
UNIDADES = DATOS / "unidades_ine.json"
# Partes que no dicen qué se mide.
RELLENO = (
    r"(?:total(?: nacional)?|nacional|españa|dato base|ambos sexos|ambas nacionalidades|número|"
    r"todas las edades|valor absoluto|valor|anual|mensual|trimestral|base \d+|base nueva|"
    r"cnae[- ]?\d+|(?:de )?16 y m[aá]s años|total(?: de)? (?:edad\w*|categorías)|hvd|"
    r"serie original|personas|total grupos de edad|todos los .*)"
)


# Formas de decir desde qué año se cuenta un cambio.
_ANIO = (
    rf"(?:el año |año |el |(?:principios|finales|comienzos|{'|'.join(MESES)}) (?:de|del) )?"
    r"((?:19|20)\d\d)\b"
)
TRAMO = rf"(?:\bentre {_ANIO} y|\b(?:de|desde) {_ANIO} (?:a|al|hasta)) {_ANIO}"
PARTIDA = (
    rf"\b(?:desde|respecto (?:a|de|al)|frente al?|(?:comparad[oa]|en comparación) con|que(?: en)?)"
    rf" {_ANIO}"
)
NUMEROS = "dos tres cuatro cinco seis siete ocho nueve diez".split()
HACE = (
    r"\b(?:en|durante|hace) (?:(?:menos|más|poco más) de |apenas |solo |casi )?"
    r"(?:(?:los|estos|las|estas) )?(?:últim[oa]s )?"
    rf"(\d+|{'|'.join(NUMEROS)}) (?:últimos )?años\b"
    r"|\b(?:en|durante) (?:la|esta|una|la última) (década)\b"
)
# "Seis millones en menos de cinco años" suma varios años: ningún dato suelto lo mide.
SUMA_ANIOS = (
    rf"\b(?:en|durante) (?:\w+ ){{1,3}}(?:\d+|{'|'.join(NUMEROS)}) años\b|\bdesde que\b"
    r"|\búltimos años\b|\blegislatura\b"
)
# Con esto, la cifra no es lo acumulado: es una media, el dato de un año o un récord.
NO_ACUMULA = (
    r"\banual|cada año|al año\b|de media|interanual|\bmayor\b|récord|nunca|máxim|mínim|\blleva"
    r"|más (?:alt|baj)[oa]|\bpeor|\bmejor\b|primera vez"
)
BAJA = (
    r"\b(?:baj[aóeo]|ca[eyí]|desplom|reduc|reduj|descen|abarat|disminu|hund|perd|barat|destru)"
    r"|(?:%|por ciento) menos\b|\d(?: de)?(?: \w+){0,2} menos\b(?! de)"
    r"|\d menos de \w+ que\b"
)
SUBE = r"\b(?:sub|aument|crec|encarec|increment|dispar|escal|repunt|elev|trep|avanz|rebot|remont)"
# "Se han creado 3 millones de empleos" resta dos fechas; "han llegado 3 millones" suma los años.
RESTA = (
    rf"{VERBOS}|\b(?:cread|creamos|crea(?:n|ron)?\b|gener[aóe]|perd|ganad|ganamos|destru)"
    r"|\d(?: de)?(?: \w+){0,2} (?:más|menos)\b(?! de)"
    r"|\d (?:más|menos) de \w+ que\b"
)
TOTAL = (
    r"\b(?:con|tienen?|quedan?|hay|son|suman?)(?: todavía| aún| ya| más de| unos| unas| casi)* *$"
)
EMPLEO = r"\b(?:cre|gener|perd|gan|destru)\w+ .*(?:empleo|puestos de trabajo|ocupad|trabajador)"
NUEVOS = (
    r"\bnuev[oa]s (?:ocupad|parad|emple|puestos|trabajador)"
    r"|\bse (?:fueron|van|han ido|quedaron en|han quedado en) (?:al )?paro\b"
)
# "Hasta mayo" o "en los cinco primeros meses": lo que va del año.
HASTA = (
    rf"\bhasta (?:finales de |el mes de |el )?(?:{'|'.join(MESES)}|(?:primer|segundo|tercer) trim)"
    rf"|\b(?:entre|de|desde) enero (?:y|a|hasta) (?:{'|'.join(MESES)})\b"
)
_CUANTOS = rf"(\d+|{'|'.join(NUMEROS)}|once)"
PRIMEROS_MESES = rf"\b(?:{_CUANTOS} primeros|primeros {_CUANTOS}) meses\b"
DOCE_MESES = r"(?:últimos|cada|hace|en) (?:12|doce) meses"
UN_ANIO = rf"\b(?:último año|en un año|hace un año|año pasado por|{DOCE_MESES})\b"
PUNTOS = r" puntos?\b(?! (?:de|del) pib)"


class Dicho(BaseModel):
    """La cifra de la frase, leída por código."""

    valor: Decimal
    texto: str
    unidad: Literal["porcentaje", "euros", "años", "recuento"]
    operador: Literal["igual", "mas", "menos"]
    anio: int | None
    es_cambio: bool
    aproximada: bool = False  # "ronda el 10 %"
    desde: int | None = None  # "un 43 % desde 2018"
    hace: int | None = None  # "un 43 % en los últimos ocho años"
    cuenta: Literal["variacion", "diferencia", "suma"] = "variacion"
    periodo: str | None = None  # "M05" o "T3"
    # "hasta": de enero a ese mes; "anterior" y "anual": frente al periodo de antes o hace un año.
    tramo: Literal["hasta", "anterior", "anual"] | None = None

    @property
    def acumula(self) -> bool:
        """Compara o suma varias fechas, en vez de leer un solo dato."""
        return self.desde is not None or self.hace is not None or self.tramo is not None

    @property
    def varios_anios(self) -> bool:
        """De un año al siguiente basta la variación anual, que ya tienen las reglas fijas."""
        return self.acumula and not (self.desde and self.anio and self.anio - self.desde == 1)

    @property
    def quiere_variacion(self) -> bool:
        """Si la serie tiene que ser ya una variación. Entre dos fechas hace falta el nivel."""
        return self.es_cambio and self.unidad == "porcentaje" and not self.acumula


class Cambio(BaseModel):
    """Lo que cambia o suma una serie entre dos fechas. Es un intervalo si caben varias lecturas.

    La variación va en %; la diferencia y la suma, en la unidad de la serie.
    """

    cuenta: Literal["variacion", "diferencia", "suma"] = "variacion"
    bajo: Decimal
    alto: Decimal
    inicio: str
    fin: str
    valor_inicio: Decimal
    valor_fin: Decimal
    empalme: int | None = None  # último año que sale de la estadística anterior


class Serie(BaseModel):
    codigo: str
    nombre: str
    tabla: Tabla
    anual: bool = False
    unidad: str = ""  # el nombre que le da el INE; vacío si no se sabe
    otras: list["Serie"] = []  # la misma cifra en otras tablas, por si esta no tiene el dato
    segura: bool = False  # puesta a mano: se sabe qué mide aunque la cifra quede muy lejos
    anterior: str = ""  # la serie que medía lo mismo antes de que esta empezara

    @property
    def completa(self) -> str:
        """Para el LLM: con el nombre entero acierta más que con el resumido."""
        return f"{self.tabla.nombre_operacion} | {self.tabla.tabla} | {self.nombre}"

    @property
    def url(self) -> str:
        return f"https://www.ine.es/consul/serie.do?s={self.codigo}&nult=40"


class Dato(BaseModel):
    valor: Decimal
    periodo: str
    unidad: str


ANIO_SUELTO = r"\b(?:19|20)\d\d\b(?! ?(?:%|euros|personas))"


def cifras(t: str) -> list[re.Match]:
    """Las cifras de un texto ya normalizado, sin los años, las edades ni los plazos."""
    tapar = lambda m: "_" * len(m[0])  # noqa: E731  # sin mover las demás de sitio
    edades = r"(?:menores|mayores|más|menos) de \d+ años|entre \d+ y \d+ años"
    edades += r"|\d+ (?:a|y|-) \d+ años"
    edades += r"|primera vez en [\w ]{1,15} (?:años|meses|décadas)"
    trimestres = r"\b[1-4] ?(?:t\b|º? ?trimestre\b)|\bt[1-4]\b"
    for patron in (HACE, DOCE_MESES, PRIMEROS_MESES, ANIO_SUELTO, edades, trimestres):
        t = re.sub(patron, tapar, t)
    # "134743 millones" ya viene multiplicado por normalizar().
    return list(re.finditer(r"(?<!_)\d+(?:,\d+)?", t))


def leer_cifra(frase: str) -> Dicho | None:
    """Solo acepta frases con una cifra. Los años y las edades no cuentan."""
    t = normalizar(frase).lower()
    anios = set(re.findall(ANIO_SUELTO, t))
    desde, hace, hasta = _partida(t)
    if len(anios) > (2 if desde else 1):
        return None
    if desde:
        resto = {int(a) for a in anios} - {desde}
        hasta = resto.pop() if resto else None
        if hasta and hasta < desde:
            return None
    elif re.search(rf"\bdesde (?:que\b|{_ANIO})", t):
        return None  # "la más alta desde 2008": el año no es el de la cifra
    encontradas = cifras(t)
    if len(encontradas) != 1:
        return None
    m = encontradas[0]
    detras, delante = t[m.end() :], t[: m.start()]
    if re.match(r" ?(?:%|por ciento)", detras):
        unidad = "porcentaje"
    elif re.match(r" ?(?:de )?(?:€|euros)", detras):
        unidad = "euros"
    elif re.match(r" años", detras):
        unidad = "años"
    elif re.match(PUNTOS, detras):
        unidad = "porcentaje"  # "el paro ha bajado 11 puntos": lo que cambia una tasa
    else:
        unidad = "recuento"
    cuenta, tramo = "variacion", None
    puntos = bool(re.match(PUNTOS, detras))
    if puntos and not re.search(VERBOS, t):
        return None
    if unidad == "porcentaje" and _entre_grupos(t, detras) and not (desde or hace):
        return None  # "ellas ganan un 16 % menos" compara dos grupos: un solo dato no lo mide
    periodo, hasta_mes = (None, False) if desde or hace else _periodo(t)
    if periodo == VARIOS:
        return None
    if periodo and unidad == "porcentaje" and re.search(NO_ANUAL, t):
        return None
    if puntos and hasta_mes:
        return None
    if hasta_mes and unidad == "porcentaje":
        # "Un 5 % más de turistas hasta mayo" compara esos meses con los mismos del año antes.
        if not re.search(rf"{VERBOS}|(?:%|por ciento) (?:más|menos)\b", t):
            return None
        tramo = "hasta"
    if periodo and (puntos or unidad in ("recuento", "euros")):
        nivel = re.search(r"(?:\ba|\bal|\bhasta)(?: los| las| el)? *$", delante)
        # "El paro baja, pero aún hay 2 millones de parados" dice cuántos hay, no cuánto baja.
        cuantos_hay = re.search(TOTAL, delante) and not re.search(r"\b(?:más|menos)\b", detras)
        if re.search(f"{RESTA}|{NUEVOS}", t) and not nivel and not cuantos_hay:
            cuenta = "diferencia"
            tramo = "hasta" if hasta_mes else "anual" if re.search(DE_ANIO, t) else "anterior"
        elif hasta_mes:
            cuenta, tramo = "suma", "hasta"
    elif puntos or unidad in ("recuento", "euros"):
        resta = re.search(f"{RESTA}|{NUEVOS}", t)
        if resta and not (desde or hace or anios) and re.search(UN_ANIO, t):
            hace = 1
        elif anios and not desde and not hace and (puntos or re.search(EMPLEO, t)):
            # "En 2025 se crearon 500.000 empleos" compara con 2024.
            hasta = int(next(iter(anios)))
            desde = hasta - 1
        if desde or hace:
            if resta and re.search(r"(?:\ba|\bal|\bhasta)(?: los| las| el)? *$", delante):
                return None  # "ha subido a 22 millones" es un nivel
            cuenta = "diferencia" if resta else "suma"
        elif puntos or re.search(rf"{VERBOS}\w* en (?:unas |unos |casi |más de )?$", delante):
            return None  # "aumenta en 95.900 personas": sin saber desde cuándo
        elif unidad == "recuento" and re.search(SUMA_ANIOS, t):
            return None
    operador = "igual"
    if re.search(
        r"(?:más de|supera\w*|por encima del?|al menos)(?: los| las| el| un)? *$", delante
    ):
        operador = "mas"
    elif re.search(r"(?:menos de|por debajo del?|no llega\w* a)(?: los| las| el| un)? *$", delante):
        operador = "menos"
    cambio = re.search(
        r"\b(?:sub[ei]|baj[aóe]|crec|aument|ca[eyí]|dispar|desplom|reduc)"
        r"|(?:%|por ciento) (?:más|menos)\b",
        t,
    )
    if unidad == "porcentaje" and re.search(r"(?:\bal?|\bhasta)(?: el)? *$", delante):
        cambio = None  # "ha caído al 15 %" dice dónde está, no cuánto ha caído
    if desde or hace:
        cambio = re.search(rf"{VERBOS}|(?:%|por ciento) (?:más|menos)\b|\bacumulad", t)
        if cuenta == "variacion" and (unidad != "porcentaje" or not cambio):
            return None
    return Dicho(
        valor=Decimal(m[0].replace(",", ".")),
        texto=m[0],
        unidad=unidad,
        operador=operador,
        anio=hasta if desde else int(anios.pop()) if anios else None,
        es_cambio=bool(cambio),
        aproximada=es_aproximada(delante),
        desde=desde,
        hace=hace,
        cuenta=cuenta,
        periodo=periodo,
        tramo=tramo,
    )


VARIOS = "varios"
# El INE no publica estos plazos: compararlos con el último mes sería otra cosa.
SIN_FECHAS = r"\bsemana santa\b|\bnavidad|\b(?:en|de) un (?:solo |único )?mes\b"
NO_ANUAL = r"\bmensual|(?:mes|trimestre) (?:anterior|previo|pasado)|trimestral|en un mes\b"
DE_ANIO = rf"interanual|mismo (?:mes|trimestre|periodo)|{UN_ANIO}|\baño (?:antes|anterior)\b"


def _periodo(t: str) -> tuple[str | None, bool]:
    """El mes o trimestre de la frase y si cuenta desde enero. VARIOS si nombra más de uno."""
    if m := re.search(PRIMEROS_MESES, t):
        n = m[1] or m[2]
        n = 11 if n == "once" else int(n) if n.isdigit() else NUMEROS.index(n) + 2
        return (f"M{n:02}", True) if n < 12 else (None, False)
    if re.search(r"\bprimer semestre\b", t):
        return "M06", True
    hasta = bool(re.search(HASTA, t))
    if hasta:
        t = re.sub(r"\b(?:entre|de|desde) enero (?:y|a|hasta)", "hasta", t)
    if re.search(SIN_FECHAS, t):
        return VARIOS, False
    periodos, _ = buscar_periodos(t, "inflacion")  # con este tema no pasa los meses a trimestres
    if len(periodos) > 1 or re.search(r"\bsemestre\b", t):
        return VARIOS, False
    return (periodos.pop(), hasta) if periodos else (None, False)


def como_cambio(dicho: Dicho, frase: str) -> Dicho | None:
    """«Las ventas subieron un 8 % en 2025», para calcularlo con el número de ventas.

    Primero se busca una serie que ya sea la variación; esto sirve cuando el INE no la da.
    """
    if not dicho.quiere_variacion:
        return None
    if dicho.periodo:
        return dicho.model_copy(update={"tramo": "anual"}) if dicho.anio else None
    if dicho.anio:
        return dicho.model_copy(update={"desde": dicho.anio - 1})
    if re.search(rf"interanual|{UN_ANIO}", normalizar(frase).lower()):
        return dicho.model_copy(update={"hace": 1})
    return None


def falta_anio(dicho: Dicho | None) -> bool:
    """«En mayo llegaron 9 millones»: puede ser de cualquier año."""
    return bool(dicho and dicho.periodo and dicho.anio is None)


def _entre_grupos(t: str, detras: str) -> bool:
    """«Un 20 % más que los hombres» o «supera en un 20 % al otro», sin hablar de fechas."""
    compara = re.match(r" ?(?:%|por ciento) (?:más|menos|superior|inferior)\b", detras)
    if not compara and not re.search(r"\bsuper\w+ en (?:casi |más de )?(?:un )?\d", t):
        return False
    tiempo = (
        rf"interanual|\banual|{UN_ANIO}|{ANIO_SUELTO}|\b(?:año|mes|trimestre|semestre|década)s?\b"
        rf"|\bantes\b|\bahora\b|\b(?:{'|'.join(MESES)})\b"
    )
    return not re.search(tiempo, t)


def sin_partida(frase: str) -> bool:
    """«Ha subido un 43 %»: no dice desde cuándo, y puede ser un año o toda una legislatura."""
    t = normalizar(frase).lower()
    encontradas = cifras(t)
    if len(encontradas) != 1:
        return False
    if not re.match(r" ?(?:%|por ciento)", t[encontradas[0].end() :]):
        # "El paro aumenta en 95.900 personas" o "baja 3 puntos": falta desde cuándo.
        m = encontradas[0]
        cuanto = re.search(rf"{VERBOS}\w* en (?:unas |unos |casi |más de )?$", t[: m.start()])
        cuanto = cuanto or re.match(PUNTOS, t[m.end() :]) and re.search(VERBOS, t)
        dicho = any(_partida(t)) or any(_periodo(t))
        if cuanto and not dicho and not re.search(rf"{UN_ANIO}|{ANIO_SUELTO}|trimestre", t):
            return True
        # "Han entrado ocho millones desde que gobierna": hay que saber desde qué año se suma.
        # Igual con "ha generado tres millones de empleos", que no dice ninguna fecha.
        empleo = re.search(r"\b(?:ha|han|hemos)\b", t) and re.search(EMPLEO, t)
        fechas = rf"{UN_ANIO}|{ANIO_SUELTO}|\b(?:mes|año|trimestre)\b"
        empleo = empleo or re.search(NUEVOS, t)
        abierta = re.search(r"\bdesde que\b", t) or empleo and not re.search(fechas, t)
        return bool(abierta) and not (any(_partida(t)) or re.search(NO_ACUMULA, t))
    acumulada = re.search(r"\bacumulad[oa]\b", t)  # «la inflación acumulada es del 20 %»
    if not acumulada and re.search(
        r"(?:\bal|hasta el|\bdel)(?: \w+)? *$", t[: encontradas[0].start()]
    ):
        return False  # "ha bajado al 2 %" es un nivel
    if any(_partida(t)) or re.search(NO_ACUMULA, t):
        return False
    if re.search(r"\bdesde que\b", t):
        return bool(re.search(rf"{VERBOS}|(?:%|por ciento) (?:más|menos)\b", t))
    fechas = rf"\b(?:19|20)\d\d\b|\baños?\b|\bmes(?:es)?\b|trimestre|\b(?:{'|'.join(MESES)})\b"
    pasado = rf"\b(?:ha|han|hemos) (?:\w+ )?{VERBOS.removeprefix(chr(92) + 'b')}"
    return bool(re.search(pasado, t) or acumulada) and not re.search(fechas, t)


def _partida(t: str) -> tuple[int | None, int | None, int | None]:
    """Desde qué año o hace cuántos cuenta la frase y, si lo dice, hasta cuál."""
    if re.search(NO_ACUMULA, t):
        return None, None, None
    if m := re.search(TRAMO, t):
        a, b = [int(x) for x in m.groups() if x]
        return a, None, b
    if m := re.search(PARTIDA, t):
        return int(m[1]), None, None
    if m := re.search(HACE, t):
        n = 10 if m[2] else int(m[1]) if m[1].isdigit() else NUMEROS.index(m[1]) + 2
        return None, (n if 1 < n < 60 else None), None
    return None, None, None


def ocultar_cifra(frase: str) -> str:
    """Cambia la cifra por X, para que la elección de la serie no dependa de ella."""
    sin_anios = r"(?!(?:19|20)\d\d\b(?! ?(?:%|euros|personas)))"
    edades = r"(?! ?(?:y \d+ )?años\b)(?! y \d+ años)"
    frase = a_cifras(frase)
    return re.sub(rf"\b{sin_anios}\d[\d.]*(?:,\d+)?(?![\d.,]*\d){edades}", "X", frase)


MARGEN_REVISADO = Decimal("0.5")  # puntos; es una decisión, no una regla oficial
DE_SOBRA = Decimal("1.5")  # es una decisión: a partir de aquí, «más de» no se da por bueno
ESPERA = 1  # segundos antes de repetir una petición fallida


class INE:
    """Lee tablas y series de la API, con memoria para no repetir peticiones."""

    fecha: date | None = None  # el día en que se dijo la frase, si se sabe: ver fechas.py

    @property
    def hoy(self) -> date:
        return date.today()

    def __init__(self, cliente: httpx.Client | None = None):
        self.cliente = cliente or httpx.Client(timeout=12, follow_redirects=True)
        self._memoria: dict[str, object] = {}

    def pedir(self, ruta: str):
        if ruta not in self._memoria:
            r = self._leer(f"{API}/{ruta}")
            r.raise_for_status()
            self._memoria[ruta] = r.json() if r.text.strip() else []
        return self._memoria[ruta]

    def _leer(self, url: str) -> httpx.Response:
        """Con un reintento: si la serie buena falla, se ofrecerían solo las parecidas."""
        try:
            r = self.cliente.get(url)
            if r.status_code < 500:
                return r
        except httpx.TransportError:
            pass
        time.sleep(ESPERA)
        return self.cliente.get(url)

    def gemelas(self, serie: Serie) -> list[Serie]:
        """La misma serie por meses o trimestres.

        El INE publica tablas con el mismo título, una anual y otra mensual, y el catálogo de
        cifras suele quedarse con la anual.
        """
        mia = next((i for i in serie.tabla.ids if (serie.tabla.operacion, i) in _hermanas()), None)
        hermanas = _hermanas().get((serie.tabla.operacion, mia), [])
        nombre = set(trozos(serie.nombre))
        for i in hermanas:
            try:
                lista = self.pedir(f"SERIES_TABLA/{i}")
            except (httpx.HTTPError, ValueError):
                continue
            for s in lista:
                if s.get("FK_Periodicidad") in (1, 3) and set(trozos(s["Nombre"])) == nombre:
                    return [serie.model_copy(update={"codigo": s["COD"], "anual": False})]
        return []

    def series(self, tabla: Tabla) -> list[Serie]:
        lista = []
        # A veces la versión más nueva de una tabla está vacía y sirve la anterior.
        for i in sorted(tabla.ids, reverse=True)[:3]:
            try:
                lista = self.pedir(f"SERIES_TABLA/{i}")
            except (httpx.HTTPError, ValueError):
                continue
            if lista:
                break
        if not isinstance(lista, list) or len(lista) > MAX_SERIES:
            return []
        return [
            Serie(
                codigo=s["COD"],
                nombre=re.sub(r"\s+", " ", s["Nombre"]).strip(),
                tabla=tabla,
                anual=s.get("FK_Periodicidad") == 12,
                unidad=nombre_unidad(s.get("FK_Unidad")),
            )
            for s in lista
        ]


def trozos(nombre: str) -> list[str]:
    return [p.strip() for p in re.split(r"\. ", nombre.rstrip(". ")) if p.strip()]


@cache
def _hermanas() -> dict[tuple[str, int], list[int]]:
    """Los números de todas las tablas que comparten título, a partir de cualquiera de ellos."""
    tablas = map(json.loads, (DATOS / "catalogo_ine.jsonl").read_text("utf-8").splitlines())
    return {(t["operacion"], i): t["ids"] for t in tablas for i in t["ids"]}


@cache
def _unidades() -> dict[str, str]:
    return json.loads(UNIDADES.read_text(encoding="utf-8"))


def nombre_unidad(codigo: int | None) -> str:
    return _unidades().get(str(codigo), "")


def misma_unidad(serie: Serie, dicho: "Dicho") -> bool:
    """Si la unidad no se conoce, no se descarta: se comprobará al leer el dato."""
    if not serie.unidad:
        return True
    suya = clase(serie.unidad, serie.nombre)
    if dicho.cuenta != "variacion":
        suma = dicho.cuenta == "suma"
        return suya == dicho.unidad and (not suma or serie.tabla.operacion in SE_SUMAN)
    if dicho.acumula:
        if dicho.tramo == "hasta" and serie.tabla.operacion not in SE_SUMAN:
            return False  # los precios no se suman: "un 3 % hasta mayo" sería ambiguo
        # Una tasa que pasa del 10 al 8 % baja 2 puntos o un 20 %: es ambiguo.
        # Con un 30 % o más se admite para mirarlo con el dato: ver `_ambiguo`.
        return suya != "por mil" and (suya != "porcentaje" or dicho.valor >= 30)
    return suya == dicho.unidad


def limpiar(nombre: str) -> str:
    """'Ocupados. Total Nacional. Ambos sexos. Cuenta propia.' -> 'Ocupados. Cuenta propia'"""
    partes = [p for p in trozos(nombre) if not re.fullmatch(RELLENO, p, re.I)]
    return ". ".join(dict.fromkeys(partes))


def sobrantes(serie: Serie, fijos: set[str], frase: set[str]) -> list[str]:
    """Partes del nombre que concretan algo que la frase no dice ("Japón", "Hombres")."""
    raras = []
    for p in trozos(serie.nombre):
        propias = set(palabras(p)) - GENERICAS
        # "10 años" concreta una edad aunque la frase diga "84 años".
        edad = set(re.findall(r"\d+", p)) - frase
        if p not in fijos and (edad or (propias and not propias & frase)):
            raras.append(p)
    return raras


def candidatas(frase: str, dicho: Dicho | None, tablas: list[Tabla], ine: INE) -> list[Serie]:
    """Las series de esas tablas que mejor encajan. Sin `dicho`, valen todas las unidades."""
    dichas = set(palabras(frase)) | set(re.findall(r"\d+", frase))
    with ThreadPoolExecutor(6) as ex:
        listas = list(ex.map(ine.series, tablas))
    elegidas: dict[str, tuple[int, bool, int, Serie]] = {}
    # Con año, mejor la serie anual; sin año, la que tenga el dato más reciente.
    quiere_anual = dicho is None or (dicho.anio is not None and not dicho.periodo)
    for puesto, series in enumerate(listas):
        # Antes de recortar: si no, las series de toda la población ocupan el sitio.
        series = [
            s
            for s in series
            if not es_de_otro_origen(frase, s)
            and not es_de_otro_sexo(frase, s)
            and not es_de_otro_grupo(frase, s)
            and not no_es_el_cambio(frase, s)
            and not es_de_otro_alojamiento(frase, s)
        ]
        if not series:
            continue
        if dicho:
            series = [
                s
                for s in series
                if misma_unidad(s, dicho)
                and bool(re.search(CAMBIO, s.nombre, re.I)) == dicho.quiere_variacion
            ]
        partes = [set(trozos(s.nombre)) for s in series]
        fijos = set.intersection(*partes) if partes else set()
        puntuadas = sorted(
            ((len(sobrantes(s, fijos, dichas)), i, s) for i, s in enumerate(series)),
            key=lambda x: x[:2],
        )
        for n, _, s in puntuadas[:3]:
            if n <= 1 and s.codigo not in elegidas:
                elegidas[s.codigo] = (n, s.anual != quiere_anual, puesto, s)
    orden = [x[3] for x in sorted(elegidas.values(), key=lambda x: x[:3])]
    return solo_ventas(frase, orden)[:15]


PROVINCIAS = (
    r"almería|cádiz|córdoba|granada|huelva|jaén|huesca|teruel|palmas|tenerife|ávila|burgos|león"
    r"|palencia|salamanca|segovia|soria|valladolid|zamora|albacete|ciudad real|cuenca|guadalajara"
    r"|toledo|girona|lleida|tarragona|alicante|castellón|badajoz|cáceres|coruña|lugo|ourense"
    r"|pontevedra|araba|álava|bizkaia|gipuzkoa|ceuta|melilla"
)


def es_de_otro_lugar(frase: str, serie: Serie) -> bool:
    """La frase habla de Barcelona y la serie es de toda España, por ejemplo."""
    f, nombre = frase.lower().replace("euskadi", "país vasco"), serie.nombre.lower()
    if dichos := set(re.findall(LUGARES, f)):
        return not any(x in nombre for x in dichos)
    # Si la frase no dice lugar, habla de España. Basta el principio: «los catalanes», «Cataluña».
    suyos = re.findall(rf"\b(?:{LUGARES}|{PROVINCIAS})", nombre)
    vasco = {"país vasco": "vasc"}
    return bool(suyos) and not any(re.search(rf"\b{vasco.get(x, x[:3])}", f) for x in suyos)


def no_es_el_cambio(frase: str, serie: Serie) -> bool:
    """El error de la encuesta nunca sirve; lo que varía en un mes, solo si la frase lo dice."""
    nombre = f"{serie.nombre} {serie.tabla.tabla}".lower()
    if re.search(r"coeficientes? de variaci|error(?:es)? de muestreo", nombre):
        return True
    al_mes = re.search(r"variaci\w+ (?:mensual|trimestral)", serie.nombre.lower())
    return bool(al_mes) and not re.search(NO_ANUAL, normalizar(frase).lower())


OTROS_ALOJAMIENTOS = {
    "EOAC": r"camping",
    "EOAP": r"apartament",
    "EOTR": r"rural",
    "EOA": r"albergue",
}


def es_de_otro_alojamiento(frase: str, serie: Serie) -> bool:
    """«Las noches de hotel» no se miran en los albergues."""
    suyo = OTROS_ALOJAMIENTOS.get(serie.tabla.operacion)
    return bool(suyo) and not re.search(suyo, frase.lower())


def es_de_otro_origen(frase: str, serie: Serie) -> bool:
    """La frase habla de inmigrantes y la serie es de toda la población, o al revés."""
    f = frase.lower()
    if re.search(r"turis|visitant|viajer", f):
        return False  # las series de turistas no repiten que son extranjeros
    de_fuera = r"extranjer|inmigra|no pertenecientes"
    if re.search(r"\bextranjer[oa]s\b|\binmigrantes|\bmigrantes|extracomunitari", f):
        return not re.search(de_fuera, f"{serie.nombre} {serie.tabla.tabla}".lower())
    españoles = re.search(r"\bespañoles\b", f) and not re.search(r"extranjero\b", f)
    return bool(españoles) and bool(re.search(r"extranjera\b", serie.nombre.lower()))


def es_de_otro_sexo(frase: str, serie: Serie) -> bool:
    """La serie es solo de mujeres o de hombres y la frase no los nombra."""
    if re.search(
        r"mujer|hombre|sexo|género|brecha|femenin|masculin|madre|padre|niñ|ellas", frase.lower()
    ):
        return False
    return any(re.fullmatch(r"(?:hombres|mujeres|varones)", p, re.I) for p in trozos(serie.nombre))


# De dónde viene la gente. La serie tiene que nombrar el mismo sitio.
PROCEDENCIAS = (
    r"afric|magreb|marro|asia|chin[oa]s|latinoam|hispanoam|sudamer|iberoam|ruman|ucran|venez"
    r"|colomb|musulm|gitan"
)
# «El 90 % de las empresas»: lo que va detrás es de lo que se calcula el porcentaje. Las personas y
# los hogares no cuentan: cada serie los llama de una manera.
_PARTE_DE = r"(?:%|por ciento) de (?:las|los) (?:nuev[oa]s )?([a-zñáéíóú]{5,})"
_GENTE = (
    r"person|españ|ciudadan|hogar|famili|jóven|niñ|menor|mayor|mujer|hombre|trabajador|emplead"
    r"|ocupad|asalariad|parad|extranjer|inmigrant|migrant|habitant|adult|residente|veces|casos"
    r"|últim|adolesc|ancian|pensionist|inquilin|propietari|autónom|activ|contribuyent"
)
SECTORES = r"industri|construcci|agricultur|hosteler|sector servicios"
_EMPLEO_DE = r"\b(?:emple\w*|trabaj\w*|ocupad\w*|asalariad\w*|puestos|sector) (?:del? )?(?:\w+ )?"


def es_de_otro_grupo(frase: str, serie: Serie) -> bool:
    """La frase concreta un grupo que la serie no nombra, o al revés.

    «El empleo público» no se mira en todos los ocupados, ni la pobreza «o exclusión social» en la
    pobreza a secas. El modelo pequeño lo pasa por alto y saldría un veredicto con otra cifra.
    """
    f, nombre = frase.lower(), serie.nombre.lower()
    entero = f"{nombre} {serie.tabla.tabla.lower()}"
    partes = [p.lower() for p in trozos(serie.nombre)]
    raices = lambda x: set(re.findall(rf"\b(?:{PROCEDENCIAS})", x.replace("á", "a")))  # noqa: E731
    if (procedencias := raices(f)) and not procedencias & raices(entero):
        return True
    # «La temporalidad de las comunidades autónomas» habla de sus empleados, no de ese territorio.
    administra = r"(?:de|en) (?:las comunidades autónomas|los ayuntamientos|las entidades locales)"
    if re.search(rf"(?:tempor|emple|plantilla|interin)\w* {administra}", f):
        if not re.search(r"autonómic|administraci|local", nombre):
            return True
    if serie.tabla.operacion in ("EPA", "ETCL", "ECP", "EM", "EMCR"):
        # «Trabajadores extranjeros»: ni todos los extranjeros ni todos los trabajadores.
        if re.search(r"(?:trabajador\w*|ocupad\w*|emplead\w*) (?:extranjer|inmigra|migrant)", f):
            if not re.search(r"extranjer", nombre) or not re.search(r"ocupad|asalariad", nombre):
                return True
    if (m := re.search(_PARTE_DE, f)) and not re.match(_GENTE, m[1]):
        if m[1][:5] not in f"{entero} {serie.tabla.nombre_operacion.lower()}":
            return True
    # «Empresas de menos de diez trabajadores»: la serie tiene que ir por tamaño.
    if re.search(
        r"(?:empresas|pymes).*\b(?:de|tienen|con) (?:menos|más) de \w+ (?:trabaj|emple)", f
    ):
        if not re.search(r"\d+ (?:a|o|y) (?:\d+|más)|asalariados", nombre):
            return True
    publico, privado = (re.search(_EMPLEO_DE + x, f) for x in (r"públic", r"privad"))
    if publico and "privad" not in f and not re.search(r"públic|administraci", entero):
        return True
    if privado and "públic" not in f and "privad" not in entero:
        return True
    # «De 16 a 29 años» no es «de 25 a 29 años».
    edades = r"\b(\d+) (?:a|y) (\d+) años"
    dichas, suyas = (set(re.findall(edades, x)) for x in (f, nombre))
    if dichas and suyas and not dichas & suyas:
        return True
    if serie.tabla.operacion == "EPA":
        sectores = re.findall(SECTORES, f)
        if sectores and not any(x.removeprefix("sector ") in entero for x in sectores):
            return True
        ellas, ellos = (re.search(x, f) for x in (r"\bmujeres\b", r"\bhombres\b"))
        if ellas and not ellos and "mujeres" not in partes:
            return True
        if ellos and not ellas and "hombres" not in partes:
            return True
        edad = re.sub(r"\b16 y m[aá]s años", "", nombre)
        if re.search(r"\bjóvenes\b|juvenil", f) and not re.search(r"\d+ (?:a|y|años)", edad):
            return True
        trabajan = re.search(r"\bocupad[oa]s?\b|trabajando|con (?:trabajo|empleo)\b", f)
        if trabajan and "activ" not in f and {"activos", "inactivos"} & set(partes):
            return True
    # «La mitad no trabaja» es lo contrario de la tasa de empleo, y no todos buscan trabajo.
    no_trabajan = re.search(r"\bno (?:trabaja|tienen? (?:trabajo|empleo)|están? ocupad)", f)
    if no_trabajan and re.search(
        r"ocupad|tasas? de (?:empleo|paro|desempleo|actividad)|\bparad", nombre
    ):
        return True
    # Sin decirlo, el PIB es el real y el de todos: ni a precios corrientes ni por habitante.
    if re.search(r"producto interior|\bpib\b", entero):
        if re.search(r"precios corrientes|nominal", nombre) and not re.search(
            r"nominal|corriente|euros", f
        ):
            return True
        por_persona = r"per c[aá]pita|por habitante"
        if re.search(por_persona, nombre) and not re.search(por_persona, f):
            return True
    if re.search(r"exclusión social|pobreza [oy] exclusión", f):
        if not re.search(r"exclusión|arope", nombre):
            return True
    if re.search(r"\binquilin|de alquiler\b", f) and serie.tabla.operacion == "ECV":
        if not re.search(r"alquil|arrend|inquilin", entero):
            return True
        if "inferior al precio" in nombre and not re.search(r"inferior|debajo|social|antigua", f):
            return True
    if re.search(r"\bmedian[ao]\b", f):
        return "median" not in entero
    ricos = r"decil|percentil|quintil|cuartil|\bgana|\bric[oa]s|\bpobre"
    return bool(re.search(r"decil|percentil", entero)) and not re.search(ricos, f)


def solo_ventas(frase: str, series: list[Serie]) -> list[Serie]:
    """Las "viviendas transmitidas" incluyen herencias: no son ventas."""
    if not re.search(r"\b(?:vend|compr)", frase, re.I):
        return series
    return [s for s in series if "compraventa" in s.nombre.lower()] or series


INSTRUCCIONES = """Eliges qué series estadísticas del INE miden lo que afirma una frase.
Responde con los números de hasta 3 series, la mejor primero. Lista vacía si ninguna sirve.
Reglas:
- Tiene que medir la misma cosa, no algo parecido. Un tipo de interés no es un número de hipotecas.
- Si la frase no habla de un grupo (mujeres, jóvenes, una región, un sector), elige el total.
- Si la frase habla de un grupo, elige ese grupo y no el total.
- Añade la segunda y la tercera solo si también podrían medirlo.
- Si el tema no aparece en la lista, responde con la lista vacía."""
MAX_OPCIONES = 3


def elegir(frase: str, series: list[Serie], cliente: httpx.Client | None = None) -> list[int]:
    lista = "\n".join(f"{i}. {s.completa}" for i, s in enumerate(series, 1))
    esquema = {
        "type": "object",
        "properties": {
            "que_mide_la_frase": {"type": "string", "maxLength": 80},
            "numeros": {
                "type": "array",
                "maxItems": MAX_OPCIONES,
                "items": {"type": "integer", "minimum": 1, "maximum": len(series)},
            },
        },
        "required": ["que_mide_la_frase", "numeros"],
    }
    r = (cliente or httpx).post(
        OLLAMA,
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "format": esquema,
            "options": {"temperature": 0, "num_predict": 120, "num_ctx": 4096},
            "messages": [
                {"role": "system", "content": INSTRUCCIONES},
                {"role": "user", "content": f"Frase: {frase}\n\nSeries:\n{lista}"},
            ],
        },
        timeout=60,
    )
    r.raise_for_status()
    try:
        numeros = json.loads(r.json()["message"]["content"])["numeros"]
    except (ValueError, KeyError):
        return []
    return [n for n in dict.fromkeys(numeros) if 0 < n <= len(series)][:MAX_OPCIONES]


MISMA_COSA = """Decides si una serie estadística sirve para comprobar una frase. Sirve si cuenta \
lo mismo, aunque lo diga con otras palabras. No sirve si cuenta otra cosa del mismo tema. \
Responde solo "Sí" o "No"."""


def parecido(frase: str, serie: Serie, cliente: httpx.Client | None = None) -> float:
    """Probabilidad que da el modelo a que la serie mida lo que dice la frase, de 0 a 1.

    No se usa su respuesta, sino cuánto pesa el «Sí» frente al «No»: así se puede fijar un umbral
    con ejemplos, en vez de fiarse de un modelo pequeño que duda.
    """
    r = (cliente or httpx).post(
        OLLAMA,
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "logprobs": True,
            "top_logprobs": 10,
            "options": {"temperature": 0, "num_predict": 1, "num_ctx": 4096},
            "messages": [
                {"role": "system", "content": MISMA_COSA},
                {"role": "user", "content": f"Frase: {frase}\nSerie: {serie.completa}\n¿Sirve?"},
            ],
        },
        timeout=60,
    )
    r.raise_for_status()
    primeras = (r.json().get("logprobs") or [{}])[0].get("top_logprobs", [])
    peso = {"sí": 0.0, "si": 0.0, "no": 0.0}
    for t in primeras:
        palabra = t["token"].strip().lower()
        if palabra in peso:
            peso[palabra] += math.exp(t["logprob"])
    si = peso["sí"] + peso["si"]
    return si / (si + peso["no"]) if si else 0.0


def leer_dato(serie: Serie, anio: int | None, ine: INE, periodo: str | None = None) -> Dato | None:
    """El dato del periodo pedido o, si la frase no dice año, el último publicado."""
    ficha = ine.pedir(f"SERIE/{serie.codigo}?det=1")
    datos = [
        d
        for d in ine.pedir(f"DATOS_SERIE/{serie.codigo}?nult={400 if periodo else 80}")["Data"]
        if d["Valor"] is not None
    ]
    if not datos:
        return None
    escala = Decimal((ficha.get("Escala") or {}).get("Factor") or "1")
    unidad = (ficha.get("Unidad") or {}).get("Nombre") or ""
    valor = lambda d: Decimal(str(d["Valor"])) * escala  # noqa: E731
    es_anual = datos[-1]["FK_Periodo"] == 28
    por_anio = {1: 12, 3: 4}.get((ficha.get("Periodicidad") or {}).get("Id"))
    operacion = serie.tabla.operacion
    if periodo:
        if anio is None:
            return None
        suma_meses = operacion in SE_SUMAN and clase(unidad, serie.nombre) != "porcentaje"
        encontrado = _del_periodo(datos, anio, periodo, suma_meses)
        if encontrado is None:
            return None
        return Dato(valor=encontrado * escala, periodo=f"{anio}-{periodo}", unidad=unidad)
    if anio is None:
        if not es_anual and operacion in SE_SUMAN and clase(unidad, serie.nombre) != "porcentaje":
            return None  # "Vinieron 9 millones de turistas": no se sabe si en un mes o en un año
        ultimo = max(datos, key=lambda d: d["Fecha"])
        return Dato(valor=valor(ultimo), periodo=nombre_periodo(ultimo), unidad=unidad)
    del_anio = [d for d in datos if d["Anyo"] == anio]
    if es_anual and len(del_anio) == 1:
        return Dato(valor=valor(del_anio[0]), periodo=str(anio), unidad=unidad)
    if es_anual or len(del_anio) != por_anio:
        return None
    suma = sum((valor(d) for d in del_anio), Decimal(0))
    if clase(unidad, serie.nombre) in ("recuento", "euros") and operacion in SE_SUMAN:
        return Dato(valor=suma, periodo=f"suma de {anio}", unidad=unidad)
    if operacion in SE_PROMEDIAN:
        return Dato(valor=suma / por_anio, periodo=f"media de {anio}", unidad=unidad)
    return None


def _del_periodo(datos: list[dict], anio: int, periodo: str, suma_meses: bool) -> Decimal | None:
    """El valor de un mes o trimestre. Los tres meses solo se suman si la serie cuenta sucesos."""
    n = int(periodo[1:])
    suyos = {d["FK_Periodo"]: Decimal(str(d["Valor"])) for d in datos if d["Anyo"] == anio}
    if periodo[0] == "M":
        return suyos.get(n)
    if (n + 18) in suyos:
        return suyos[n + 18]
    meses = [suyos.get(m) for m in range(3 * n - 2, 3 * n + 1)]
    return sum(meses) if suma_meses and None not in meses else None


def leer_tramo(serie: Serie, dicho: Dicho, ine: INE) -> Cambio | None:
    """La suma de enero a un mes, o el cambio frente al trimestre anterior o a un año antes."""
    if dicho.anio is None:
        return None
    datos = [
        d
        for d in ine.pedir(f"DATOS_SERIE/{serie.codigo}?nult=400")["Data"]
        if d["Valor"] is not None
    ]
    valores = {(d["Anyo"], d["FK_Periodo"]): Decimal(str(d["Valor"])) for d in datos}
    trimestral = any(19 <= p <= 22 for _, p in valores)
    if not trimestral and not any(p <= 12 for _, p in valores):
        return None  # es anual
    n, de_mes = int(dicho.periodo[1:]), dicho.periodo[0] == "M"
    if trimestral and de_mes:
        if dicho.tramo != "hasta" or n % 3:
            return None
        n = n // 3
    elif not trimestral and not de_mes:
        n = 3 * n  # "el tercer trimestre" acaba en septiembre
    base, largo = (18, 4) if trimestral else (0, 12)
    nombre = lambda a, p: f"{a}-T{p}" if trimestral else f"{a}-M{p:02}"  # noqa: E731
    suma = serie.tabla.operacion in SE_SUMAN
    escala = _escala(serie, ine)
    if dicho.cuenta == "suma":
        partes = [valores.get((dicho.anio, base + p)) for p in range(1, n + 1)]
        if not suma or None in partes:
            return None
        total = sum(partes) * escala
        return Cambio(
            cuenta="suma",
            bajo=total,
            alto=total,
            inicio=nombre(dicho.anio, 1),
            fin=nombre(dicho.anio, n),
            valor_inicio=partes[0] * escala,
            valor_fin=partes[-1] * escala,
        )
    # "El tercer trimestre" son tres meses en una serie mensual: se comparan los tres.
    trimestre = not trimestral and not de_mes and dicho.tramo == "anual"
    if dicho.cuenta == "variacion" and (dicho.tramo == "hasta" or trimestre):
        primero = n - 2 if trimestre else 1
        b, a = (
            [valores.get((anio, base + p)) for p in range(primero, n + 1)]
            for anio in (dicho.anio, dicho.anio - 1)
        )
        if not (suma or trimestre) or None in a + b or sum(a) <= 0:
            return None
        cambio = (sum(b) / sum(a) - 1) * 100
        return Cambio(
            cuenta="variacion",
            bajo=cambio,
            alto=cambio,
            inicio=nombre(dicho.anio, primero),
            fin=nombre(dicho.anio, n),
            valor_inicio=sum(a) * escala,
            valor_fin=sum(b) * escala,
        )
    if suma and dicho.cuenta == "diferencia":
        return None  # "3.000 hipotecas menos en mayo": ¿que en abril o que hace un año?
    if dicho.tramo == "hasta":
        antes = (dicho.anio - 1, largo)
    elif dicho.tramo == "anual":
        antes = (dicho.anio - 1, n)
    else:
        paso = 1 if trimestral or de_mes else 3
        antes = (dicho.anio, n - paso) if n > paso else (dicho.anio - 1, largo + n - paso)
    despues = (dicho.anio, n)
    if serie.tabla.operacion in AL_EMPEZAR and trimestral and dicho.tramo != "anual":
        # El dato del trimestre 3 es el del 1 de julio: lo que crece en él se ve en el del 4.
        antes = (dicho.anio, 1 if dicho.tramo == "hasta" else n)
        despues = (dicho.anio, n + 1) if n < 4 else (dicho.anio + 1, 1)
    a, b = valores.get((antes[0], base + antes[1])), valores.get((despues[0], base + despues[1]))
    if a is None or b is None:
        return None
    a, b = a * escala, b * escala
    if dicho.cuenta == "variacion" and a <= 0:
        return None
    cambio = b - a if dicho.cuenta == "diferencia" else (b / a - 1) * 100
    return Cambio(
        cuenta=dicho.cuenta,
        bajo=cambio,
        alto=cambio,
        inicio=nombre(*antes),
        fin=nombre(*despues),
        valor_inicio=a,
        valor_fin=b,
    )


def leer_cambio(serie: Serie, dicho: Dicho, ine: INE, quitar: int = 0) -> Cambio | None:
    """Cuánto cambia la serie entre las dos fechas de la frase, en % o en cantidad.

    "Desde 2018" no dice el mes, así que hay varias lecturas y se devuelve el intervalo:
    - Precios: desde cada mes de 2018 hasta el último dato.
    - Lo demás: el mismo mes de los dos años, para no confundir el cambio con la temporada, y el
      año completo. Lo que se suma, como los turistas, solo por años completos.

    Con `quitar`, no cuenta los últimos datos: es lo que se sabía hace uno o dos meses.
    """
    datos = [
        d
        for d in ine.pedir(f"DATOS_SERIE/{serie.codigo}?nult=400")["Data"]
        if d["Valor"] is not None
    ]
    if not datos:
        return None
    datos.sort(key=lambda d: d["Fecha"])
    datos = datos[: len(datos) - quitar]
    por_anio: dict[int, dict[int, Decimal]] = {}
    for d in datos:
        por_anio.setdefault(d["Anyo"], {})[d["FK_Periodo"]] = Decimal(str(d["Valor"]))
    es_anual = datos[-1]["FK_Periodo"] == 28
    completos = [
        a for a, v in por_anio.items() if es_anual or len(v) == max(map(len, por_anio.values()))
    ]
    suma = serie.tabla.operacion in SE_SUMAN
    fin = dicho.anio or (max(completos, default=0) if suma else datos[-1]["Anyo"])
    inicio = dicho.desde or fin - dicho.hace
    if inicio not in completos or fin not in por_anio or fin <= inicio:
        return None
    if dicho.anio and fin not in completos:
        return None
    resta = dicho.cuenta == "diferencia"
    media = lambda a: (  # noqa: E731
        sum(por_anio[a].values()) / (1 if resta and suma else len(por_anio[a]))
    )
    pares = []  # (valor inicial, valor final, fecha inicial, fecha final); el primero se enseña
    if (es_anual or suma or dicho.anio) and dicho.hace != 1 or es_anual or suma:
        pares.append((media(inicio), media(fin), str(inicio), str(fin)))
    if not es_anual and not suma:
        ultimo = datos[-1] if not dicho.anio else [d for d in datos if d["Anyo"] == fin][-1]
        k, v = ultimo["FK_Periodo"], Decimal(str(ultimo["Valor"]))
        nombres = {d["FK_Periodo"]: nombre_periodo(d) for d in datos if d["Anyo"] == inicio}
        pares.append((por_anio[inicio][k], v, nombres[k], nombre_periodo(ultimo)))
        if _de_precios(serie):
            if not dicho.anio:
                pares += [(x, v, nombres[p], "") for p, x in por_anio[inicio].items() if p != k]
        elif not dicho.anio and dicho.hace != 1 and max(completos) > inicio:
            pares.append((media(inicio), media(max(completos)), "", ""))
    if any(a <= 0 for a, *_ in pares):
        return None
    if resta:
        escala = _escala(serie, ine)
        pares = [(a * escala, b * escala, *resto) for a, b, *resto in pares]
    cambios = [b - a if resta else (b / a - 1) * 100 for a, b, *_ in pares]
    a, b, desde, hasta = pares[0]
    return Cambio(
        cuenta=dicho.cuenta,
        bajo=min(cambios),
        alto=max(cambios),
        inicio=desde,
        fin=hasta,
        valor_inicio=a,
        valor_fin=b,
    )


def _escala(serie: Serie, ine: INE) -> Decimal:
    ficha = ine.pedir(f"SERIE/{serie.codigo}?det=1")
    return Decimal((ficha.get("Escala") or {}).get("Factor") or "1")


def _por_anios(codigo: str, ine: INE) -> dict[int, Decimal]:
    """El total de cada año completo."""
    anios: dict[int, list[Decimal]] = {}
    anual = False
    for d in ine.pedir(f"DATOS_SERIE/{codigo}?nult=400")["Data"]:
        if d["Valor"] is not None:
            anios.setdefault(d["Anyo"], []).append(Decimal(str(d["Valor"])))
            anual = d["FK_Periodo"] == 28
    lleno = 1 if anual else max(map(len, anios.values()), default=1)
    return {a: sum(v) for a, v in anios.items() if len(v) == lleno}


def leer_suma(serie: Serie, dicho: Dicho, ine: INE) -> Cambio | None:
    """Lo que suma un flujo, como las llegadas, en varios años completos.

    "Desde 2018" puede contar 2018 o no: el intervalo va de una lectura a la otra.
    """
    if serie.tabla.operacion not in SE_SUMAN:
        return None
    total = _por_anios(serie.codigo, ine)
    empalme = None
    fin = dicho.anio or max(total, default=0)
    primero = dicho.desde or fin - dicho.hace + 1
    if serie.anterior and primero < min(total):
        empalme = min(total) - 1
        antes = _por_anios(serie.anterior, ine)
        total = {a: v for a, v in antes.items() if a <= empalme} | total
    pedidos = range(primero, fin + 1)
    if fin < primero or not all(a in total for a in pedidos):
        return None
    escala = _escala(serie, ine)
    alto = sum(total[a] for a in pedidos) * escala
    sin_primero = alto - total[primero] * escala if dicho.desde and fin > primero else alto
    return Cambio(
        cuenta="suma",
        bajo=min(alto, sin_primero),
        alto=max(alto, sin_primero),
        inicio=str(primero),
        fin=str(fin),
        valor_inicio=total[primero] * escala,
        valor_fin=total[fin] * escala,
        empalme=empalme,
    )


def _de_precios(serie: Serie) -> bool:
    return bool(re.search(r"índice", serie.unidad, re.I)) and bool(
        re.search(r"preci|\bipc|\bipv", f"{serie.tabla.nombre_operacion} {serie.tabla.tabla}", re.I)
    )


def nombre_periodo(d: dict) -> str:
    p = d["FK_Periodo"]
    if 1 <= p <= 12:
        return f"{d['Anyo']}-M{p:02}"
    return f"{d['Anyo']}-T{p - 18}" if 19 <= p <= 22 else str(d["Anyo"])


def clase(unidad: str, nombre: str) -> str:
    u = unidad.lower()
    if "tasa bruta" in nombre.lower() or "por mil" in u:
        return "por mil"
    if re.search(r"porcentaje|proporci|tasa", u) or re.search(CAMBIO, nombre, re.I):
        return "porcentaje"
    if "índice" in u:
        return "índice"
    if "euro" in u:
        return "euros"
    return "años" if u.startswith("año") else "recuento"


def margen(dicho: Dicho) -> Decimal:
    """Media unidad de la última cifra escrita; en números grandes, un 2 % como mínimo.

    Si la frase avisa de que no es exacta («ronda el 10 %»), un 10 %.
    """
    exacto = _margen_exacto(dicho)
    return max(exacto, dicho.valor * TOLERANCIA_APROXIMADA) if dicho.aproximada else exacto


def _margen_exacto(dicho: Dicho) -> Decimal:
    exponente = dicho.valor.normalize().as_tuple().exponent
    if "," in dicho.texto:
        exponente = -len(dicho.texto.split(",")[1])
    if dicho.valor < 1000:
        return Decimal(1).scaleb(min(exponente, 0)) / 2
    return max(
        dicho.valor * Decimal("0.02"), min(Decimal(1).scaleb(exponente) / 2, dicho.valor / 10)
    )


class Resultado(BaseModel):
    se_cumple: bool | None
    motivo: str
    otra_magnitud: bool = False
    hace_poco: str = ""  # hasta cuándo se cumplía, si ya no
    incompleto: bool = False  # el tiempo que falta por contar podría cambiar el resultado
    dudoso: list[str] = []  # con otros trimestres sí se cumple: el de partida y el final
    revisado: bool = False  # la diferencia es tan pequeña que puede ser una revisión del INE
    al_mes: list[Decimal] = []  # un salario anual repartido en 14 y en 12 pagas
    serie: Serie | None = None
    dato: Dato | None = None
    dicho: Dicho | None = None
    cambio: Cambio | None = None


Elector = Callable[[str, list[Serie]], list[int]]


def buscar_tablas(consulta: str, buscador: Buscador) -> list[Tabla]:
    # Las cifras y los años despistan al buscador: solo importa el tema.
    tema = re.sub(r"\d[\d.,]*", " ", consulta)
    return [t for t in buscador.buscar(tema, 25) if t.operacion not in PROYECCIONES][:12]


def comparar(frase: str, dicho: Dicho, serie: Serie, ine: INE) -> Resultado:
    """Compara con la serie o, si no tiene el dato, con otra versión de la misma cifra."""
    primero, versiones = None, [serie, *serie.otras]
    if dicho.periodo and all(s.anual for s in versiones):
        versiones = ine.gemelas(serie) or versiones
    for s in versiones:
        r = _comparar(frase, dicho, s, ine)
        # Con un dato válido se para, cuadre o no: seguir sería buscar el que cuadre.
        if r.se_cumple is not None or r.otra_magnitud or r.incompleto or r.hace_poco or r.dudoso:
            return r
        primero = primero or r
    return primero


def caducado(dato: Dato, hoy: date) -> bool:
    return int(re.search(r"\d{4}", dato.periodo)[0]) < hoy.year - ANTIGUEDAD


def _meses_hasta(periodo: str, hoy: date) -> int:
    """Los meses que han pasado desde que acabó un periodo como «2025», «2025-T3» o «2025-M08»."""
    anio, _, p = periodo.partition("-")
    mes = 12 if not p else int(p[1:]) * (3 if p[0] == "T" else 1)
    return 12 * (hoy.year - int(anio)) + hoy.month - mes


def _comparar(frase: str, dicho: Dicho, serie: Serie, ine: INE) -> Resultado:
    """Lee el dato y hace la cuenta. Si algo no encaja, no hay veredicto y se dice por qué."""
    no = lambda motivo, **k: Resultado(se_cumple=None, motivo=motivo, serie=serie, dicho=dicho, **k)  # noqa: E731
    if es_de_otro_lugar(frase, serie):
        return no("no es del lugar que dice la frase")
    if es_de_otro_origen(frase, serie) or es_de_otro_grupo(frase, serie):
        return no("no es del grupo que dice la frase")
    signo = _signo(frase)
    if dicho.acumula:
        return _comparar_cambio(dicho, serie, ine, signo, no)
    try:
        dato = leer_dato(serie, dicho.anio, ine, dicho.periodo)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        dato = None
    if dato is None:
        return no("no hay un dato claro para ese periodo")
    if dicho.anio is None and caducado(dato, ine.hoy):
        return no(f"su último dato es antiguo ({dato.periodo}) y la frase habla de ahora")
    if clase(dato.unidad, serie.nombre) != dicho.unidad:
        return no("usa otra unidad", dato=dato)
    real, n_dicho = dato.valor, dicho.valor
    if pagas := _al_mes(frase, serie, real):
        # No dice en cuántas pagas. Basta con que cuadre una de las dos; la respuesta enseña ambas.
        real = min(pagas, key=lambda x: abs(x - n_dicho))
    if dicho.quiere_variacion:
        real *= signo  # "cayó más de un 5 %": se compara cuánto cae
    elif not serie.segura and (not real or not Decimal("0.2") < n_dicho / real < 5):
        return no("tiene otro orden de magnitud", dato=dato, otra_magnitud=True)
    elif not serie.segura and dicho.operador == "mas" and real > n_dicho * DE_SOBRA:
        # Nadie dice «más de 25 millones» si son 42: la serie mide otra cosa.
        return no("supera de sobra la cifra", dato=dato, otra_magnitud=True)
    ok = {
        "mas": real > n_dicho,
        "menos": real < n_dicho,
        "igual": abs(real - n_dicho) <= margen(dicho),
    }[dicho.operador]
    if not ok and dicho.quiere_variacion and _puede_ser_revision(dicho, serie, real):
        return no("puede ser una revisión", dato=dato, revisado=True)
    return Resultado(se_cumple=ok, motivo="", serie=serie, dato=dato, dicho=dicho, al_mes=pagas)


def _al_mes(frase: str, serie: Serie, anual: Decimal) -> list[Decimal]:
    """La encuesta de salarios es anual y la gente habla de lo que cobra al mes."""
    if serie.tabla.operacion != "EAES":
        return []
    if not re.search(r"\bal mes\b|\bmensual|cada mes", frase.lower()):
        return []
    return [(anual / n).quantize(Decimal("0.01")) for n in (14, 12)]


def _puede_ser_revision(dicho: Dicho, serie: Serie, real: Decimal) -> bool:
    """El INE publica un mes o un trimestre como provisional y luego lo corrige, y el de hace un año
    también. El IPC no: su margen es otro."""
    return (
        dicho.periodo is not None
        and dicho.unidad == "porcentaje"
        and dicho.operador == "igual"
        and not _de_precios(serie)
        and abs(real - dicho.valor) <= MARGEN_REVISADO
    )


def _signo(frase: str) -> int:
    """-1 si la cifra es una bajada. Manda el verbo más cercano que va antes de ella."""
    t = sin_contexto(normalizar(frase).lower())
    encontradas = cifras(t)
    if len(encontradas) == 1:
        antes, detras = t[: encontradas[0].start()], t[encontradas[0].end() :]
        if not re.match(r" ?(?:%|por ciento) menos\b", detras):
            for v in reversed(list(re.finditer(VERBOS, antes))):
                if re.match(BAJA, antes[v.start() :]):
                    return -1
                if re.match(SUBE, antes[v.start() :]):
                    return 1
    return -1 if re.search(BAJA, t) else 1


def _cuadra(dicho: Dicho, c: Cambio, signo: int) -> bool:
    """Basta con que cuadre una de las lecturas razonables; la respuesta enseña el intervalo."""
    bajo, alto = sorted((c.bajo * signo, c.alto * signo))
    m = margen(dicho)
    return {
        "mas": alto > dicho.valor,
        "menos": bajo < dicho.valor and alto > 0,
        "igual": bajo - m <= dicho.valor <= alto + m,
    }[dicho.operador]


def _ambiguo(dicho: Dicho, serie: Serie, c: Cambio) -> bool:
    """Una tasa que pasa del 10 al 8 % baja 2 puntos o un 20 %.

    Si la frase habla de un 40 % y la tasa era del 15 %, no pueden ser puntos.
    """
    es_tasa = clase(serie.unidad, serie.nombre) == "porcentaje"
    return es_tasa and c.cuenta == "variacion" and dicho.valor <= c.valor_inicio


def _con_otro_trimestre(dicho: Dicho, serie: Serie, ine: INE, signo: int) -> list[str]:
    """Los dos trimestres con los que sí se cumpliría, o nada.

    «Desde 2022» no dice el trimestre. La cuenta normal compara el mismo de los dos años, pero otra
    persona puede partir de cualquiera de ese año o del último del anterior, y acabar en cualquiera
    de los cuatro últimos, si no se sabe cuándo lo dijo. No es falso: depende.
    """
    if dicho.tramo or dicho.anio or not dicho.desde or dicho.cuenta == "suma":
        return []
    if serie.tabla.operacion not in SE_PROMEDIAN or serie.anual:
        return []
    datos = [
        d
        for d in ine.pedir(f"DATOS_SERIE/{serie.codigo}?nult=400")["Data"]
        if d["Valor"] is not None
    ]
    datos.sort(key=lambda d: d["Fecha"])
    if not datos or not 19 <= datos[-1]["FK_Periodo"] <= 22:
        return []
    escala = _escala(serie, ine)
    for ultimo, d in product(reversed(datos[-1 if ine.fecha else -4 :]), datos):
        final = Decimal(str(ultimo["Valor"]))
        ultimo_de_antes = (d["Anyo"], d["FK_Periodo"]) == (dicho.desde - 1, 22)
        a = Decimal(str(d["Valor"]))
        if a <= 0 or d["Fecha"] >= ultimo["Fecha"]:
            continue
        if not (d["Anyo"] == dicho.desde or ultimo_de_antes):
            continue
        cambio = (final - a) * escala if dicho.cuenta == "diferencia" else (final / a - 1) * 100
        c = Cambio(
            cuenta=dicho.cuenta,
            bajo=cambio,
            alto=cambio,
            inicio=nombre_periodo(d),
            fin=nombre_periodo(ultimo),
            valor_inicio=a,
            valor_fin=final,
        )
        if _cuadra(dicho, c, signo):
            return [c.inicio, c.fin]
    return []


def _comparar_cambio(dicho: Dicho, serie: Serie, ine: INE, signo: int, no) -> Resultado:
    try:
        lector = leer_suma if dicho.cuenta == "suma" else leer_cambio
        c = (leer_tramo if dicho.tramo else lector)(serie, dicho, ine)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        c = None
    if c is None:
        return no("no tiene datos de esas dos fechas")
    if _ambiguo(dicho, serie, c):
        return no("una tasa puede bajar en puntos o en %")
    if c.cuenta == "variacion":
        valor, unidad = (c.valor_fin / c.valor_inicio - 1) * 100, "Porcentaje"
    else:
        valor = c.alto if c.cuenta == "suma" else c.valor_fin - c.valor_inicio
        unidad = serie.unidad
    dato = Dato(valor=valor, periodo=c.fin, unidad=unidad)
    if dicho.anio is None and caducado(dato, ine.hoy):
        return no(f"su último dato es antiguo ({dato.periodo}) y la frase habla de ahora")
    alto, m = max(c.bajo * signo, c.alto * signo), margen(dicho)
    ok = _cuadra(dicho, c, signo)
    if c.cuenta != "variacion" and not ok:
        if not serie.segura and alto > 0 and not Decimal("0.2") < dicho.valor / alto < 5:
            return no("tiene otro orden de magnitud", dato=dato, cambio=c, otra_magnitud=True)
        # Al total le falta el año en curso: puede que con él se llegue.
        faltan = 0 if dicho.anio else ine.hoy.year - int(c.fin[:4])
        if c.cuenta == "suma" and alto < dicho.valor <= alto + c.valor_fin * faltan + m:
            return no("falta contar el año en curso", dato=dato, cambio=c, incompleto=True)
    if not ok and (otro := _con_otro_trimestre(dicho, serie, ine, signo)):
        return no("depende del trimestre", dato=dato, cambio=c, dudoso=otro)
    if not ok and c.cuenta == "variacion" and _puede_ser_revision(dicho, serie, c.alto * signo):
        return no("puede ser una revisión", dato=dato, cambio=c, revisado=True)
    if not ok and c.cuenta == "variacion" and dicho.anio is None and _de_precios(serie):
        # Una media anual se queda atrás y la frase habla de hoy: los precios han seguido.
        if _meses_hasta(c.fin, ine.hoy) > AL_DIA:
            return no("no llega hasta hoy", dato=dato, cambio=c, incompleto=True)
        # Sin fecha, la frase pudo decirse hace un par de meses, con los datos de entonces.
        for quitar in () if ine.fecha else (1, 2):
            antes = leer_cambio(serie, dicho, ine, quitar)
            if antes and int(antes.fin[:4]) == int(c.fin[:4]) and _cuadra(dicho, antes, signo):
                return no("se cumplía hace poco", dato=dato, cambio=c, hace_poco=antes.fin)
    return Resultado(se_cumple=ok, motivo="", serie=serie, dato=dato, dicho=dicho, cambio=c)
