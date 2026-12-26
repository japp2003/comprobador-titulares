"""Los fallos que salieron al medir con frases reales por tercera vez, con otras frases."""

import httpx
import pytest
from test_chat import datos, ficha  # noqa: F401
from test_fechas import hoy, juzgar, serie  # noqa: F401

from comprobador import redactar, series
from comprobador.agente import RECORD, _con_record
from comprobador.chat import juzgar as reglas
from comprobador.extraer import quitar_inventos
from comprobador.organismos import de_otro
from comprobador.partir import fiables
from comprobador.principales import principales
from comprobador.series import INE, es_de_otro_lugar, leer_cifra


@pytest.mark.parametrize(
    "frase",
    [
        "Las mujeres cobran un 20 % menos que los hombres",
        "El paro de los jóvenes supera en un 30 % al de los mayores",
        "Los inquilinos gastan un 15 % más que los propietarios",
    ],
)
def test_no_compara_dos_grupos_con_un_solo_dato(frase):
    assert leer_cifra(frase) is None


@pytest.mark.parametrize(
    "frase",
    [
        "Hay un 5 % más de turistas que en 2019",
        "Las exportaciones fueron un 5 % más altas que el año anterior",
        "En 2024 hubo un 5 % más de turistas",
        "La tasa de paro supera el 10 %",
    ],
)
def test_las_comparaciones_entre_fechas_siguen_igual(frase):
    assert leer_cifra(frase) is not None


def _ipc(texto, cifra, datos, **k):  # noqa: F811
    return reglas(quitar_inventos(ficha(indicador="inflacion", cifra=cifra, **k), texto), datos)


def test_una_decima_del_ipc_puede_ser_el_adelanto(datos):  # noqa: F811
    real = _ipc("La inflación fue del 10,8 % en julio de 2022", 10.8, datos, anio=2022)
    casi = _ipc("La inflación fue del 10,7 % en julio de 2022", 10.7, datos, anio=2022)
    lejos = _ipc("La inflación fue del 9,8 % en julio de 2022", 9.8, datos, anio=2022)
    assert real.veredicto == "correcto"
    assert casi.veredicto == "no_comprobable" and "una décima" in casi.texto
    assert lejos.veredicto == "falso"


def test_una_cifra_pequena_puede_ser_la_del_mes(datos):  # noqa: F811
    r = _ipc("Los precios bajaron un 0,3 % en julio de 2022", 0.3, datos, anio=2022)
    assert r.veredicto == "no_comprobable" and "solo ese mes" in r.texto
    r = _ipc("Los precios subieron un 0,3 % interanual en julio de 2022", 0.3, datos, anio=2022)
    assert r.veredicto == "falso"


def test_una_media_anual_de_precios_no_desmiente_lo_que_pasa_hoy():
    ipc = serie("IPC", "Índice", "Nacional. Fruta. Índice.")
    r = juzgar("La fruta ha subido un 60 % desde 2018", [(2018, 28, 100), (2025, 28, 140)], ipc)
    assert r.se_cumple is None and r.incompleto
    assert "no llega hasta hoy" in redactar.de_serie(r)


@pytest.mark.parametrize(
    ("frase", "quien"),
    [
        ("El sueldo sube a 1.500 euros tras el aumento del SMI", None),
        ("Tras la subida, el SMI llega a 1.200 euros", "BOE"),
        ("Hubo 9.000 ocupaciones ilegales en un año", "Interior"),
        ("El 70 % de los jóvenes cree que vivirá peor", "CIS"),
    ],
)
def test_el_contexto_no_decide_el_organismo(frase, quien):
    hallado = de_otro(frase)
    assert (hallado is None) if quien is None else quien in hallado[1].nombre


def test_un_record_con_cifra_se_puede_buscar():
    assert _con_record("Récord de viajeros en 2024, con 90 millones", RECORD)
    assert not _con_record("El paro lleva 5 meses en su nivel más bajo", RECORD)
    assert not _con_record("Nunca hubo tantos viajeros: 90 millones", RECORD)


def test_los_productos_mas_citados_tienen_dato_mensual():
    assert [s.codigo for s in principales("El pan ha subido un 20 % desde 2019")] == ["IPC291595"]
    assert not principales("El panorama ha mejorado")


def test_el_anio_no_es_el_principio_de_un_cambio():
    frase = "El paro de mayo de 2024 baja al 11,2 %, pero el empleo crece un 2 %"
    partes = ["El paro de mayo de 2024 baja al 11,2 %", "El empleo crece un 2 %"]
    assert fiables(frase, partes)
    assert not fiables("El paro baja del 15 % al 11 %", ["El paro baja del 15 %", "al 11 %"])


def test_no_llama_falso_lo_que_se_cumplia_hace_un_mes():
    filas = [(2018, m, 100) for m in range(1, 13)]
    filas += [(2026, m, 140) for m in range(1, 11)] + [(2026, 11, 150)]
    r = juzgar("La fruta ha subido un 40 % desde 2018", filas)
    assert r.se_cumple is None and r.hace_poco == "2026-M10"
    assert "octubre de 2026 sí se cumplía" in redactar.de_serie(r)
    assert juzgar("La fruta ha subido un 70 % desde 2018", filas).se_cumple is False


@pytest.mark.parametrize(
    ("frase", "nombre", "otro"),
    [
        ("Los pisos turísticos son un 1 %", "Almería. Viviendas turísticas.", True),
        ("Los pisos turísticos son un 1 %", "Total Nacional. Viviendas turísticas.", False),
        ("Los catalanes ganan 30.000 euros", "Cataluña. Salario medio.", False),
        ("El paro vasco baja al 7 %", "País Vasco. Tasa de paro.", False),
        ("El paro en Euskadi baja al 7 %", "Navarra. Tasa de paro.", True),
    ],
)
def test_no_ofrece_una_region_que_la_frase_no_nombra(frase, nombre, otro):
    assert es_de_otro_lugar(frase, serie("EPA", "Porcentaje", nombre)) is otro


def test_repite_la_peticion_si_el_ine_falla_un_momento(monkeypatch):
    monkeypatch.setattr(series, "ESPERA", 0)
    veces = []

    def responde(peticion):
        veces.append(peticion)
        if len(veces) == 1:
            raise httpx.ConnectTimeout("lento")
        return httpx.Response(200, json={"Data": []})

    ine = INE(httpx.Client(transport=httpx.MockTransport(responde)))
    assert ine.pedir("DATOS_SERIE/X") == {"Data": []} and len(veces) == 2


def test_las_legumbres_son_dos_series():
    nombres = [s.nombre for s in principales("Las legumbres han subido un 90 % desde 2018")]
    assert len(nombres) == 2
