"""Frases con varias cifras."""

import pytest

pytest.importorskip("langgraph")

from test_agente import montar, preguntar

from comprobador.agente import DESDE_CUANDO, completar
from comprobador.chat import Mensaje
from comprobador.partir import con_la_fecha, fiables, mismo_dato
from comprobador.series import leer_cifra, sin_partida

DOS = "El paro baja un 10 % y el empleo sube un 5 % en 2025"
BIEN = ["El paro baja un 10 % en 2025", "El empleo sube un 5 % en 2025"]


def test_acepta_partes_que_repiten_el_sujeto_y_el_verbo():
    assert fiables(DOS, BIEN)
    assert fiables(
        "La compra ha subido un 43%, el diésel un 52% y la luz un 13%",
        ["La compra ha subido un 43 %", "El diésel ha subido un 52 %", "La luz ha subido un 13 %"],
    )
    assert fiables(
        "El alquiler sube un 9,5% en un año y alcanza los 1.535 euros mensuales",
        ["El alquiler sube un 9,5% en un año", "El alquiler alcanza los 1.535 euros mensuales"],
    )


@pytest.mark.parametrize(
    "partes",
    [
        [],
        BIEN[:1],
        ["El empleo sube un 10 % en 2025", "El paro baja un 5 % en 2025"],
        ["El paro baja un 10 % en 2025", "El empleo baja un 5 % en 2025"],
        ["El paro baja un 10 %", "El empleo sube un 5 %"],
        ["El paro juvenil baja un 10 % en 2025", "El empleo sube un 5 % en 2025"],
        ["El paro baja un 10 % en 2025", "El empleo sube 5 personas en 2025"],
        ["El paro baja un 10 % en 2025", "El empleo sube un 6 % en 2025"],
        [DOS, DOS],
    ],
)
def test_rechaza_partes_que_cambian_lo_que_dice_la_frase(partes):
    assert not fiables(DOS, partes)


def test_no_separa_un_cambio_de_una_cifra_a_otra():
    partes = ["El paro ha pasado del 15 %", "El paro ha pasado al 10 %"]
    assert not fiables("El paro ha pasado del 15 % al 10 %", partes)


FRASE = "En 2025 hubo 500 cosas y 300 casos"


def test_el_agente_ensena_las_partes_y_no_juzga():
    agente, buscador, _ = montar({}, lambda s: [1])
    agente.partidor = lambda f: ["En 2025 hubo 500 cosas", "En 2025 hubo 300 casos"]
    r = preguntar(agente, FRASE)
    assert r.tipo == "partes" and len(r.opciones) == 2 and r.veredicto is None
    assert not buscador.consultas


def test_si_no_se_puede_partir_lo_dice():
    agente, _, _ = montar({}, lambda s: [1])
    agente.partidor = lambda f: ["En 2025 hubo 500 cosas"]
    r = preguntar(agente, FRASE)
    assert r.veredicto == "no_comprobable" and "varias cifras" in r.texto


@pytest.mark.parametrize(
    "frase, falta",
    [
        ("La compra ha subido un 43 %", True),
        ("Los precios han subido un 22 % desde que gobierna Sánchez", True),
        ("La compra ha subido un 43 % desde 2018", False),
        ("La vivienda ha subido un 12 % en el último año", False),
        ("La vivienda sube un 12 %", False),
        ("La inflación ha bajado al 2 %", False),
    ],
)
def test_detecta_que_falta_desde_cuando(frase, falta):
    assert sin_partida(frase) is falta


def test_pregunta_desde_cuando_y_une_la_respuesta():
    agente, buscador, _ = montar({}, lambda s: [])
    r = preguntar(agente, "Las cosas han subido un 43 %")
    assert r.tipo == "pregunta" and r.texto == DESDE_CUANDO and not buscador.consultas
    mensajes = [
        Mensaje(de="usuario", texto="Las cosas han subido un 43 %"),
        Mensaje(de="chat", texto=DESDE_CUANDO),
        Mensaje(de="usuario", texto="en 2018"),
    ]
    assert completar(mensajes)[0].texto == "Las cosas han subido un 43 % desde 2018"
    agente.responder(mensajes)
    assert buscador.consultas


@pytest.mark.parametrize(
    ("frase", "partes"),
    [
        (
            "Se venden 500 coches en mayo, un 3,5% más",
            ["Se venden 500 coches en mayo", "Se venden coches en mayo, un 3,5% más"],
        ),
        (
            "La venta de coches cae un 13,4% en mayo, con 54.548 unidades",
            [
                "La venta de coches cae un 13,4% en mayo",
                "La venta de coches cae en mayo, con 54.548 unidades",
            ],
        ),
        ("El paro baja en 500 personas, un 3 % menos", []),
        ("Se venden 500 coches en mayo, un 3 % más que en 2024", []),
        ("El paro sube al 10 % en mayo, con 500 parados más", []),
        ("El pan sube un 5 % y la leche un 7 %", []),
    ],
)
def test_una_cantidad_y_su_cambio_se_separan_sin_el_modelo(frase, partes):
    assert mismo_dato(frase) == partes


def test_la_cantidad_no_se_confunde_con_el_cambio():
    una, otra = mismo_dato("La venta de coches cae un 13,4% en mayo, con 54.548 unidades")
    assert leer_cifra(una).quiere_variacion
    assert leer_cifra(otra).cuenta == "variacion" and leer_cifra(otra).tramo is None
    assert leer_cifra("Se venden coches en mayo, un 3,5% menos").quiere_variacion


def test_el_record_del_final_no_estorba():
    frase = "La venta de coches sube un 10,8% en mayo con 45.907 unidades, máximos en 16 años"
    assert mismo_dato(frase) == [
        "La venta de coches sube un 10,8% en mayo",
        "La venta de coches sube en mayo, con 45.907 unidades",
    ]


def test_el_gasto_en_euros_pierde_el_verbo_que_sobra():
    _, cambio = mismo_dato("El gasto supera los 7.800 millones de euros en enero, un 9,3% más")
    assert cambio == "El gasto en enero, un 9,3% más"


def test_la_fecha_del_titulo_vale_para_todas_las_partes():
    frase = "EPA tercer trimestre 2026: el paro sube al 10 % y el empleo marca 22 millones"
    partes = ["EPA tercer trimestre 2026: el paro sube al 10 %", "el empleo marca 22 millones"]
    assert con_la_fecha(frase, partes) == [
        partes[0],
        "el empleo marca 22 millones en el tercer trimestre de 2026",
    ]
    assert con_la_fecha("Datos: el paro sube", ["a", "b"]) == ["a", "b"]


def test_el_anio_no_impide_separar_y_no_se_pierde_el_sujeto():
    frase = "En mayo de 2025 se vendieron 41.626 coches, un 19,6 % menos"
    assert mismo_dato(frase) == [
        "En mayo de 2025 se vendieron 41.626 coches",
        "En mayo de 2025 se vendieron coches, un 19,6 % menos",
    ]
    assert mismo_dato("La venta de coches cae un 5 % en mayo de 2025, con 500 unidades")[1] == (
        "La venta de coches cae en mayo de 2025, con 500 unidades"
    )
