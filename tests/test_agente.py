import pytest

pytest.importorskip("langgraph")

from comprobador.agente import Agente
from comprobador.buscar import Tabla
from comprobador.chat import Mensaje
from comprobador.eurostat import Instantanea
from comprobador.extraer import Ficha
from comprobador.series import INE, Serie

FRASE = "En 2025 hubo 500 cosas"


def tabla(n):
    return Tabla(operacion="ENSD", nombre_operacion="Op", tabla=f"Tabla {n}", ids=[n])


class Buscador:
    """La primera búsqueda trae la tabla 1; con otras palabras, también la 2."""

    def __init__(self):
        self.consultas = []

    def buscar(self, consulta, k):
        self.consultas.append(consulta)
        return [tabla(1)] if len(self.consultas) == 1 else [tabla(1), tabla(2)]


class SinCifras:
    def __init__(self):
        self.consultas = []

    def buscar(self, consulta, k):
        self.consultas.append(consulta)
        return []


class Fuente(INE):
    def __init__(self, valores):
        self.valores = valores  # código -> valor anual de 2025

    def series(self, t):
        return [Serie(codigo=f"S{t.ids[0]}", nombre="Total", tabla=t, anual=1)]

    def pedir(self, ruta):
        codigo = ruta.split("/")[1].split("?")[0]
        if ruta.startswith("SERIE/"):
            return {"Unidad": {"Nombre": "Cosas"}, "Periodicidad": {"Id": 12}}
        valor = self.valores[codigo]
        return {"Data": [{"Anyo": 2025, "FK_Periodo": 28, "Valor": valor, "Fecha": 1}]}


def montar(valores, elector, medidor=lambda frase, serie: 0.9):
    campos = dict.fromkeys(Ficha.model_fields) | {
        "indicador": "otro",
        "forma": "nivel",
        "precision": "exacta",
    }
    buscador, vistas = Buscador(), []

    def elegir(frase, series):
        vistas.append([s.codigo for s in series])
        return elector(series)

    agente = Agente(
        Instantanea([]),
        buscador,
        SinCifras(),
        Fuente(valores),
        lambda _: Ficha(**campos),
        elegir,
        lambda f: "nombre técnico",
        medidor,
    )
    return agente, buscador, vistas


def preguntar(agente, frase=FRASE):
    return agente.responder([Mensaje(de="usuario", texto=frase)])


def test_si_acierta_a_la_primera_no_busca_mas():
    agente, buscador, _ = montar({"S1": 500}, lambda s: [1])
    r = agente.confirmar(preguntar(agente).hilo, 1)
    assert r.veredicto == "correcto" and r.dato == 500 and len(buscador.consultas) == 1


def test_si_ninguna_sirve_busca_con_otras_palabras_y_no_repite():
    agente, buscador, vistas = montar(
        {"S1": 1, "S2": 500}, lambda s: [i for i, x in enumerate(s, 1) if x.codigo == "S2"]
    )
    assert preguntar(agente).tipo == "confirmar"
    assert buscador.consultas[1] == "nombre técnico"
    assert vistas == [["S1"], ["S2"]]


def test_no_busca_otra_serie_porque_la_cifra_no_cuadre():
    agente, _, vistas = montar({"S1": 9_000_000, "S2": 500}, lambda s: [1])
    r = agente.confirmar(preguntar(agente).hilo, 1)
    assert r.veredicto == "no_comprobable" and "tan lejos" in r.texto and r.fuentes
    assert vistas == [["S1"]]


def test_ofrece_varias_y_juzga_con_la_que_elige_el_usuario():
    agente, buscador, _ = montar({"S1": 700, "S2": 500}, lambda s: [1, 2])
    buscador.consultas.append("ya hubo una")
    r = preguntar(agente)
    assert len(r.opciones) == 2
    assert agente.confirmar(r.hilo, 2).veredicto == "correcto"


def test_no_ofrece_dos_veces_el_mismo_dato():
    agente, buscador, _ = montar({"S1": 500, "S2": 500}, lambda s: [1, 2])
    buscador.consultas.append("ya hubo una")
    assert len(preguntar(agente).opciones) == 1


def test_una_opcion_que_no_existe_no_se_acepta():
    agente, _, _ = montar({"S1": 500}, lambda s: [1])
    hilo = preguntar(agente).hilo
    with pytest.raises(KeyError):
        agente.confirmar(hilo, 5)
    assert agente.confirmar(hilo, 1).veredicto == "correcto"


