"""Ningún veredicto sale sin que la persona confirme qué se compara."""

import pytest

pytest.importorskip("langgraph")

from test_agente import Buscador, Fuente, SinCifras

from comprobador import chat, redactar
from comprobador.agente import Agente
from comprobador.arranque import datos
from comprobador.chat import ES_ESO, NO_ES_ESO, Mensaje
from comprobador.extraer import Ficha
from comprobador.modelos import Indicador, Punto

BASE = dict.fromkeys(Ficha.model_fields) | {
    "indicador": "paro",
    "forma": "nivel",
    "precision": "exacta",
    "pais": "ES",
}


class Tasas(Fuente):
    def pedir(self, ruta):
        d = super().pedir(ruta)
        return d | {"Unidad": {"Nombre": "Porcentaje"}} if ruta.startswith("SERIE/") else d


def agente(**campos):
    ficha = Ficha(**BASE | campos)
    buscador = Buscador()
    a = Agente(
        datos,
        buscador,
        SinCifras(),
        Tasas({"S1": 12, "S2": 12}),
        lambda _: ficha,
        lambda frase, series: [1],
        lambda f: "nombre técnico",
        lambda frase, serie: 0.9,
    )
    return a, buscador


def decir(texto):
    return [Mensaje(de="usuario", texto=texto)]


FRASE = "La tasa de paro en España fue del 11,4 % en 2024"
PARO = {"anio": 2024, "cifra": "11,4"}


@pytest.mark.parametrize("cifra, veredicto", [("11,4", "correcto"), ("25", "falso")])
def test_una_regla_fija_espera_la_confirmacion(cifra, veredicto):
    a, _ = agente(anio=2024, cifra=cifra)
    r = a.responder(decir(f"La tasa de paro en España fue del {cifra} % en 2024"))
    assert r.tipo == "confirmar" and r.texto == ES_ESO
    assert r.opciones == ["Tasa de paro (España) | Dato de 2024 | Eurostat"]
    assert a.confirmar(r.hilo, 1).veredicto == veredicto


def test_al_preguntar_no_da_pistas_del_resultado():
    a, _ = agente(**PARO)
    r = a.responder(decir(FRASE))
    assert (r.veredicto, r.cuenta, r.dato, r.lectura) == (None,) * 4
    assert not (r.fuentes or r.supuestos or r.pasos or r.posible_revision)


def test_si_no_es_eso_y_dice_el_anio_busca_otra_serie():
    a, buscador = agente(anio=2025, cifra="11,4")
    frase = "La tasa de paro en España fue del 11,4 % en 2025"
    r = a.confirmar(a.responder(decir(frase)).hilo, 0)
    assert r.tipo == "confirmar" and r.texto != ES_ESO and buscador.consultas
    assert a.confirmar(r.hilo, 0).veredicto == "no_comprobable"


def test_si_no_es_eso_y_no_dice_cuando_se_calla():
    a, buscador = agente(cifra="26", ultimo_anio=True)
    r = a.responder(decir("La tasa de paro en España es del 26 %"))
    assert r.texto == ES_ESO
    r = a.confirmar(r.hilo, 0)
    assert r.veredicto == "no_comprobable" and r.texto == NO_ES_ESO and not buscador.consultas


def test_una_comprobacion_no_se_confirma_dos_veces_ni_con_otra_opcion():
    a, _ = agente(**PARO)
    hilo = a.responder(decir(FRASE)).hilo
    with pytest.raises(KeyError):
        a.confirmar(hilo, 2)
    a.confirmar(hilo, 1)
    with pytest.raises(KeyError):
        a.confirmar(hilo, 1)


def test_sin_agente_tambien_se_confirma():
    r = chat.responder(decir(FRASE), datos, lambda _: Ficha(**BASE | PARO))
    assert r.tipo == "confirmar" and r.veredicto is None
    with pytest.raises(KeyError):
        chat.confirmar(r.hilo, 2)
    assert chat.confirmar(r.hilo, 1).veredicto == "correcto"
    with pytest.raises(KeyError):
        chat.confirmar(r.hilo, 1)
    r = chat.responder(decir(FRASE), datos, lambda _: Ficha(**BASE | PARO))
    assert chat.confirmar(r.hilo, 0).texto == NO_ES_ESO


def test_todo_lo_que_se_puede_juzgar_sabe_decir_que_mide():
    assert set(redactar.MIDE) == set(Indicador)


def test_la_lectura_distingue_nivel_cambio_y_periodo():
    p = Punto(geo="ES", anio=2025, periodo="T1")
    antes = p.model_copy(update={"anio": 2018})
    que, cuando = redactar.lectura(Indicador.PARO, [p, antes], compara=True)
    assert que == "Cuánto cambia entre dos fechas: tasa de paro (España)"
    assert cuando == "Del primer trimestre de 2018 al primer trimestre de 2025"
    trimestral = p.model_copy(update={"variacion": "trimestral"})
    que, cuando = redactar.lectura(Indicador.PIB, [trimestral])
    assert que == "Crecimiento del PIB frente al trimestre anterior (España)"
    assert cuando == "Dato del primer trimestre de 2025"
    assert "no cuánto han subido" in redactar.lectura(Indicador.INFLACION, [p, antes], True)[0]
    francia = p.model_copy(update={"geo": "FR"})
    assert redactar.lectura(Indicador.PARO, [p, francia], True)[0].endswith("(España y Francia)")


def test_si_falla_la_busqueda_al_decir_que_no_se_explica(monkeypatch):
    import httpx
    from fastapi.testclient import TestClient

    from comprobador import web

    class Roto:
        def confirmar(self, hilo, opcion):
            raise httpx.ConnectError("sin red")

    monkeypatch.setattr(web, "agente", Roto())
    r = TestClient(web.app).post("/api/confirmar", json={"hilo": "x", "opcion": 0})
    assert r.status_code == 503 and "INE no responde" in r.json()["detail"]
