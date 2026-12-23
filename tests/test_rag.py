import pytest

pytest.importorskip("langgraph")

from comprobador.agente import Agente
from comprobador.buscar import PorPalabras, Tabla
from comprobador.chat import Mensaje
from comprobador.eurostat import Instantanea
from comprobador.extraer import Ficha, quitar_inventos
from comprobador.series import INE


def ficha(**k):
    base = dict.fromkeys(Ficha.model_fields) | {"forma": "nivel", "precision": "exacta"}
    return Ficha(**(base | k))


@pytest.fixture
def buscador():
    t = Tabla(operacion="ENSD", nombre_operacion="Divorcios", tabla="Divorcios", ids=[7])
    return PorPalabras([t, t.model_copy(update={"tabla": "Entradas en frontera"})])


class SinCifras:
    def buscar(self, frase, k):
        return []


class SinSeries(INE):
    def series(self, tabla):
        return []


def preguntar(frase, buscador):
    lector = lambda _: ficha(indicador="otro")  # noqa: E731
    agente = Agente(
        Instantanea([]), buscador, SinCifras(), SinSeries(), lector, redactor=lambda f: f
    )
    return agente.responder([Mensaje(de="usuario", texto=frase)])


def test_sin_serie_propone_tablas_pero_no_juzga(buscador):
    r = preguntar("Hay menos divorcios que antes", buscador)
    assert r.veredicto == "no_comprobable" and "podrían" in r.texto
    assert r.fuentes[0]["url"].endswith("t=7")


def test_propone_tablas_aunque_hable_de_un_record(buscador):
    assert preguntar("Hay más divorcios que nunca", buscador).fuentes


def test_no_propone_tablas_para_entradas_irregulares(buscador):
    assert not preguntar("En Ceuta hubo 70.000 entradas", buscador).fuentes


def test_sin_resultados_deja_la_respuesta_normal(buscador):
    r = preguntar("Soy el mejor", buscador)
    assert not r.fuentes and "podrían" not in r.texto


def test_mezclar_pondera_la_descripcion():
    rag = pytest.importorskip("comprobador.rag")
    assert rag.mezclar([1.0, 0.0], None) == [1.0, 0.0]
    assert rag.mezclar([1.0, 0.0], [0.0, 1.0]) == pytest.approx([0.7, 0.3])


@pytest.mark.parametrize(
    ("frase", "leido"),
    [
        ("En 2025 se vendieron 711.000 viviendas", "vivienda"),
        ("España gasta en defensa el 2,7 % del PIB", "pib"),
        ("Hay 341.000 viviendas turísticas en España", "vivienda"),
        ("Vinieron 96 millones de turistas extranjeros", "inmigracion"),
        ("El 19,5 % de la población estaba en riesgo de pobreza", "poblacion"),
        ("Ya viven 3 millones de españoles en el extranjero", "extranjeros"),
        ("En 2025 la población activa era de 24,8 millones de personas", "poblacion"),
        ("En 2025 murieron 1.815 personas en accidentes de tráfico", "defunciones"),
        ("En 2025 nacieron 83.800 niños de madre extranjera", "nacimientos"),
        ("La edad media de los españoles es de 44,7 años", "poblacion"),
    ],
)
def test_las_reglas_no_se_quedan_frases_de_otro_tema(frase, leido):
    assert quitar_inventos(ficha(indicador=leido), frase).indicador == "otro"


@pytest.mark.parametrize(
    ("frase", "leido"),
    [
        ("La vivienda subió un 12,7 % en 2025", "vivienda"),
        ("Los extranjeros son el 15 % de la población", "extranjeros"),
        ("El PIB creció un 2,8 % en 2025", "pib"),
        ("La población creció un 1 % en 2025", "poblacion"),
        ("Los nacimientos se hundieron en 2024", "nacimientos"),
        ("En 2025 murieron 445.000 personas en España", "defunciones"),
    ],
)
def test_las_reglas_conservan_su_tema(frase, leido):
    assert quitar_inventos(ficha(indicador=leido), frase).indicador == leido
