"""El glosario aclara el nombre del INE sin cambiar lo que mide."""

import pytest

from comprobador.buscar import Tabla
from comprobador.nombres import describir, nombre_claro
from comprobador.series import Serie


def serie(operacion, nombre, tabla="Una tabla por sexo"):
    t = Tabla(ids=[1], tabla=tabla, operacion=operacion, nombre_operacion="Encuesta")
    return Serie(codigo="X1", nombre=nombre, tabla=t)


@pytest.mark.parametrize(
    "operacion, nombre, claro",
    [
        ("TV", "Urbano por metro. Viajeros transportados. Total Nacional.", "viajeros en metro"),
        ("ECM", "II.Tumores. Total. Total Nacional.", "muertes por cáncer y otros tumores"),
        (
            "EPA",
            "Parados. 2 años o más.",
            "personas en paro desde hace dos años o más",
        ),
        ("MNPN", "Española. Nacimiento.", "nacimientos de madre española"),
        ("EOAC", "Nacional. Pernoctaciones. Total.", "noches de alojamiento en campings"),
        ("ETDP", "Total Nacional. Vivienda nueva. Compraventa.", "viviendas nuevas vendidas"),
        ("CONM", "Total Nacional. Total.", "una tabla"),
    ],
)
def test_nombres_claros(operacion, nombre, claro):
    assert nombre_claro(serie(operacion, nombre)) == claro


def test_lo_que_no_conoce_lo_deja_como_esta():
    raro = "Población con ingresos por debajo del 60% de la mediana"
    assert nombre_claro(serie("ADRH", raro)) == raro[0].lower() + raro[1:]


def test_no_pierde_el_grupo_ni_las_siglas():
    assert "mujeres" in nombre_claro(serie("EPA", "Mujeres. Asalariados. Total Nacional."))
    assert "COVID-19" in nombre_claro(serie("ECM", "COVID-19. Total. Total Nacional."))


def test_describir_dice_de_donde_sale():
    assert describir(serie("EPA", "Parados.")) == "Personas en paro | Una tabla por sexo | Encuesta"
