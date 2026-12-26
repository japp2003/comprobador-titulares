"""Juzgar con los datos que había publicados cuando se dijo la frase. Frases y datos inventados."""

from datetime import date, datetime

import pytest
from test_fechas import serie

from comprobador.chat import Respuesta, con_fecha
from comprobador.eurostat import DatoNoDisponible, Instantanea
from comprobador.fechas import INEEnFecha, datos_en_fecha, valida
from comprobador.modelos import Indicador, Punto
from comprobador.series import INE, _meses_hasta, comparar, leer_cifra

OCUPADOS = serie("EPA", "Personas", "Ocupados. Total Nacional.")
PRECIOS = serie("IPC", "Índice", "Nacional. Alimentos. Índice.")
FRASE = "Hay 21 millones de ocupados"


def ms(dia: str) -> int:
    """A las nueve en Madrid, en milisegundos: así lo da el INE."""
    return int(datetime.fromisoformat(f"{dia}T09:00+01:00").timestamp() * 1000)


class Falso(INE):
    """Un INE con su calendario: [(año, periodo, día, nombre)]."""

    def __init__(self, filas, calendario, nombre="Ocupados", escala="1000"):
        self.filas, self.calendario = filas, calendario
        self.ficha = {
            "Nombre": nombre,
            "Escala": {"Factor": escala},
            "Unidad": {"Nombre": "Personas" if escala != "1" else "Índice"},
            "Periodicidad": {"Id": 3},
            "Publicacion": {"Id": 7},
        }

    def pedir(self, ruta):
        if ruta.startswith("SERIE/"):
            return self.ficha
        if ruta.startswith("PUBLICACIONFECHA"):
            sin_dia = {"Anyo": 2027, "FK_Periodo": 28, "Nombre": "EPA", "LiteralFecha": "Mayo"}
            return [sin_dia] + [
                {"Anyo": a, "FK_Periodo": p, "Fecha": ms(dia), "Nombre": nombre}
                for a, p, dia, nombre in self.calendario
            ]
        return {
            "Data": [
                {"Anyo": a, "FK_Periodo": p, "Valor": v, "Fecha": a * 100 + p}
                for a, p, v in self.filas
            ]
        }


EPA = Falso(
    [(2025, 20, 20_000), (2025, 21, 21_000), (2025, 22, 25_000)],
    [
        (2025, 20, "2025-07-24", "EPA"),
        (2025, 21, "2025-10-24", "EPA"),
        (2025, 22, "2026-01-27", "EPA"),
        # El INE volvió a publicar un trimestre viejo: no cambia nada.
        (2025, 20, "2026-07-07", "EPA"),
    ],
)


@pytest.mark.parametrize(
    ("dia", "periodo", "ok"),
    [
        (date(2025, 10, 23), "2025-T2", False),
        (date(2025, 10, 24), "2025-T3", True),
        (date(2026, 1, 26), "2025-T3", True),
        (date(2026, 1, 27), "2025-T4", False),
        (date(2026, 8, 1), "2025-T4", False),
    ],
)
def test_usa_lo_publicado_ese_dia(dia, periodo, ok):
    r = comparar(FRASE, leer_cifra(FRASE), OCUPADOS, INEEnFecha(EPA, dia))
    assert (r.dato.periodo, r.se_cumple) == (periodo, ok)


def test_sin_calendario_de_entonces_no_juzga():
    r = comparar(FRASE, leer_cifra(FRASE), OCUPADOS, INEEnFecha(EPA, date(2024, 1, 1)))
    assert r.se_cumple is None and r.dato is None


def test_el_adelanto_del_ipc_solo_trae_el_indice_general():
    calendario = [
        (2025, 7, "2025-08-13", "IPC. Julio"),
        (2025, 8, "2025-08-29", "IPC. Avance. Agosto"),
    ]
    dia = date(2025, 9, 1)
    general = Falso([], calendario, "Nacional. Índice general. Índice.")
    assert INEEnFecha(general, dia).publicado_hasta("IPC1") == (2025, 8)
    alimentos = Falso([], calendario, "Nacional. Alimentos. Índice.")
    assert INEEnFecha(alimentos, dia).publicado_hasta("IPC2") == (2025, 7)


def test_en_enero_el_ultimo_ipc_es_de_diciembre_y_esta_al_dia():
    filas = [(a, m, 100 if a == 2020 else 150) for a in (2020, 2025) for m in range(1, 13)]
    ine = Falso(filas, [(2025, 12, "2026-01-15", "IPC")], "Alimentos", "1")
    frase = "Los alimentos han subido un 80 % desde 2020"
    r = comparar(frase, leer_cifra(frase), PRECIOS, INEEnFecha(ine, date(2026, 1, 20)))
    assert r.se_cumple is False and not r.incompleto
    assert _meses_hasta("2025", date(2026, 12, 26)) == 12
    assert _meses_hasta("2025-T3", date(2025, 12, 1)) == 3


def test_las_series_guardadas_tambien_se_cortan():
    def guardada(geo, **valores):
        return {"indicador": "paro", "geo": geo, "valores": valores}

    datos = Instantanea(
        [
            guardada("ES", **{"2025-T3": "10", "2025-T4": "9", "2024": "11", "2025": "10"}),
            guardada("DE", **{"2024": "3", "2025": "4"}),
        ]
    )
    cortados = datos_en_fecha(datos, INEEnFecha(EPA, date(2026, 1, 10)))
    assert cortados.ultimo(Indicador.PARO, "ES").fecha == "2025-T3"
    assert cortados.ultimo(Indicador.PARO, "DE").fecha == "2024"
    with pytest.raises(DatoNoDisponible):
        cortados.dato(Indicador.PARO, Punto(geo="ES", anio=2025))
    assert datos.ultimo(Indicador.PARO, "ES").fecha == "2025-T4"  # la original no cambia


def test_la_fecha_tiene_que_poder_ser():
    assert valida(None) is None and valida(date.today()) is None
    assert valida(date(2024, 5, 1)) == date(2024, 5, 1)
    for mala in (date(2005, 1, 1), date(2999, 1, 1)):
        with pytest.raises(ValueError):
            valida(mala)


def test_avisa_de_que_datos_usa_solo_si_ensena_alguno():
    con_dato = Respuesta(tipo="veredicto", texto="...", cuenta="a = b")
    (aviso,) = con_fecha(con_dato, date(2026, 1, 11)).supuestos
    assert "11 de enero de 2026" in aviso and "corregida" in aviso
    assert not con_fecha(con_dato, None).supuestos
    assert not con_fecha(Respuesta(tipo="pregunta", texto="¿?"), date(2026, 1, 11)).supuestos
