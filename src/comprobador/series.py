"""Juzga una cifra con las tablas del INE que encuentra el buscador.

El código busca las series candidatas y hace la cuenta. El LLM solo elige cuál mide lo que dice la
frase. No ve ni los datos ni la cifra de la frase, para que no escoja la que le cuadra.
Ante la duda, no hay veredicto.
"""

import json
import math
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from functools import cache
from typing import Literal

import httpx
from pydantic import BaseModel

from .buscar import DATOS, Buscador, Tabla, palabras
from .extraer import MODELO, OLLAMA, normalizar

API = "https://servicios.ine.es/wstempus/js/ES"
# Proyecciones: no son datos observados.
PROYECCIONES = {"PROP", "PROH"}
# Operaciones cuyos meses o trimestres se suman para dar el año. En las demás no se suma.
SE_SUMAN = {
    "FR", "EG", "HPT", "ETDP", "EH", "SM", "EOH", "ECM", "ENSD", "EMCR",
    "MNPN", "MNPD", "MNPM", "MNP_RP", "ANES", "TV", "TF", "EOAC", "EOAP", "EOTR", "EOA", "OAT",
}  # fmt: skip
# Operaciones que cuentan lo que hay en un momento: en el año se usa la media.
SE_PROMEDIAN = {"EPA", "ECP", "VTE", "ETCL", "PERE"}
GENERICAS = set(
    palabras(
        "total nacional españa ambos sexos ambas nacionalidades todas edades grupos dato base "
        "valor absoluto numero personas mensual anual trimestral nueva general media porcentaje "
        "todos paises continentes categorias conjunto poblacion"
    )
)
CAMBIO = r"variaci|acumulad|diferencia|incremento"
MAX_SERIES = 3000
UNIDADES = DATOS / "unidades_ine.json"
# Partes que no dicen qué se mide.
RELLENO = (
    r"(?:total(?: nacional)?|nacional|españa|dato base|ambos sexos|ambas nacionalidades|número|"
    r"todas las edades|valor absoluto|valor|anual|mensual|trimestral|base \d+|base nueva|"
    r"cnae[- ]?\d+|(?:de )?16 y m[aá]s años|total(?: de)? (?:edad\w*|categorías)|hvd|"
    r"serie original|personas|total grupos de edad|todos los .*)"
)


class Dicho(BaseModel):
    """La cifra de la frase, leída por código."""

    valor: Decimal
    texto: str
    unidad: Literal["porcentaje", "euros", "años", "recuento"]
    operador: Literal["igual", "mas", "menos"]
    anio: int | None
    es_cambio: bool


class Serie(BaseModel):
    codigo: str
    nombre: str
    tabla: Tabla
    anual: bool = False
    unidad: str = ""  # el nombre que le da el INE; vacío si no se sabe
    otras: list["Serie"] = []  # la misma cifra en otras tablas, por si esta no tiene el dato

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


def leer_cifra(frase: str) -> Dicho | None:
    """Solo acepta frases con una cifra. Los años y las edades no cuentan."""
    t = normalizar(frase).lower()
    anios = set(re.findall(r"\b(?:19|20)\d\d\b(?! ?(?:%|euros|personas))", t))
    if len(anios) > 1:
        return None
    t = re.sub(r"\b(?:19|20)\d\d\b(?! ?(?:%|euros|personas))", " ", t)
    t = re.sub(r"(?:menores|mayores|más|menos) de \d+ años|entre \d+ y \d+ años", " ", t)
    # "134743 millones" ya viene multiplicado por normalizar().
    cifras = list(re.finditer(r"\d+(?:,\d+)?", t))
    if len(cifras) != 1:
        return None
    m = cifras[0]
    detras, delante = t[m.end() :], t[: m.start()]
    if re.match(r" ?(?:%|por ciento)", detras):
        unidad = "porcentaje"
    elif re.match(r" ?(?:de )?(?:€|euros)", detras):
        unidad = "euros"
    elif re.match(r" años", detras):
        unidad = "años"
    else:
        unidad = "recuento"
    operador = "igual"
    if re.search(r"(?:más de|supera\w*|por encima del?|al menos)(?: los| las| el)? *$", delante):
        operador = "mas"
    elif re.search(r"(?:menos de|por debajo del?|no llega\w* a)(?: los| las| el)? *$", delante):
        operador = "menos"
    cambio = re.search(r"\b(?:sub[ei]|baj[aóe]|crec|aument|ca[eyí]|dispar|desplom|reduc)", t)
    return Dicho(
        valor=Decimal(m[0].replace(",", ".")),
        texto=m[0],
        unidad=unidad,
        operador=operador,
        anio=int(anios.pop()) if anios else None,
        es_cambio=bool(cambio),
    )