def segunda(valor=500):
    return montar({"S2": valor}, lambda s: [1] if s[0].codigo == "S2" else [])[0]


def test_pregunta_por_la_serie_sin_dar_el_dato():
    agente = segunda(640)
    r = preguntar(agente)
    assert r.tipo == "confirmar" and r.veredicto is None and r.dato is None
    assert "Tabla 2" in r.opciones[0]
    assert "Dato de 2025" in r.opciones[0]
    assert "640" not in " ".join([r.texto, *r.opciones, *r.pasos])
    assert agente.confirmar(r.hilo, 1).veredicto == "falso"


def test_si_el_usuario_dice_que_no_no_hay_veredicto():
    agente = segunda()
    r = agente.confirmar(preguntar(agente).hilo, 0)
    assert r.veredicto == "no_comprobable" and r.fuentes and r.dato is None


def test_no_se_puede_confirmar_dos_veces():
    agente = segunda()
    hilo = preguntar(agente).hilo
    agente.confirmar(hilo, 1)
    with pytest.raises(KeyError):
        agente.confirmar(hilo, 1)


def test_cruza_las_consultas_en_el_segundo_intento():
    agente, buscador, _ = montar({}, lambda s: [])
    preguntar(agente)
    assert "cosas" in buscador.consultas[0] and buscador.consultas[1] == "nombre técnico"
    primera, segunda = agente.conceptos.consultas
    assert primera == "nombre técnico" and "cosas" in segunda


def test_se_rinde_tras_el_maximo_de_busquedas():
    agente, buscador, _ = montar({}, lambda s: [])
    r = preguntar(agente)
    assert r.veredicto == "no_comprobable" and r.fuentes and len(buscador.consultas) == 2


def test_sin_cifra_no_pregunta_al_modelo_por_series():
    agente, _, vistas = montar({}, lambda s: [1])
    assert preguntar(agente, "Hay más cosas que nunca").veredicto == "no_comprobable"
    assert vistas == []


def test_no_manda_la_cifra_al_redactor():
    agente, _, _ = montar({}, lambda s: [])
    recibido = []
    agente.redactor = lambda f: recibido.append(f) or "x"
    preguntar(agente)
    assert "500" not in recibido[0]


def test_nunca_juzga_con_una_serie_elegida_sola():
    agente, _, _ = montar({"S1": 500}, lambda s: [1])
    r = preguntar(agente)
    assert r.tipo == "confirmar" and r.veredicto is None


def test_el_estado_guardado_se_recupera_sin_tipos_desconocidos(caplog):
    agente = segunda()
    agente.confirmar(preguntar(agente).hilo, 1)
    assert "unregistered" not in caplog.text and "Blocked" not in caplog.text


def test_no_propone_una_serie_que_mide_otra_cosa():
    agente, buscador, _ = montar({"S1": 500, "S2": 500}, lambda s: [1], lambda f, s: 0.1)
    r = preguntar(agente)
    assert r.tipo == "veredicto" and r.veredicto == "no_comprobable" and not r.opciones
    assert len(buscador.consultas) == 2


def test_pone_primero_la_mas_parecida_y_no_la_que_cuadra():
    parecido = {"S1": 0.4, "S2": 0.8}
    agente, buscador, _ = montar(
        {"S1": 500, "S2": 700}, lambda s: [1, 2], lambda f, s: parecido[s.codigo]
    )
    buscador.consultas.append("ya hubo una")
    r = preguntar(agente)
    assert "Tabla 2" in r.opciones[0]
    assert agente.confirmar(r.hilo, 1).veredicto == "falso"


def test_un_cambio_de_varios_anios_va_al_buscador_aunque_haya_regla_fija():
    agente, buscador, _ = montar({"S1": 500}, lambda s: [])
    campos = dict.fromkeys(Ficha.model_fields) | {
        "indicador": "vivienda",
        "forma": "nivel",
        "precision": "exacta",
        "pais": "ES",
    }
    agente.lector = lambda _: Ficha(**campos)
    preguntar(agente, "La vivienda ha subido un 50 % en los últimos ocho años")
    assert buscador.consultas
    buscador.consultas.clear()
    r = preguntar(agente, "La vivienda ha subido un 50 % en Alemania desde 2018")
    assert not buscador.consultas and r.veredicto == "no_comprobable"
