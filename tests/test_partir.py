"""Frases con varias cifras."""

import pytest

pytest.importorskip("langgraph")

from test_agente import montar, preguntar

from comprobador.agente import DESDE_CUANDO, completar
from comprobador.chat import Mensaje
from comprobador.partir import fiables
from comprobador.series import sin_partida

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