def ocultar_cifra(frase: str) -> str:
    """Cambia la cifra por X, para que la elección de la serie no dependa de ella."""
    sin_anios = r"(?!(?:19|20)\d\d\b(?! ?(?:%|euros|personas)))"
    edades = r"(?! ?(?:y \d+ )?años\b)(?! y \d+ años)"
    return re.sub(rf"\b{sin_anios}\d[\d.]*(?:,\d+)?(?![\d.,]*\d){edades}", "X", frase)


class INE:
    """Lee tablas y series de la API, con memoria para no repetir peticiones."""

    def __init__(self, cliente: httpx.Client | None = None):
        self.cliente = cliente or httpx.Client(timeout=12, follow_redirects=True)
        self._memoria: dict[str, object] = {}

    def pedir(self, ruta: str):
        if ruta not in self._memoria:
            r = self.cliente.get(f"{API}/{ruta}")
            r.raise_for_status()
            self._memoria[ruta] = r.json() if r.text.strip() else []
        return self._memoria[ruta]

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
def _unidades() -> dict[str, str]:
    return json.loads(UNIDADES.read_text(encoding="utf-8"))


def nombre_unidad(codigo: int | None) -> str:
    return _unidades().get(str(codigo), "")


def misma_unidad(serie: Serie, dicho: "Dicho") -> bool:
    """Si la unidad no se conoce, no se descarta: se comprobará al leer el dato."""
    return not serie.unidad or clase(serie.unidad, serie.nombre) == dicho.unidad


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
    quiere_anual = dicho is None or dicho.anio is not None
    for puesto, series in enumerate(listas):
        if not series:
            continue
        if dicho:
            quiere_cambio = dicho.es_cambio and dicho.unidad == "porcentaje"
            series = [
                s
                for s in series
                if misma_unidad(s, dicho)
                and bool(re.search(CAMBIO, s.nombre, re.I)) == quiere_cambio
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


def leer_dato(serie: Serie, anio: int | None, ine: INE) -> Dato | None:
    """El dato del año pedido o, si la frase no dice año, el último publicado."""
    ficha = ine.pedir(f"SERIE/{serie.codigo}?det=1")
    datos = [
        d
        for d in ine.pedir(f"DATOS_SERIE/{serie.codigo}?nult=80")["Data"]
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
    """Media unidad de la última cifra escrita; en números grandes, un 2 % como mínimo."""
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
    serie: Serie | None = None
    dato: Dato | None = None
    dicho: Dicho | None = None


Elector = Callable[[str, list[Serie]], list[int]]


def buscar_tablas(consulta: str, buscador: Buscador) -> list[Tabla]:
    # Las cifras y los años despistan al buscador: solo importa el tema.
    tema = re.sub(r"\d[\d.,]*", " ", consulta)
    return [t for t in buscador.buscar(tema, 25) if t.operacion not in PROYECCIONES][:12]


def comparar(frase: str, dicho: Dicho, serie: Serie, ine: INE) -> Resultado:
    """Compara con la serie o, si no tiene el dato, con otra versión de la misma cifra."""
    primero = None
    for s in [serie, *serie.otras]:
        r = _comparar(frase, dicho, s, ine)
        # Con un dato válido se para, cuadre o no: seguir sería buscar el que cuadre.
        if r.se_cumple is not None or r.otra_magnitud:
            return r
        primero = primero or r
    return primero


def _comparar(frase: str, dicho: Dicho, serie: Serie, ine: INE) -> Resultado:
    """Lee el dato y hace la cuenta. Si algo no encaja, no hay veredicto y se dice por qué."""
    no = lambda motivo, **k: Resultado(se_cumple=None, motivo=motivo, serie=serie, dicho=dicho, **k)  # noqa: E731
    try:
        dato = leer_dato(serie, dicho.anio, ine)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        dato = None
    if dato is None:
        return no("no hay un dato claro para ese periodo")
    if clase(dato.unidad, serie.nombre) != dicho.unidad:
        return no("usa otra unidad", dato=dato)
    real, n_dicho = dato.valor, dicho.valor
    if dicho.es_cambio and dicho.unidad == "porcentaje":
        if re.search(r"\b(?:baj|ca[eyí]|desplom|reduc|descend)", frase.lower()):
            n_dicho = -n_dicho
    elif not real or not Decimal("0.2") < n_dicho / real < 5:
        return no("tiene otro orden de magnitud", dato=dato, otra_magnitud=True)
    ok = {
        "mas": real > n_dicho,
        "menos": real < n_dicho,
        "igual": abs(real - n_dicho) <= margen(dicho),
    }[dicho.operador]
    return Resultado(se_cumple=ok, motivo="", serie=serie, dato=dato, dicho=dicho)
