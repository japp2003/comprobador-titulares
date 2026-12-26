"""Pasa a cifras los números escritos con palabras: "tres millones y medio" -> "3,5 millones".

Solo si llevan "mil", "millones" o "por ciento" detrás. Un "dos" suelto no suele ser el dato de la
frase («los dos partidos»), y convertirlo haría que pareciera tener dos cifras.
"""

import re
from decimal import Decimal

_UNIDADES = (
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince"
    " dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro"
    " veinticinco veintiséis veintisiete veintiocho veintinueve"
).split()
VALOR = {p: n for n, p in enumerate(_UNIDADES)} | {
    "un": 1,
    "una": 1,
    "veintiún": 21,
    "veintiuna": 21,
    "cien": 100,
    "ciento": 100,
}
VALOR |= {
    p: 30 + 10 * i
    for i, p in enumerate("treinta cuarenta cincuenta sesenta setenta ochenta noventa".split())
}
for _i, _raiz in enumerate(
    "doscient trescient cuatrocient quinient seiscient setecient ochocient novecient".split(), 2
):
    VALOR |= {f"{_raiz}{g}s": 100 * _i for g in "oa"}
VALOR |= {p.translate(str.maketrans("éóú", "eou")): n for p, n in list(VALOR.items())}

_P = "|".join(sorted(VALOR, key=len, reverse=True))
# "Treinta y cinco" es un número; "tres y cinco" son dos.
_DECENA = "treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa"
_MENOR = rf"(?:(?:{_DECENA}) y (?:{_P})|(?:{_P}))\b"
_NUM = rf"(?:{_MENOR})(?: (?:{_MENOR}))*"
_MILES = rf"(?:(?:{_NUM}) )?mil\b(?: (?:{_NUM}))?"
_MILLON = r"mill(?:ones|[oó]n)\b"
# El "mil" de "3 mil", "por mil" y "de mil" no empieza un número.
_INICIO = r"(?<![\w,.])(?<!\d )(?<!por )"
_GRANDE = re.compile(
    rf"{_INICIO}(?:(?P<m>{_MILES}|{_NUM}) )?(?P<u>{_MILLON})(?P<medio> y medio)?"
    rf"(?: (?P<resto>{_MILES}))?",
    re.I,
)
_MIL = re.compile(rf"{_INICIO}{_MILES}", re.I)
_PORCIENTO = re.compile(
    rf"{_INICIO}(?:(?P<un>un) )?(?P<n>{_NUM})(?P<dec> (?:coma|con) {_NUM}| y medio)?"
    r"(?= ?(?:%|por ciento\b))",
    re.I,
)
# "Dos o tres millones" son dos cifras, no una.
_SUELTO = re.compile(
    rf"{_INICIO}(?P<n>{_NUM})(?= (?:y|o|u|a|al|hasta) (?:el |un )?\d[\d.,]* ?(?:mil|%|por ciento))",
    re.I,
)


def _menor(texto: str) -> int:
    return sum(VALOR[p] for p in texto.lower().split() if p != "y")


def _entero(texto: str) -> int:
    if not re.search(r"\bmil\b", texto, re.I):
        return _menor(texto)
    miles, resto = re.split(r"\bmil\b", texto, maxsplit=1, flags=re.I)
    return (_menor(miles) or 1) * 1000 + _menor(resto)


def _con_coma(n: Decimal) -> str:
    return f"{n.normalize():f}".replace(".", ",")


def _grande(m: re.Match) -> str:
    if not m["m"] and m["u"].lower() == "millones":
        return m[0]  # "cientos de millones", "varios millones": no dicen cuántos
    n = Decimal(_entero(m["m"]) if m["m"] else 1)
    n += Decimal("0.5") if m["medio"] else 0
    n += Decimal(_entero(m["resto"])) / 10**6 if m["resto"] else 0
    return f"{_con_coma(n)} {'millón' if n == 1 else 'millones'}"


def _porciento(m: re.Match) -> str:
    decimales = m["dec"] or ""
    if "medio" in decimales:
        coma = ",5"
    else:
        coma = f",{_menor(decimales.split(maxsplit=1)[1])}" if decimales else ""
    return f"{'un ' if m['un'] else ''}{_menor(m['n'])}{coma}"


def a_cifras(texto: str) -> str:
    t = re.sub(r"\bmedio millón\b", "0,5 millones", texto, flags=re.I)
    t = re.sub(r"\b(?:un )?cuarto de millón\b", "0,25 millones", t, flags=re.I)
    t = re.sub(r"\btres cuartos de millón\b", "0,75 millones", t, flags=re.I)
    # "3 millones y medio"
    t = re.sub(r"(?<![\d.,])(\d+) mill(?:ones|[oó]n) y medio\b", r"\1,5 millones", t, flags=re.I)
    t = _GRANDE.sub(_grande, t)
    t = _MIL.sub(lambda m: str(_entero(m[0])), t)
    t = _PORCIENTO.sub(_porciento, t)
    return _SUELTO.sub(lambda m: str(_menor(m["n"])), t)
