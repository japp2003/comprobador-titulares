"""El chat solo juzga sin preguntar si reconoce toda la frase. Las frases son inventadas."""

from decimal import Decimal

import pytest

from comprobador.arranque import datos
from comprobador.buscar import Tabla
from comprobador.chat import juzgar
from comprobador.extraer import Ficha, es_aproximada, quitar_inventos
from comprobador.principales import general
from comprobador.series import Serie, es_de_otro_grupo, leer_cifra, margen, sin_partida


def leida(indicador: str, frase: str, cifra: str = "10"):
    campos = dict.fromkeys(Ficha.model_fields) | {
        "indicador": indicador,
        "forma": "nivel",
        "precision": "exacta",
        "cifra": cifra,
    }
    return quitar_inventos(Ficha(**campos), frase)


def serie(nombre: str, tabla: str = "Tabla", operacion: str = "EPA") -> Serie:
    t = Tabla(operacion=operacion, nombre_operacion="Encuesta", tabla=tabla, ids=[1])
    return Serie(codigo="X1", nombre=nombre, tabla=t)


@pytest.mark.parametrize(
    ("indicador", "frase"),
    [
        ("paro", "La tasa de paro real es del 10 %"),
        ("paro", "El paro entre universitarios es del 10 %"),
        ("paro", "La prestación por desempleo sube un 10 %"),
        ("inflacion", "La inflación acumulada es del 10 %"),
        ("inflacion", "Los precios industriales suben un 10 %"),
        ("pib", "El PIB nominal creció un 10 %"),
        ("pib", "El PIB por ocupado creció un 10 %"),
        ("vivienda", "Las nuevas viviendas suben un 10 %"),
        ("vivienda", "La vivienda en la costa sube un 10 %"),
    ],
)
def test_una_palabra_desconocida_impide_juzgar_directamente(indicador, frase):
    assert leida(indicador, frase).indicador == "otro"


@pytest.mark.parametrize(
    ("indicador", "frase"),
    [
        ("paro", "La tasa de paro se ha reducido al entorno del 10 %"),
        ("paro", "Tenemos un paro del 10 %"),
        ("inflacion", "La inflación ya está por debajo del 10 %"),
        ("inflacion", "El coste de la vida se ha disparado un 10 %"),
        ("pib", "El PIB rebotó un 10 % tras hundirse por la pandemia"),
        ("vivienda", "Comprar una casa es un 10 % más caro que hace un año"),
    ],
)
def test_las_frases_corrientes_se_siguen_juzgando(indicador, frase):
    f = leida(indicador, frase)
    assert f.indicador == indicador and f.detalle is None


@pytest.mark.parametrize(
    ("antes", "esperado"),
    [
        ("el paro ronda el ", True),
        ("el paro está en el entorno del ", True),
        ("en torno a los ", True),
        ("casi un ", True),
        ("el paro es del ", False),
        ("ronda máximos y sube un ", False),
    ],
)
def test_reconoce_las_cifras_aproximadas(antes, esperado):
    assert es_aproximada(antes) is esperado


def test_una_cifra_aproximada_admite_un_diez_por_ciento():
    assert margen(leer_cifra("El paro ronda el 10 %")) == Decimal(1)
    assert margen(leer_cifra("El paro es del 10 %")) == Decimal("0.5")


@pytest.mark.parametrize(
    ("frase", "veredicto"),
    [
        ("El paro en España fue en 2025 de en torno al 11 %", "correcto"),
        ("El paro en España fue en 2025 de en torno al 13 %", "falso"),
    ],
)
def test_en_torno_a_no_vale_para_cualquier_cifra(frase, veredicto):
    f = leida("paro", frase, "11" if "11" in frase else "13").model_copy(
        update={"pais": "ES", "anio": 2025, "sobra_texto": False}
    )
    assert juzgar(f, datos).veredicto == veredicto


def test_la_inflacion_acumulada_se_calcula_desde_ese_anio():
    d = leer_cifra("La inflación acumulada desde 2015 es de un 20 %")
    assert (d.desde, d.cuenta) == (2015, "variacion")
    assert sin_partida("La inflación acumulada es del 20 %")


@pytest.mark.parametrize(
    ("frase", "nombre", "otro"),
    [
        ("El paro de los africanos es del 25 %", "Tasa de paro. Extranjera: Total.", True),
        ("El paro de los africanos es del 25 %", "Tasa de paro. África.", False),
        ("La temporalidad de las comunidades autónomas es del 40 %", "Temporal. Total.", True),
        ("Hay 3 millones de trabajadores extranjeros", "Población. Extranjera.", True),
        ("Hay 3 millones de trabajadores extranjeros", "Ocupados. Extranjera: Total.", False),
        ("El 90 % de las empresas son pequeñas", "Porcentaje de trabajadores, servicios.", True),
        ("El 90 % de las empresas son pequeñas", "Porcentaje de empresas pequeñas.", False),
        ("El 26 % de los españoles es pobre", "Tasa de riesgo de pobreza.", False),
    ],
)
def test_la_serie_tiene_que_nombrar_el_grupo(frase, nombre, otro):
    assert es_de_otro_grupo(frase, serie(nombre)) is otro


def test_se_avisa_de_las_palabras_que_no_se_entienden():
    f = leida("paro", "La tasa de paro real es del 15 %")
    assert (f.tema_dudoso, f.sin_reconocer) == ("paro", ["real"])


def test_si_solo_sobra_una_palabra_se_ofrece_la_cifra_general():
    dicho = leer_cifra("La tasa de paro real es del 15 %")
    assert [s.codigo for s in general("paro", dicho)] == ["EPA452434"]
    assert general(None, dicho) == []
    assert general("paro", leer_cifra("El paro real ha subido un 40 % desde 2018")) == []


@pytest.mark.parametrize(
    ("frase", "otro"),
    [("Un crecimiento económico del 3 %", True), ("El PIB nominal crece un 3 %", False)],
)
def test_el_pib_es_el_real_si_no_se_dice_otra_cosa(frase, otro):
    nominal = serie("Producto interior bruto. Precios corrientes.", operacion="CNE")
    assert es_de_otro_grupo(frase, nominal) is otro
