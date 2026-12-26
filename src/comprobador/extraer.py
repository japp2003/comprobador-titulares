"""El LLM lee el titular y rellena una ficha. No juzga ni hace cuentas."""

import os
import re
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, BeforeValidator, WithJsonSchema

from .buscar import palabras
from .letras import a_cifras
from .vocabulario import VOCABULARIO, VOCABULARIO_ECONOMIA

# Dentro de Docker, Ollama está en otra dirección: la pone compose.yaml.
SERVIDOR = os.environ.get("COMPROBADOR_OLLAMA", "http://127.0.0.1:11434").rstrip("/")
OLLAMA = f"{SERVIDOR}/api/chat"
MODELO = os.environ.get("COMPROBADOR_MODELO", "qwen3.5:4b")

Pais = Literal["ES", "EU27_2020", "DE", "FR", "otro"]

# Al modelo se le pide un número (con texto se atascaba); se guarda como texto por los decimales.
Cifra = Annotated[
    str | None,
    BeforeValidator(lambda v: str(v) if isinstance(v, int | float) else v),
    WithJsonSchema({"anyOf": [{"type": "number"}, {"type": "null"}]}),
]

INSTRUCCIONES = """Lees una frase en español sobre economía o población y rellenas una ficha JSON.
No digas si es verdad. No inventes: lo que el texto no diga va como null.

- indicador: paro, inflacion, pib, vivienda, poblacion (habitantes), extranjeros (cuántos
  extranjeros o inmigrantes viven), inmigracion (cuántos llegan en un año), saldo_migratorio
  (llegadas menos salidas), nacimientos, defunciones, u otro.
- forma:
  "nivel": da la cifra de un indicador en un año. La inflación, el crecimiento del PIB y la subida
     de la vivienda ya son variaciones anuales: "la vivienda subió un 5 %" es nivel con cifra 5, y
     "el PIB cayó un 3 %" es nivel con cifra -3.
  "relacion": compara dos años o dos países. "El paro subió un 5 %" es relación entre dos años.
  "otra": causas, previsiones, opiniones, récords o cualquier cosa que no sea lo anterior.
- pais y anio: aquello de lo que se habla. En un cambio "de A a B", anio es B y anio_ref es A.
- pais_ref y anio_ref: aquello con lo que se compara.
- Países: ES España, DE Alemania, FR Francia, EU27_2020 Unión Europea o media europea, otro.
- sentido (solo relación): "mayor" si sube o es más alto, "menor" si baja o es más bajo, "igual".
- cifra: el número, con punto decimal y sin símbolos. "El doble" es 2 y "la mitad" es 0.5.
- cifra_ref: solo en frases "del X al Y". Entonces cifra es Y, cifra_ref es X y forma es "nivel".
- unidad (solo relación con cifra): "porcentaje", "puntos" o "veces".
- precision: "mas_de", "menos_de" o "exacta".

Si hay preguntas y respuestas después del titular, úsalas para completar la ficha.
Escribe el JSON en una sola línea, sin espacios."""


class Ficha(BaseModel):
    indicador: Literal[
        "paro",
        "inflacion",
        "pib",
        "vivienda",
        "poblacion",
        "extranjeros",
        "inmigracion",
        "saldo_migratorio",
        "nacimientos",
        "defunciones",
        "otro",
    ]
    forma: Literal["nivel", "relacion", "otra"]
    pais: Pais | None
    anio: int | None
    pais_ref: Pais | None
    anio_ref: int | None
    sentido: Literal["mayor", "menor", "igual"] | None
    cifra: Cifra
    cifra_ref: Cifra
    unidad: Literal["porcentaje", "puntos", "veces"] | None
    precision: Literal["mas_de", "menos_de", "exacta"]


