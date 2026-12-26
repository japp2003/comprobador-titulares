import re

import pytest

from comprobador.buscar import Tabla
from comprobador.organismos import FUERA, de_otro
from comprobador.series import Serie, es_de_otro_sexo


@pytest.mark.parametrize(
    ("frase", "quien"),
    [
        ("Ha habido 200.000 desahucios", "Poder Judicial"),
        ("Hay 22 millones de afiliados", "Seguridad Social"),
        ("El SMI ha subido un 60 %", "BOE"),
        ("Se han terminado 100.000 viviendas", "Ministerio de Vivienda"),
        ("Las llegadas irregulares bajan un 30 %", "Interior"),
        ("Hay 850.000 personas en listas de espera", "Sanidad"),
    ],
)
def test_dice_quien_publica_lo_que_no_es_del_ine(frase, quien):
    assert quien in de_otro(frase)[1].nombre


@pytest.mark.parametrize(
    "frase",
    [
        "Se vendieron 700.000 viviendas en 2025",
        "El precio de la vivienda ha subido un 12 %",
        "Hay 2,6 millones de parados",
        "Se firmaron 500.000 hipotecas",
        "En 2025 hubo 10.000 ejecuciones hipotecarias de viviendas",
        "Un 30 % de los trabajadores tiene un contrato temporal",
        "Han llegado 1,3 millones de inmigrantes",
    ],
)
def test_no_aparta_lo_que_si_publica_el_ine(frase):
    assert de_otro(frase) is None


def test_reconoce_lo_que_habla_de_otros_paises():
    assert re.search(FUERA, "hay 93 millones de pobres en la unión europea")
    assert not re.search(FUERA, "vinieron 10 millones de turistas de francia")


def test_no_ofrece_series_de_un_sexo_que_la_frase_no_nombra():
    t = Tabla(operacion="EPA", nombre_operacion="EPA", tabla="Parados", ids=[1])
    s = Serie(codigo="X", nombre="Parados. Total Nacional. Mujeres.", tabla=t)
    assert es_de_otro_sexo("Hay X millones de parados", s)
    assert not es_de_otro_sexo("Hay X millones de mujeres en paro", s)
