"""Las respuestas se leen como frases y llevan el dato oficial."""

from decimal import Decimal

import pytest

from comprobador.buscar import Tabla
from comprobador.modelos import Indicador, Operador, Punto
from comprobador.redactar import cifra, concluir, de_serie, frente_a_cifra, hecho, hechos
from comprobador.series import Dato, Dicho, Resultado, Serie

D = Decimal


@pytest.mark.parametrize(
    "n, texto",
    [
        ("318005", "318.005"),
        ("1815", "1815"),
        ("24800000", "24,8 millones"),
        ("1000000", "1 millón"),
        ("49935642", "49.935.642"),
        ("10.45", "10,45"),
        ("100", "100"),
        ("-0.3", "−0,3"),
    ],
)
def test_cifras_en_espanol(n, texto):
    assert cifra(D(n)) == texto


@pytest.mark.parametrize(
    "indicador, punto, valor, texto",
    [
        ("nacimientos", {"anio": 2024}, "318005", "en 2024 nacieron 318.005 niños en España"),
        (
            "poblacion",
            {"anio": 2026, "periodo": "T4"},
            "50000000",
            "el 1 de octubre de 2026 vivían 50 millones de personas en España",
        ),
        ("pib", {"anio": 2020}, "-10.9", "en 2020 el PIB de España cayó un 10,9 %"),
        (
            "inflacion",
            {"anio": 2022, "periodo": "M07"},
            "10.8",
            "en julio de 2022 los precios subieron un 10,8 % en España frente a un año antes",
        ),
        (
            "saldo_migratorio",
            {"anio": 2013},
            "-250000",
            "en 2013 se fueron de España 250.000 personas más de las que llegaron",
        ),
    ],
)
def test_cada_dato_es_una_frase(indicador, punto, valor, texto):
    assert hecho(Indicador(indicador), Punto(geo="ES", **punto), D(valor)) == texto


@pytest.mark.parametrize("indicador", list(Indicador))
def test_todos_los_temas_tienen_frase(indicador):
    a, b = Punto(geo="ES", anio=2024), Punto(geo="ES", anio=2023)
    assert "2023" in hechos(indicador, [(a, D("5")), (b, D("4"))])


def test_avisa_si_cuenta_el_redondeo():
    dice = frente_a_cifra(Indicador.POBLACION, D(49600000), D(49000000), Operador.APROX)
    assert "contando el redondeo" in concluir(True, dice)
    assert concluir(False, dice) == "La frase habla de 49 millones, así que no se cumple."


def test_una_serie_del_ine_elegida_por_el_usuario():
    tabla = Tabla(ids=[1], tabla="Viajeros", operacion="TV", nombre_operacion="Transporte")
    serie = Serie(
        codigo="TV1",
        nombre="Urbano por metro. Viajeros transportados. Total Nacional.",
        tabla=tabla,
    )
    dato = Dato(valor=D(1457067000), periodo="suma de 2025", unidad="Viajeros")
    dicho = Dicho(
        valor=D(870000000),
        texto="870 millones",
        unidad="recuento",
        operador="igual",
        anio=2025,
        es_cambio=False,
    )
    r = Resultado(se_cumple=False, motivo="", serie=serie, dato=dato, dicho=dicho)
    assert de_serie(r) == (
        "Según el INE, en todo 2025 el dato de viajeros en metro fue de 1.457.067.000. "
        "La frase habla de 870 millones, así que no se cumple."
    )