class FichaRevisada(Ficha):
    """La ficha del LLM después de contrastarla con lo que el usuario ha escrito."""

    medida_paro: Literal["tasa", "personas"] | None = None
    # PIB, vivienda y precios: Eurostat ya da la variación anual, así que "subió" es "mayor que 0".
    ya_es_variacion: bool = False
    # Caídas: "se contrajo menos que" significa tener una variación más alta.
    es_caida: bool = False
    # El texto habla de algo más concreto que la serie anual general.
    detalle: str | None = None
    # Hay cifras, años o países escritos que la ficha no recoge.
    sobra_texto: bool = False
    periodo: str | None = None
    # "Cerró 2025 en..." puede ser la media del año o el último dato.
    cierre: bool = False
    variacion: Literal["anual", "trimestral"] | None = None
    # Habla del presente ("ahora", "en el último año") y no dice una fecha.
    reciente: bool = False
    ultimo_anio: bool = False
    porcentaje: bool = False
    # "Inmigrantes" puede ser por nacionalidad o por país de nacimiento.
    origen: Literal["nacionalidad", "nacimiento"] | None = None
    # El tema que parecía, si solo lo descarta una palabra que no conozco.
    tema_dudoso: str | None = None
    sin_reconocer: list[str] = []
    # "Ronda el 10 %": la cifra no pretende ser exacta.
    aproximada: bool = False


def numero(cifra: str | None) -> Decimal | None:
    try:
        return None if cifra is None else Decimal(cifra.replace(",", ".").strip(" %+"))
    except InvalidOperation:
        return None


class ModeloNoDisponible(RuntimeError):
    pass


