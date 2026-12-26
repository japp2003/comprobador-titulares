import pytest

from comprobador.extraer import normalizar
from comprobador.letras import a_cifras
from comprobador.series import leer_cifra, ocultar_cifra


@pytest.mark.parametrize(
    ("texto", "cifras"),
    [
        ("tres millones de parados", "3000000 de parados"),
        ("cuatro millones y medio de viviendas", "4500000 de viviendas"),
        ("3 millones y medio", "3500000"),
        ("un millón y medio", "1500000"),
        ("un millón de vacantes", "1000000 de vacantes"),
        ("medio millón", "500000"),
        ("un cuarto de millón", "250000"),
        ("doscientos mil", "200000"),
        ("treinta y cinco mil", "35000"),
        ("dos mil quinientos euros", "2500 euros"),
        ("mil euros", "1000 euros"),
        ("tres millones doscientos mil", "3200000"),
        ("cuarenta y nueve millones", "49000000"),
        ("dos mil millones", "2000000000"),
        ("3 mil millones", "3000000000"),
        ("en dos mil dieciocho", "en 2018"),
        ("un quince por ciento", "un 15 por ciento"),
        ("el treinta y dos coma cinco por ciento", "el 32,5 por ciento"),
        ("un diez y medio por ciento", "un 10,5 por ciento"),
        ("dos o tres millones", "2 o 3000000"),
        ("Veintidós mil", "22000"),
    ],
)
def test_lee_los_numeros_en_letra(texto, cifras):
    assert normalizar(texto) == cifras


@pytest.mark.parametrize(
    "texto",
    [
        "los dos partidos",
        "uno de cada cinco españoles",
        "8 por mil habitantes",
        "cientos de miles de personas",
        "cientos de millones",
        "varios millones",
        "7,5 millones",
        "30 mil",
        "una vivienda",
        "en los últimos siete años",
        "cien por cien",
    ],
)
def test_no_toca_lo_que_no_es_una_cifra(texto):
    assert a_cifras(texto) == texto


def test_ve_las_dos_cifras_y_no_compara_una_con_la_serie_de_la_otra():
    assert leer_cifra("Hay tres millones de parados y un millón de vacantes") is None
    assert leer_cifra("Hay tres millones de parados").valor == 3_000_000


def test_el_modelo_no_ve_la_cifra_aunque_vaya_en_letra():
    assert ocultar_cifra("Hay tres millones y medio de parados") == "Hay X millones de parados"
    assert ocultar_cifra("El paro es del quince por ciento") == "El paro es del X por ciento"


@pytest.mark.parametrize(
    "frase",
    [
        "Han llegado ocho millones de extranjeros desde que gobiernan",
        "Han llegado 6 millones de personas en los últimos años",
    ],
)
def test_lo_que_suma_varios_anios_no_se_compara_con_un_solo_dato(frase):
    assert leer_cifra(frase) is None
