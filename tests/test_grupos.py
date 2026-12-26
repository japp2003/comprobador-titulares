import pytest

from comprobador.buscar import Tabla
from comprobador.extraer import Ficha, quitar_inventos
from comprobador.principales import sueltas
from comprobador.series import Serie, es_de_otro_origen, leer_cifra


def serie(nombre, tabla="Tasas de paro por nacionalidad"):
    t = Tabla(operacion="EPA", nombre_operacion="EPA", tabla=tabla, ids=[1])
    return Serie(codigo="X", nombre=nombre, tabla=t)


TOTAL = serie("Tasa de paro. Total Nacional. Total.")
ESPAÑOLA = serie("Tasa de paro. Total Nacional. Española.")
EXTRANJERA = serie("Tasa de paro. Total Nacional. Extranjera: Total.")


@pytest.mark.parametrize(
    ("frase", "fuera"),
    [
        ("Hay un X % de inmigrantes legales en paro", [TOTAL, ESPAÑOLA]),
        ("El paro de los extranjeros es del X %", [TOTAL, ESPAÑOLA]),
        ("Hay un X % de españoles en paro", [EXTRANJERA]),  # puede referirse a todos: se pregunta
        ("La tasa de paro es del X %", []),
        ("Ya viven X millones de españoles en el extranjero", []),
        ("Vinieron X millones de turistas extranjeros", []),
    ],
)
def test_descarta_las_series_de_otro_grupo(frase, fuera):
    todas = [TOTAL, ESPAÑOLA, EXTRANJERA]
    assert [s for s in todas if es_de_otro_origen(frase, s)] == fuera


@pytest.mark.parametrize(
    ("frase", "detalle"),
    [
        ("Hay un 15 % de españoles en paro", "un grupo de población"),
        ("El paro de los inmigrantes es del 15 %", "un grupo de población"),
        ("El paro en España es del 15 %", None),
        ("El paro español es del 15 %", None),
    ],
)
def test_el_paro_de_un_grupo_no_se_juzga_con_la_tasa_de_todos(frase, detalle):
    campos = dict.fromkeys(Ficha.model_fields) | {
        "indicador": "paro",
        "forma": "nivel",
        "precision": "exacta",
        "cifra": "15",
    }
    assert quitar_inventos(Ficha(**campos), frase).detalle == detalle


@pytest.mark.parametrize(
    ("frase", "codigos"),
    [
        ("Hay un 15 % de españoles en paro", ["EPA453102"]),
        ("Hay un 15 % de inmigrantes legales en paro", ["EPA453103"]),
        ("Hay un millón de puestos de trabajo que no se cubren", ["ETCL2925"]),
        ("Hay 3 millones de españoles en paro", []),  # la serie es una tasa
        ("La tasa de paro es del 15 %", []),
    ],
)
def test_datos_sueltos_que_el_buscador_no_encuentra(frase, codigos):
    assert [s.codigo for s in sueltas(frase, leer_cifra(frase))] == codigos