def leer(conversacion: str, cliente: httpx.Client | None = None) -> Ficha:
    cuerpo = {
        "model": MODELO,
        "stream": False,
        "think": False,
        "format": Ficha.model_json_schema(),
        "options": {"temperature": 0, "num_predict": 300},
        "messages": [
            {"role": "system", "content": INSTRUCCIONES},
            {"role": "user", "content": conversacion},
        ],
    }
    try:
        r = (cliente or httpx).post(OLLAMA, json=cuerpo, timeout=120)
        r.raise_for_status()
        return Ficha.model_validate_json(r.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ModeloNoDisponible(str(e)) from e


PISTAS = {
    "ES": r"españ",
    "DE": r"alem[aá]n",
    "FR": r"franc",
    "EU27_2020": r"europ|\bue\b|\bu\.e\.|\bue-?27\b|comunitari",
    "otro": r"eurozona|zona euro"
    r"|itali|portug|greci|griego|holand|países bajos|belg|austria|irland|poloni|polac|suecia"
    r"|dinamarca|finland|noruega|suiza|reino unido|británic|estados unidos|ee\.? ?uu|japón|china",
}
TEMAS = {
    "paro": r"\bparo\b|parad[oa]s?\b|desemple",
    "inflacion": r"inflaci|\bipca?\b|precios|coste de la vida",
    "pib": r"\bpib\b|producto interior|econom|crecimiento"
    r"|(?:españa|alemania|francia|\bue|europa) (?:creció|crece|crecía)\b",
    "vivienda": r"viviend|\bcasas?\b|\bpisos?\b|inmobiliari",
    "poblacion": r"poblaci|habitantes|españoles|residentes|somos",
    "extranjeros": r"extranjer|inmigra|migrantes|nacid[oa]s fuera",
    "inmigracion": r"inmigra|migrantes|extranjer",
    "saldo_migratorio": r"saldo migratorio|migración neta|inmigración neta",
    "nacimientos": r"nacimient|nacier|nacen|nacid|natalidad|bebés",
    "defunciones": r"defunci|muert|murier|mueren|falleci|mortalidad",
}
DEMOGRAFIA = {
    "poblacion",
    "extranjeros",
    "inmigracion",
    "saldo_migratorio",
    "nacimientos",
    "defunciones",
}
ESCALAS = {"mil millones": 10**9, "mil": 1000, "millón": 10**6, "millon": 10**6, "millones": 10**6}


def normalizar(texto: str) -> str:
    """Escribe las cifras grandes con dígitos: "7,5 millones" y "70.000" -> 7500000 y 70000."""

    def escala(m):
        return f"{(Decimal(m[1].replace(',', '.')) * ESCALAS[m[2].lower()]).normalize():f}"

    t = a_cifras(texto)
    t = re.sub(r"\b(\d{1,3}(?:\.\d{3})+)\b", lambda m: m[1].replace(".", ""), t)
    # "En el año 18" es 2018.
    t = re.sub(r"\b(el año) ([0-2]\d)\b(?![.,]?\d)", r"\1 20\2", t, flags=re.I)
    return re.sub(r"(\d+(?:,\d+)?) (mil millones|mil|mill[oó]n|millones)\b", escala, t, flags=re.I)


# «Ronda el 10 %», «al entorno del 10 %». Tiene que ir justo antes de la cifra.
APROXIMADA = (
    r"(?:\brond\w+|\bentorno del?|\ben torno a(?:l)?|\balrededor del?|\bcerca del?|\bcercan\w+ al?"
    r"|\broz\w+|\bcasi|\bunos|\bunas|\baproximadamente|\bprácticamente|\bmás o menos)"
    r"(?: (?:el|los|las|un|una|unos|al|del))* *$"
)


def es_aproximada(antes: str) -> bool:
    """Si la frase, hasta la cifra, avisa de que no es exacta."""
    return bool(re.search(APROXIMADA, antes))


VARIOS_ANIOS = "varios años acumulados"
LUGARES = (
    r"andaluc|aragón|asturias|balear|canarias|cantabria|castilla|catalu|extremadura|galicia|madrid"
    r"|murcia|navarra|país vasco|euskadi|rioja|valencia|barcelona|sevilla|málaga|zaragoza|bilbao"
)
DETALLES = {
    "los hogares con parados": r"\b(?:familias?|hogar(?:es)?)\b.*(?:\bparo\b|\bparad|desemple)"
    r"|(?:\bparo\b|\bparad|desemple).*\b(?:familias?|hogar(?:es)?)\b",
    "una tendencia o un récord": r"\blleva\b|consecutiv|encaden|récord|históric[oa]s?\b|nunca",
    "entradas irregulares, que publica Interior y todavía no tengo": r"irregular|pateras?\b|cayuco"
    r"|\bceuta\b|\bmelilla\b|frontera|ilegal",
    "un máximo o un mínimo desde una fecha": r"(?:mayor|menor|mejor|peor|más (?:alt|baj)[oa])"
    r"\b.{0,40}\bdesde\b",
    "el precio medio, que no es lo que mide el índice del INE": r"precio medio|metro cuadrado",
    "salarios o pensiones": r"salari|sueldo|pension|\bsmi\b|poder adquisitivo",
    VARIOS_ANIOS: r"últim[oa]s (?!doce|12)\w+ (?:años|décadas)|\w+ últimos años"
    r"|legislatura|última década",
    "una clasificación de países": r"(?:el|la|los) (?:país |economía )?(?:con|que) más .*"
    r"(?:europa|\bue\b|mundo)",
    "un grupo de población": r"juvenil|jóvenes|menores de|mayores de \d|mujeres|hombres|femenin"
    r"|masculin|larga duración",
    "el paro registrado": r"paro registrado|\bsepe\b",
    "una parte del índice": r"subyacente|alimentos|energía|energétic|\bluz\b|gasolina|carburante",
    "el PIB por habitante": r"per cápita|por habitante",
    "un tipo de vivienda": r"alquiler|vivienda nueva|obra nueva|segunda mano|vivienda usada",
    "varios meses o una variación mensual": r"\bmeses\b|\bmensual|semestre",
    "una región o ciudad": rf"{LUGARES}|berlín|parís|provincia|comunidad autónoma|ciudad",
}


MESES = (
    "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
).split("|")
ORDINALES = {"primer": 1, "segundo": 2, "tercer": 3, "cuarto": 4, "último": 4}
TRIMESTRE = re.compile(
    r"(?:(primer|segundo|tercer|cuarto|último) trimestre"
    r"|\b([1-4])\s?(?:t\b|º? ?trimestre\b)|\bt([1-4])\b)"
)
MES = re.compile(rf"(hasta )?\b({'|'.join(MESES)})\b")


def buscar_periodos(t: str, tema: str) -> tuple[set[str], str]:
    """Devuelve los meses y trimestres del texto, y el texto sin ellos."""
    periodos = {f"T{ORDINALES[m[1]] if m[1] else m[2] or m[3]}" for m in TRIMESTRE.finditer(t)}
    for m in MES.finditer(t):
        n = MESES.index(m[2]) + 1
        # El INE publica paro, PIB y vivienda por trimestres: "hasta marzo" es el primero.
        trimestral = tema != "inflacion" and m[1] and n % 3 == 0
        periodos.add(f"T{n // 3}" if trimestral else f"M{n:02}")
    return periodos, MES.sub(" ", TRIMESTRE.sub(" ", t))


# La palabra clave aparece, pero la frase mide otra cosa: "viviendas vendidas" no es su precio y
# "turistas extranjeros" no son residentes.
_PERSONAS = (
    r"turis|condenad|delit|pobreza|riesgo|hogar|(?<!nacidos )(?<!nacidas )en el extranjero"
    r"|fin de mes|hijos|gasta|trabaj|ocupad|empleo|en contra|a favor|nacionalidad española"
)
OTRA_COSA = {
    # Un hogar con todos en paro no es un parado ni una tasa.
    "paro": r"\bfamilias?\b|\bhogar(?:es)?\b",
    "pib": r"(?:%|por ciento) del (?:pib|producto)|\bgast[aeo]|deuda|déficit|presión fiscal"
    r"|economía (?:digital|sumergida|social|circular|verde|azul|colaborativa)",
    "inflacion": r"\bsus (?:precios|tarifas)"
    r"|precios? del? (?!consumo|españa|alemania|francia|la (?:ue|unión|euro|zona))",
    "vivienda": r"hipotec|turístic|ejecuci|desahuc|públic|vend|ventas?\b|compraventa|se compr"
    r"|constru|entrega|embarg",
    "poblacion": _PERSONAS,
    "extranjeros": _PERSONAS,
    "inmigracion": _PERSONAS,
}


# Las series de vivienda y PIB son variaciones: sin una de estas palabras, la frase mide otra cosa.
CAMBIO = (
    r"\b(?:sub[aeií]|aument|crec|encarec|increment|dispar|escal|repunt|elev|trep|acelera|avanz"
    r"|baj[aóeo]|ca[eyí]|descen|reduj|reduc|abarat|disminu|contra[eijy]|desplom|hund|retroce|moder"
    r"|caros?\b|caras?\b|barat|estanc|mantien|mantuv|variaci|revaloriz|recesi|números rojos"
    r"|rebot|remont|anot)"
)


def sin_contexto(t: str) -> str:
    """Quita «tras cinco meses a la baja»: esa bajada no es la de la cifra."""
    quitar = lambda m: m[0] if re.search(r"%|por ciento|euros|millones|personas", m[0]) else " "  # noqa: E731
    t = re.sub(r"\b(?:tras|después del?|pese al?|a pesar del?)\b[^,.;:]*", quitar, t)
    return re.sub(r"\ba la baja\b", " ", t)


def _sin_reconocer(tema: str, t: str) -> list[str]:
    """Las palabras que no están en la lista: pueden cambiar lo que se mide."""
    sueltas = lambda x, lista: [p for p in re.findall(r"[^\W\d_]+", x) if set(palabras(p)) - lista]  # noqa: E731
    if tema in DEMOGRAFIA:
        return sueltas(t, VOCABULARIO)
    # Los verbos de cambio («rebotó», «se encarece») se reconocen por su raíz, en `CAMBIO`.
    propio = re.sub(rf"{CAMBIO}\w*|\bprimera vez\b", " ", sin_contexto(t))
    return sueltas(propio, VOCABULARIO_ECONOMIA)


# "Un 15 % de españoles en paro" no es la tasa de todos: hay que preguntar.
POR_ORIGEN = r"\bespañoles\b|\bextranjer[oa]s?\b|inmigra|\bmigrantes|comunitari[oa]s"


def _mide_otra_cosa(tema: str, t: str) -> bool:
    if tema in DEMOGRAFIA and _sin_reconocer(tema, t):
        return True
    if tema in OTRA_COSA and re.search(OTRA_COSA[tema], t):
        return True
    pct = re.search(r"%|por ciento|puntos", t)
    if tema in ("vivienda", "pib") and not re.search(CAMBIO, t):
        return True
    if tema in ("vivienda", "pib", "inflacion"):
        # "El 14 % de las viviendas...", "el 45 % del crecimiento...": es una parte de algo.
        if re.search(
            r"(?:%|por ciento) (?:del|de (?:la|las|los)) (?!ue\b|unión|euro|zona|media)", t
        ):
            return True
        # Estas series son variaciones: una cifra grande sin % es otra medida.
        sin_anios = re.sub(r"\b(?:19|20)\d\d\b", " ", t)
        return not pct and any(int(x) > 100 for x in re.findall(r"\d+", sin_anios))
    # "El 19,5 % de la población..." mide a un grupo, no cuántos somos.
    return tema == "poblacion" and bool(re.search(r"(?:%|por ciento) de (?:la|los)\b", t))


def _tema(leido: str, t: str) -> str:
    """El tema del modelo solo vale si el texto lo nombra; en demografía manda el texto."""
    if leido in DEMOGRAFIA or leido == "otro":
        if re.search(TEMAS["saldo_migratorio"], t):
            return "saldo_migratorio"
        if re.search(TEMAS["extranjeros"], t):
            llegan = re.search(r"llega|entra[dnr]|entró|vien|recib|acog|\binmigraciones", t)
            return "inmigracion" if llegan else "extranjeros"
        for tema in ("defunciones", "nacimientos", "poblacion"):
            if leido != "otro" and re.search(TEMAS[tema], t):
                return tema
        return "otro"
    return leido if re.search(TEMAS[leido], t) else "otro"


def _origen(t: str) -> str | None:
    if re.search(r"nacid[oa]s (?:fuera|en el extranjero|en otro)", t):
        return "nacimiento"
    return "nacionalidad" if re.search(r"extranjer", t) else None


def quitar_inventos(ficha: Ficha, texto: str) -> FichaRevisada:
    """Borra países, años y cifras que el usuario no ha escrito: un LLM pequeño rellena huecos."""
    t = re.sub(r"\bue-?27\b", "ue", normalizar(texto).lower())
    variacion = None
    if re.search(r"interanual|\banual|en un año|último año", t):
        variacion = "anual"
    elif re.search(r"intertrimestral|\btrimestral|trimestre anterior", t):
        variacion = "trimestral"
    periodos, t = buscar_periodos(t, ficha.indicador)
    ultimo_anio = bool(re.search(r"último año|últimos doce meses|en un año", t))
    ahora = bool(re.search(r"\bahora\b|\bhoy\b|actual|ya (?:hay|son|somos|tenemos)|este año", t))
    anios = {int(a) for a in re.findall(r"\b(?:19|20)\d\d\b", t)}
    escritos = [n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", t)]
    numeros = {Decimal(n): n for n in escritos}

    def pais(p):
        if p is not None and re.search(PISTAS[p], t):
            return p
        return None

    def cifra(c):
        n = numero(c)
        if n is not None and abs(n) in numeros:
            return ("-" if n < 0 else "") + numeros[abs(n)]
        return None

    medida = None
    if re.search(r"\btasa\b", t):
        medida = "tasa"
    elif re.search(r"parad[oa]s\b|desemplead|personas", t):
        medida = "personas"
    elif not re.search(r"%|por ciento|puntos", t) and any(x > 2100 for x in numeros):
        medida = "personas"  # "un millón en paro": ninguna tasa llega tan lejos
    tema = _tema(ficha.indicador, t)
    detalle = next((d for d, r in DETALLES.items() if re.search(r, t)), None)
    if not detalle and tema == "paro" and re.search(POR_ORIGEN, t):
        detalle = "un grupo de población"
    dudoso, raras = None, []
    if _mide_otra_cosa(tema, t):
        tema = "otro"
    elif tema not in DEMOGRAFIA | {"otro"} and not detalle and (raras := _sin_reconocer(tema, t)):
        dudoso, tema = tema, "otro"  # con detalle ya no se juzga, y se explica por qué
    precision = "exacta"
    if re.search(r"más de|más del|super[aó]|por encima|al menos", t):
        precision = "mas_de"
    elif re.search(r"menos de\b|menos del\b|por debajo|no lleg", t):
        precision = "menos_de"
    propio = sin_contexto(t)
    sube = re.search(r"\b(?:sub|aument|crec|encarec|increment)", propio)
    baja = re.search(r"\b(?:baj|ca[ey]|descen|reduj|reduc|abarat|disminu|contra[ij])", propio)
    # La inflación que se modera baja; el PIB que modera su crecimiento sigue subiendo.
    if re.search(r"\bmoder", t):
        sube, baja = (None, True) if tema in ("inflacion", "paro") else (True, None)
    sentido = ficha.sentido
    if re.search(r"estanc|se mant[iu]", t):
        sentido = "igual"
    negativa = tema == "inflacion" and re.search(r"negativ|deflaci", t)
    if negativa:
        sentido = "menor"
    otro_pais = pais(ficha.pais_ref)
    entre_paises = otro_pais not in (None, pais(ficha.pais))
    if bool(sube) != bool(baja) and (sentido is None or not entre_paises):
        sentido = "mayor" if sube else "menor"

    # Con un país que no tenemos no hay veredicto, aunque el modelo lo haya cambiado por otro.
    sujeto = "otro" if re.search(PISTAS["otro"], t) else pais(ficha.pais)
    if sujeto is None and otro_pais in (None, "ES"):
        nombrados = [p for p in PISTAS if re.search(PISTAS[p], t)]
        sujeto = nombrados[0] if len(nombrados) == 1 else None
        otro_pais = None
    anio = ficha.anio if ficha.anio in anios else None
    anio_ref = ficha.anio_ref if ficha.anio_ref in anios else None
    if anio_ref == anio and otro_pais in (None, sujeto):
        anio_ref = None
    # "Desde 2020" es el punto de partida, aunque el modelo lo ponga como fecha de la cifra.
    desde = re.search(r"\bdesde (?:el año |el |enero de )?((?:19|20)\d\d)\b", t)
    if desde:
        anio_ref = int(desde[1])
        anio = max(anios) if max(anios) > anio_ref else None
    veces = ficha.unidad == "veces" and re.search(
        r"dobl|duplic|tripl|cuádr|cuadru|mitad|tercio|cuart[oa]|veces", t
    )
    n, n_ref = cifra(ficha.cifra), cifra(ficha.cifra_ref)
    sueltos = [x for x in escritos if Decimal(x) not in {Decimal(a) for a in anios}]
    if n is None and len(sueltos) == 1 and not veces:
        n = sueltos[0]  # el modelo se la ha saltado o la ha cambiado ("25 %" -> 0.25)
    if n and n_ref and abs(numero(n)) == abs(numero(n_ref)) and len(escritos) - len(anios) < 2:
        n_ref = None
    forma, unidad = ficha.forma, ficha.unidad
    # "El paro baja un 10 %" es un cambio; "baja al 10 %" es un nivel.
    pct = r"\bun \d[\d.,]* ?(?:%|por ciento)"
    cambia = n_ref is None and bool(sube or baja)
    if cambia and (tema == "paro" or tema in DEMOGRAFIA) and re.search(pct, t):
        forma, unidad = "relacion", "porcentaje"
    elif (
        cambia
        and tema in DEMOGRAFIA
        and re.search(
            r"\ben (?:más de |casi |unos )?\d{4,}\b(?!\s*$)|\d{4,} (?:personas|habitantes) más", t
        )
        and n
    ):
        forma, unidad = "relacion", "puntos"
    elif tema in DEMOGRAFIA and unidad == "puntos":
        unidad = None
    if re.search(r"(?:doble|dos) dígitos?", t):
        n, precision, veces = "10", "mas_de", None
    usados = {abs(numero(x)) for x in (n, n_ref) if x} | {Decimal(a) for a in anios}
    paises = {p for p in PISTAS if p != "otro" and re.search(PISTAS[p], t)}
    return FichaRevisada(
        **ficha.model_dump()
        | {
            "indicador": tema,
            "medida_paro": medida if tema == "paro" else None,
            "ya_es_variacion": tema in ("pib", "vivienda")
            or bool(negativa)
            or (tema == "inflacion" and "inflaci" not in t),
            "es_caida": bool(baja),
            "detalle": detalle,
            "tema_dudoso": dudoso,
            "sin_reconocer": raras,
            "sobra_texto": bool(
                len(periodos) > 1
                or numeros.keys() - usados
                or anios - {anio, anio_ref}
                or paises - {sujeto, otro_pais}
            ),
            "periodo": min(periodos, default=None),
            "cierre": bool(re.search(r"\bcerr[óa]|\bcierra|\bcierre", t)),
            "variacion": variacion,
            "reciente": ultimo_anio or ahora or (not anios and not periodos and forma == "nivel"),
            "ultimo_anio": ultimo_anio,
            "porcentaje": bool(re.search(r"%|por ciento", t)),
            "origen": _origen(t),
            "precision": precision,
            "sentido": sentido,
            "forma": forma,
            "unidad": unidad,
            "pais": sujeto,
            "pais_ref": otro_pais,
            "anio": anio,
            "anio_ref": anio_ref,
            "aproximada": bool(n)
            and any(
                es_aproximada(t[: m.start()])
                for m in re.finditer(rf"(?<![\d,.]){n.lstrip('-').replace('.', '[.,]')}(?!\d)", t)
            ),
            "cifra": n or (ficha.cifra if veces else None),
            "cifra_ref": n_ref,
        }
    )
