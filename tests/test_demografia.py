from decimal import Decimal
from pathlib import Path

import pytest

from comprobador.chat import juzgar
from comprobador.eurostat import Instantanea
from comprobador.extraer import Ficha, normalizar, quitar_inventos
from comprobador.verificar import tolerancia_recuento

DATOS = Path(__file__).parents[1] / "datos"


@pytest.fixture(scope="module")
def datos():
    return Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("70.000 entradas", "70000 entradas"),
        ("7,5 millones de extranjeros", "7500000 de extranjeros"),
        ("medio millón", "500000"),
        ("un millón y medio", "1500000"),
        ("600 mil personas", "600000 personas"),
        ("1.250.991 personas", "1250991 personas"),
        ("un 10,5 % en 2025", "un 10,5 % en 2025"),
    ],
)
def test_normalizar(texto, esperado):
    assert normalizar(texto) == esperado


@pytest.mark.parametrize(
    ("dicho", "real", "vale"),
    [
        ("49000000", "49570000", True),
        ("600000", "612770", True),
        ("1000000", "1400000", False),
        ("626000", "612770", False),
        ("70000", "88146", False),
    ],
)
def test_tolerancia_recuento(dicho, real, vale):
    d = Decimal(dicho)
    assert (abs(Decimal(real) - d) <= tolerancia_recuento(d)) is vale


def leida(**k):
    base = dict.fromkeys(Ficha.model_fields)
    return Ficha(**(base | {"forma": "nivel", "precision": "exacta"} | k))


@pytest.mark.parametrize(
    ("texto", "leido", "esperado"),
    [
        (
            "En España somos 49 millones de habitantes en 2025",
            {"indicador": "poblacion", "anio": 2025, "cifra": 49000000},
            "correcto",
        ),
        (
            "En España había 60 millones de habitantes en 2025",
            {"indicador": "poblacion", "anio": 2025, "cifra": 60000000},
            "falso",
        ),
        (
            "Los extranjeros eran el 14,5 % de la población en 2025",
            {"indicador": "extranjeros", "anio": 2025, "cifra": 14.5},
            "correcto",
        ),
        (
            "Los nacidos en el extranjero eran el 14 % de la población en 2025",
            {"indicador": "extranjeros", "anio": 2025, "cifra": 14},
            "falso",
        ),
        (
            "En 2024 llegaron 1,3 millones de inmigrantes",
            {"indicador": "extranjeros", "anio": 2024, "cifra": 1300000},
            "correcto",
        ),
        (
            "En 2024 hubo 318.005 nacimientos",
            {"indicador": "nacimientos", "anio": 2024, "cifra": 318005},
            "correcto",
        ),
        (
            "Los nacimientos bajaron en 2024",
            {"indicador": "nacimientos", "anio": 2024, "sentido": "menor"},
            "correcto",
        ),
        (
            "La población creció en 500.000 personas en 2025",
            {"indicador": "poblacion", "anio": 2025, "cifra": 500000, "sentido": "mayor"},
            "correcto",
        ),
        (
            "La población creció en 2 millones de personas en 2025",
            {"indicador": "poblacion", "anio": 2025, "cifra": 2000000, "sentido": "mayor"},
            "falso",
        ),
        (
            "En la crisis de Ceuta hubo 70.000 entradas",
            {"indicador": "inmigracion", "cifra": 70000},
            "no_comprobable",
        ),
        (
            "Los extranjeros eran el 25 % de la población en 2025",
            {"indicador": "extranjeros", "anio": 2025, "cifra": 0.25},
            "falso",
        ),
        (
            "En los últimos cinco años han llegado 6 millones de inmigrantes",
            {"indicador": "inmigracion", "cifra": 6000000},
            "no_comprobable",
        ),
        (
            "Los sueldos crecieron más que los precios en 2024",
            {"indicador": "inflacion", "anio": 2024, "sentido": "mayor"},
            "no_comprobable",
        ),
        (
            "El paro cae al nivel más bajo desde 2020",
            {"indicador": "paro", "anio_ref": 2020, "sentido": "menor"},
            "no_comprobable",
        ),
        (
            "El precio medio de la vivienda subió un 7,4 % en 2025",
            {"indicador": "vivienda", "anio": 2025, "cifra": 7.4, "sentido": "mayor"},
            "no_comprobable",
        ),
        ("España es el país que más crece de Europa", {"indicador": "pib"}, "no_comprobable"),
    ],
)
def test_frases(texto, leido, esperado, datos):
    assert juzgar(quitar_inventos(leida(**leido), texto), datos).veredicto == esperado


def test_ultimo_anio_usa_el_dato_mas_reciente(datos):
    f = leida(indicador="pib", cifra=2.7, sentido="mayor")
    r = juzgar(quitar_inventos(f, "Ha subido el PIB en el último año un 2,7 %"), datos)
    ultimo = datos.ultimo("pib", "ES").fecha
    assert r.veredicto == "correcto" and ultimo in r.cuenta
    assert any("España" in s for s in r.supuestos) and any("último dato" in s for s in r.supuestos)


@pytest.mark.parametrize(
    ("texto", "leido", "esperado"),
    [
        (
            "La vivienda ha subido un 30 % en España desde 2020",
            {"indicador": "vivienda", "anio": 2020, "cifra": 30, "sentido": "mayor"},
            "no_comprobable",
        ),
        (
            "La población ha crecido en 2,6 millones de personas desde 2020",
            {"indicador": "poblacion", "anio": 2020, "cifra": 2600000, "sentido": "mayor"},
            "correcto",
        ),
        (
            "La población ha crecido en 5 millones de personas desde 2020",
            {"indicador": "poblacion", "anio": 2020, "cifra": 5000000, "sentido": "mayor"},
            "falso",
        ),
        (
            "El paro ha subido desde 2020",
            {"indicador": "paro", "anio": 2020, "sentido": "mayor"},
            "falso",
        ),
    ],
)
def test_desde_un_anio_hasta_hoy(texto, leido, esperado, datos):
    assert juzgar(quitar_inventos(leida(**leido), texto), datos).veredicto == esperado


def test_inmigrantes_prueba_las_dos_definiciones(datos):
    f = leida(indicador="extranjeros", anio=2025, cifra=30000000)
    r = juzgar(quitar_inventos(f, "Había 30 millones de inmigrantes en 2025"), datos)
    assert r.veredicto == "falso"
    assert "extranjeros ES" in r.cuenta and "nacidos_fuera ES" in r.cuenta


def test_en_presente_solo_vale_el_ultimo_dato(datos):
    # 10,5 % es la media de 2025, no el dato actual.
    f = leida(indicador="paro", cifra=10.5)
    r = juzgar(quitar_inventos(f, "La tasa de paro está en el 10,5 %"), datos)
    assert r.veredicto == "falso" and "2026" in r.cuenta


def test_dice_si_la_otra_definicion_no_se_cumple(datos):
    f = leida(indicador="extranjeros", anio=2025, cifra=9000000, precision="mas_de")
    r = juzgar(quitar_inventos(f, "Había más de 9 millones de inmigrantes en 2025"), datos)
    assert r.veredicto == "correcto"
    assert any("No se cumple" in s and "nacionalidad" in s for s in r.supuestos)


def test_mes_sin_anio_se_pregunta(datos):
    f = leida(indicador="inflacion", cifra=10.8)
    assert (
        juzgar(quitar_inventos(f, "La inflación llega al 10,8 % en julio"), datos).tipo
        == "pregunta"
    )
