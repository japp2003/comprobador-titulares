"""Parte una frase con varias cifras en afirmaciones de una sola.

Lo hace el LLM, porque hay que repetir el sujeto: «la compra ha subido un 43 % y el diésel un 52 %»
son «la compra ha subido un 43 %» y «el diésel ha subido un 52 %». El código comprueba que no se
invente ni se deje nada, y la persona ve las partes antes de comprobarlas.
"""

import json
import re

import httpx

from .buscar import palabras
from .extraer import CAMBIO, MODELO, OLLAMA, normalizar
from .series import ANIO_SUELTO, cifras

MAX_PARTES = 5
CORTES = r"[.,;:?!]\s|\b(?:y|e|pero|mientras|aunque|frente a)\b"
# "Del 15 % al 10 %" es un solo cambio: por separado no significa nada.
DEL_AL = r"\bdel? (?:un )?(?!(?:19|20)\d\d\b)\d[^.;]*?\b(?:a|al|hasta) (?:un |el |los |las )?\d"
# Palabras que unen las partes y sobran en cada una.
NEXOS = set(palabras("mientras además también pero aunque frente cambio únicamente ahora"))
INSTRUCCIONES = """Separas una frase con varias cifras en frases cortas con una sola cifra cada una.
- Copia las palabras de la frase. No añadas datos, no corrijas y no opines.
- Repite el sujeto, el verbo y la fecha si hacen falta para entender cada frase sola.
- Copia cada cifra tal como está escrita.
- Si las cifras no se entienden por separado, responde con la lista vacía.
Ejemplos:
"El trigo ha subido un 7 % y el maíz un 9 % desde 2015" -> \
["El trigo ha subido un 7 % desde 2015", "El maíz ha subido un 9 % desde 2015"]
"El tren cuesta 40 euros y tarda 3 horas" -> ["El tren cuesta 40 euros", "El tren tarda 3 horas"]
"El 5 % de los libros reúne el 60 % de las ventas" -> []"""


def partir(frase: str, cliente: httpx.Client | None = None) -> list[str]:
    """Las partes, o una lista vacía si no se puede separar con seguridad."""
    r = (cliente or httpx).post(
        OLLAMA,
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "format": {
                "type": "object",
                "properties": {
                    "frases": {
                        "type": "array",
                        "maxItems": MAX_PARTES,
                        "items": {"type": "string", "maxLength": 200},
                    }
                },
                "required": ["frases"],
            },
            "options": {"temperature": 0, "num_predict": 300, "num_ctx": 4096},
            "messages": [
                {"role": "system", "content": INSTRUCCIONES},
                {"role": "user", "content": f'"{frase}" ->'},
            ],
        },
        timeout=60,
    )
    r.raise_for_status()
    try:
        return json.loads(r.json()["message"]["content"])["frases"]
    except (ValueError, KeyError):
        return []


def _limpia(texto: str) -> str:
    return re.sub(r"\s+", " ", normalizar(texto).lower().replace("%", " % "))


def fiables(frase: str, partes: list[str]) -> bool:
    """Que las partes digan lo mismo que la frase, cifra a cifra."""
    if not 2 <= len(partes) <= MAX_PARTES:
        return False
    original = _limpia(frase)
    if re.search(DEL_AL, original):
        return False
    trozos = _trozos(original)
    limpias = [_limpia(p) for p in partes]
    if len(trozos) != len(partes) or any(len(cifras(p)) != 1 for p in limpias):
        return False
    dichas = set(palabras(original))
    # No se pierde ninguna palabra con contenido.
    if dichas - NEXOS - {x for p in limpias for x in palabras(p)}:
        return False
    anios = set(re.findall(ANIO_SUELTO, original))
    if anios != {a for p in limpias for a in re.findall(ANIO_SUELTO, p)}:
        return False
    # Las partes van en el mismo orden que las cifras.
    for (numero, unidad, propio), parte in zip(trozos, limpias, strict=True):
        m = cifras(parte)[0]
        if m[0] != numero or _unidad(parte, m) != unidad:
            return False
        suyas = set(palabras(parte))
        if suyas - dichas or set(palabras(propio)) - NEXOS - suyas:
            return False
        # «El paro baja y el empleo sube»: cada cifra, con su verbo.
        verbos = set(re.findall(CAMBIO, propio))
        if verbos and set(re.findall(CAMBIO, parte)) - verbos:
            return False
    return True


def _unidad(texto: str, m: re.Match) -> str:
    return (re.findall(r"%|\w+", texto[m.end() :]) or [""])[0]


def _trozos(t: str) -> list[tuple[str, str, str]]:
    """Cada cifra, su unidad y lo que se dice de ella: desde el último nexo hasta la cifra."""
    salida, desde = [], 0
    for m in cifras(t):
        propio = re.split(CORTES, t[desde : m.start()])[-1]
        salida.append((m[0], _unidad(t, m), propio))
        desde = m.end()
    return salida
