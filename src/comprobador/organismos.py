"""Datos que no publica el INE: se dice quién los tiene, en vez de proponer una serie parecida.

Un desahucio no es una ejecución hipotecaria y un afiliado no es un ocupado. El modelo pequeño los
confunde, así que lo decide esta lista, hecha a mano.
"""

import re
from typing import NamedTuple


class Organismo(NamedTuple):
    nombre: str
    url: str


CGPJ = Organismo("el Consejo General del Poder Judicial", "https://www.poderjudicial.es")
SEGURIDAD_SOCIAL = Organismo("la Seguridad Social", "https://www.seg-social.es")
SEPE = Organismo("el SEPE", "https://www.sepe.es")
INTERIOR = Organismo("el Ministerio del Interior", "https://www.interior.gob.es")
VIVIENDA = Organismo("el Ministerio de Vivienda", "https://www.mivau.gob.es")
BANCO = Organismo("el Banco de España", "https://www.bde.es")
HACIENDA = Organismo("la Agencia Tributaria", "https://sede.agenciatributaria.gob.es")
CIS = Organismo("el CIS o en quien hizo la encuesta", "https://www.cis.es")
BOE = Organismo("el BOE", "https://www.boe.es")
SANIDAD = Organismo("el Ministerio de Sanidad", "https://www.sanidad.gob.es")

_CASAS = r"(?:viviendas?|casas|pisos)"
LISTA = [
    (r"desahuci|lanzamientos judiciales", "los desahucios", CGPJ),
    (r"afiliad|afiliación|cotizante|cotiza[rn]?\b|cotizando", "la afiliación", SEGURIDAD_SOCIAL),
    (r"\bpensi[oó]n(?:es)?\b|pensionista", "las pensiones", SEGURIDAD_SOCIAL),
    (r"ingreso mínimo vital", "el ingreso mínimo vital", SEGURIDAD_SOCIAL),
    (
        r"salario mínimo|salario interprofesional|mínimo interprofesional|\bsmi\b",
        "el salario mínimo",
        BOE,
    ),
    (r"paro registrado|\bsepe\b|fij[oa]s discontinu", "el paro registrado", SEPE),
    (
        r"contratos (?:\w+ ){0,4}(?:firma|registra)"
        r"|(?:firma|registra)\w* (?:[\w.,]+ ){0,5}contratos"
        r"|contratación (?:indefinida|temporal)",
        "los contratos firmados",
        SEPE,
    ),
    (
        r"(?:entradas?|llegadas?|inmigra\w+|migrantes) (?:\w+ )?(?:irregular|ilegal)|pateras?\b"
        r"|cayucos?\b",
        "las entradas irregulares",
        INTERIOR,
    ),
    (r"okupa|ocupaci(?:ón|ones) ilegal", "la ocupación ilegal de viviendas", INTERIOR),
    (r"criminalidad|infracciones penales", "la criminalidad", INTERIOR),
    (
        rf"{_CASAS} (?:\w+ )?(?:protegid|públic|social|de protección|asequible)"
        rf"|{_CASAS} (?:terminad|construid|iniciad|entregad|finalizad)"
        rf"|(?:constru|termin|hech|entreg|inici)\w+ (?:[\w.,]+ ){{0,9}}{_CASAS}\b",
        "cuántas viviendas se construyen",
        VIVIENDA,
    ),
    (
        rf"(?:déficit|faltan|falta) (?:de )?(?:[\w.,]+ ){{0,3}}{_CASAS}\b",
        "el déficit de viviendas",
        BANCO,
    ),
    (
        r"(?:personas|españoles|españolas|ciudadanos|población|gente|jóvenes|hogares|mujeres"
        r"|hombres|trabajadores) (?:\w+ )?(?:consider|cree|opina|piensa|desconf|está a favor)",
        "lo que opina la gente",
        CIS,
    ),
    (
        r"^(?!.*(?:contratos|oferta|\bviven?\b|hogares|población|turístic|\bipc\b|constru))"
        r"(?=.*(?:precio|%|por ciento|euros)).*\balquil(?:er|eres|ar)\b",
        "el precio de los alquileres nuevos, solo el de los contratos en vigor",
        VIVIENDA,
    ),
    (r"deuda pública|deuda del estado", "la deuda pública", BANCO),
    (r"presión fiscal|recaudaci|recaudad", "la recaudación de impuestos", HACIENDA),
    (r"lista de espera|listas de espera", "las listas de espera", SANIDAD),
]


# "Alcanza los 16.000 euros tras la subida del SMI": lo de detrás es el contexto, no el dato.
CONTEXTO = r"\b(?:tras|después de|pese a|a pesar de)\b"

# Fuera de España solo sirven las series fijas de Eurostat: el buscador no llega.
FUERA = (
    r"\b(?:en|de|que) (?:toda )?(?:la |el resto de )?(?:europa|ue\b|unión europea|zona euro"
    r"|eurozona)|\b(?:en|que) (?:alemania|francia|italia|portugal|reino unido|estados unidos)"
    r"|media europea|\bocde\b"
)


def de_otro(frase: str) -> tuple[str, Organismo] | None:
    """Qué dato pide la frase y quién lo publica, si no es el INE."""
    t = frase.lower()
    if (dato := re.split(CONTEXTO, t)[0]) and re.search(r"\d", dato):
        t = dato
    return next(((que, quien) for patron, que, quien in LISTA if re.search(patron, t)), None)
