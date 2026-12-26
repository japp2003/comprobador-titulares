"""El servidor se prueba con un cliente MCP de verdad, conectado en el mismo proceso."""

import asyncio

import httpx
import pytest

pytest.importorskip("mcp")

from mcp import Client

from comprobador import servidor_mcp as s
from comprobador.buscar import Tabla
from comprobador.chat import Respuesta
from comprobador.conceptos import Concepto, Version
from comprobador.extraer import ModeloNoDisponible


def llamar(herramienta, **argumentos):
    async def _():
        async with Client(s.servidor) as cliente:
            return await cliente.call_tool(herramienta, argumentos)

    return asyncio.run(_())


def error(r):
    assert r.is_error
    return r.content[0].text


def version(codigo, periodo):
    return Version(codigo=codigo, nombre="Nacidos.", tabla="Nacidos", id_tabla=1, periodo=periodo)


CONCEPTO = Concepto(
    operacion="MNPN",
    nombre_operacion="Nacimientos",
    tabla="Nacidos",
    mide="Nacidos",
    versiones=[version("MES", 1), version("ANIO", 12)],
)


class SinTablas:
    def buscar(self, tema, k):
        return []


class AgenteFalso:
    def __init__(self, respuesta=None, fallo=None):
        self.respuesta, self.fallo, self.confirmado = respuesta, fallo, None
        self.conceptos, self.buscador = self, SinTablas()

    def responder(self, mensajes, fecha=None):
        if self.fallo:
            raise self.fallo
        return self.respuesta

    def confirmar(self, hilo, opcion):
        if hilo != "h1":
            raise KeyError(hilo)
        self.confirmado = opcion
        return Respuesta(tipo="veredicto", texto="Se cumple.", veredicto="correcto")

    def buscar(self, tema, k):
        if self.fallo:
            raise self.fallo
        return [CONCEPTO.model_copy(update={"operacion": "PROP"}), CONCEPTO]


@pytest.fixture
def poner(monkeypatch):
    def _(a):
        monkeypatch.setattr(s, "agente", lambda: a)
        return a

    return _


class INEFalso:
    """Solo hay dato en la serie anual."""

    def pedir(self, ruta):
        if ruta.startswith("SERIE/"):
            return {"Unidad": {"Nombre": "Personas"}, "Periodicidad": {"Id": 12}}
        if "/MES?" in ruta:
            return {"Data": []}
        return {"Data": [{"Valor": 318005, "FK_Periodo": 28, "Anyo": 2024, "Fecha": 1}]}


@pytest.fixture
def ine(monkeypatch):
    monkeypatch.setattr(s, "catalogo", lambda: {"MES": CONCEPTO, "ANIO": CONCEPTO})
    monkeypatch.setattr(s.arranque, "ine", INEFalso())


def test_ofrece_cuatro_herramientas_con_su_descripcion():
    async def _():
        async with Client(s.servidor) as cliente:
            return (await cliente.list_tools()).tools

    herramientas = {h.name: h for h in asyncio.run(_())}
    assert set(herramientas) == {
        "comprobar_frase",
        "confirmar_serie",
        "buscar_series",
        "leer_dato",
    }
    assert all(h.description for h in herramientas.values())
    assert "No elijas por ella" in herramientas["comprobar_frase"].description


def test_pide_que_elija_la_persona_y_termina_con_su_opcion(poner):
    a = poner(
        AgenteFalso(Respuesta(tipo="confirmar", texto="¿Cuál?", opciones=["A", "B"], hilo="h1"))
    )
    r = llamar("comprobar_frase", frase="Nacieron 318.000 niños").structured_content
    assert r["estado"] == "elegir_serie" and r["veredicto"] is None
    assert r["opciones"][1] == {"numero": 2, "que_mide": "B"}
    fin = llamar("confirmar_serie", comprobacion=r["comprobacion"], opcion=2).structured_content
    assert a.confirmado == 2 and fin["veredicto"] == "correcto"


def test_confirmar_algo_que_no_existe_lo_explica(poner):
    poner(AgenteFalso())
    assert "ya no existe" in error(llamar("confirmar_serie", comprobacion="otro", opcion=1))


def test_sin_ollama_dice_que_hacer(poner):
    poner(AgenteFalso(fallo=ModeloNoDisponible("x")))
    assert "Ollama" in error(llamar("comprobar_frase", frase="Nacieron 318.000 niños"))


def test_buscar_no_da_datos_ni_proyecciones(poner):
    poner(AgenteFalso())
    r = llamar("buscar_series", tema="nacimientos").structured_content["result"]
    assert [x["codigo"] for x in r] == ["ANIO"]
    assert "valor" not in r[0] and r[0]["url"].startswith("https://www.ine.es/")


@pytest.mark.parametrize("a", [None, AgenteFalso(fallo=OSError("base parada"))])
def test_buscar_sin_base_dice_que_hacer(poner, a):
    poner(a)
    assert "base_datos.sh" in error(llamar("buscar_series", tema="nacimientos"))


@pytest.mark.parametrize("anio", [2024, None])
def test_lee_el_dato_en_la_version_que_lo_tenga(ine, anio):
    r = llamar("leer_dato", codigo="MES", anio=anio).structured_content
    assert (r["valor"], r["periodo"], r["codigo"]) == (318005, "2024", "ANIO")


def test_leer_un_periodo_sin_dato_no_inventa(ine):
    assert "no tiene un dato claro" in error(llamar("leer_dato", codigo="MES", anio=1990))


def test_una_serie_inventada_no_llega_al_ine(ine):
    assert "No conozco" in error(llamar("leer_dato", codigo="../OTRA"))


def test_si_el_ine_falla_no_dice_que_no_hay_dato(ine, monkeypatch):
    class Caido:
        def pedir(self, ruta):
            raise httpx.ConnectError("x")

    monkeypatch.setattr(s.arranque, "ine", Caido())
    assert "no responde" in error(llamar("leer_dato", codigo="MES", anio=2024))


def test_si_la_base_no_estaba_lo_vuelve_a_intentar(monkeypatch):
    abiertos = iter([None, "agente"])
    monkeypatch.setattr(s, "_agente", None)
    monkeypatch.setattr(s.arranque, "abrir_agente", lambda: next(abiertos))
    assert [s.agente(), s.agente(), s.agente()] == [None, "agente", "agente"]


def test_lee_tambien_las_series_que_salen_de_una_tabla(poner, ine, monkeypatch):
    tabla = Tabla(ids=[1], tabla="Viajeros", operacion="TV", nombre_operacion="Transporte")
    metro = s.Serie(codigo="METRO", nombre="Urbano por metro.", tabla=tabla)
    poner(AgenteFalso())
    monkeypatch.setattr(s, "_vistas", {})
    monkeypatch.setattr(s, "candidatas", lambda *_: [metro])
    assert "No conozco" in error(llamar("leer_dato", codigo="METRO"))
    r = llamar("buscar_series", tema="viajeros en metro").structured_content["result"]
    assert [x["codigo"] for x in r] == ["ANIO", "METRO"]
    assert not llamar("leer_dato", codigo="METRO", anio=2024).is_error


def test_varias_cifras_devuelve_las_partes(monkeypatch):
    partes = Respuesta(tipo="partes", texto="Lleva 2 cifras", opciones=["una", "otra"])
    monkeypatch.setattr(s, "_agente", AgenteFalso(partes))
    r = llamar("comprobar_frase", frase="una y otra").structured_content
    assert r["estado"] == "varias_cifras" and [o["que_mide"] for o in r["opciones"]] == [
        "una",
        "otra",
    ]
