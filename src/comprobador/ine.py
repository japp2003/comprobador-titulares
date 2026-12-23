"""Series de España de la API del INE: economía, población y migraciones."""

import httpx

from .modelos import Indicador

API = "https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE"

# (indicador, variación) -> código. Todas son nacionales y del índice o la población general.
SERIES: dict[tuple[Indicador, str], tuple[str, str]] = {
    (Indicador.PARO, "anual"): ("EPA423474", "EPA, tasa de paro trimestral"),
    (Indicador.INFLACION, "anual"): ("IPC290750", "IPC, variación anual"),
    (Indicador.PIB, "anual"): ("CNTR6654", "PIB, variación anual ajustada"),
    (Indicador.PIB, "trimestral"): ("CNTR6653", "PIB, variación trimestral ajustada"),
    (Indicador.VIVIENDA, "anual"): ("IPV1376", "IPV, variación anual"),
    (Indicador.POBLACION, "anual"): ("ECP4961", "población residente"),
    (Indicador.EXTRANJEROS, "anual"): ("ECP701", "población con nacionalidad extranjera"),
    (Indicador.NACIDOS_FUERA, "anual"): ("ECP5381", "población nacida en el extranjero"),
    (Indicador.INMIGRACION, "anual"): ("EM1770185", "inmigraciones desde el extranjero"),
    (Indicador.SALDO_MIGRATORIO, "anual"): ("EM2258843", "saldo migratorio exterior"),
    (Indicador.NACIMIENTOS, "anual"): ("MNP17544", "nacimientos"),
    (Indicador.DEFUNCIONES, "anual"): ("MNP17542", "defunciones"),
}
# Identificadores de periodo del INE: 1-12 son meses; 19-22, trimestres, y 28, el año entero.
PERIODOS = {i: f"M{i:02}" for i in range(1, 13)} | {i: f"T{i - 18}" for i in range(19, 23)}


def _fecha(d: dict) -> str:
    return str(d["Anyo"]) if d["FK_Periodo"] == 28 else f"{d['Anyo']}-{PERIODOS[d['FK_Periodo']]}"


def _valor(v: float, pib: bool) -> str:
    if pib:
        return f"{v:.1f}"
    return str(int(v)) if v == int(v) and abs(v) > 1000 else str(v)


def leer_serie(doc: dict) -> dict[str, str]:
    """Convierte la respuesta del INE en {"2025-T4": "9.93"}.

    El PIB llega con cuatro decimales, pero el INE lo publica con uno: se guarda como se publica.
    """
    pib = doc["COD"].startswith("CNTR")
    return {_fecha(d): _valor(d["Valor"], pib) for d in doc["Data"] if d["Valor"] is not None}


def descargar(
    indicador: Indicador, variacion: str, desde: int = 2002, cliente: httpx.Client | None = None
) -> dict:
    codigo, _ = SERIES[indicador, variacion]
    params = {"date": f"{desde}0101:"}
    r = (cliente or httpx).get(f"{API}/{codigo}", params=params, timeout=30)
    r.raise_for_status()
    doc = r.json()
    if doc["COD"] != codigo:
        raise ValueError(f"El INE ha devuelto {doc['COD']} en vez de {codigo}")
    return {
        "indicador": indicador.value,
        "geo": "ES",
        "variacion": variacion,
        "conjunto": codigo,
        "nombre": doc["Nombre"].strip(),
        "valores": leer_serie(doc),
    }
