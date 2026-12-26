"""Cambios entre dos fechas: «un 43 % desde 2018»."""

from decimal import Decimal

import pytest

from comprobador import redactar, series
from comprobador.buscar import Tabla
from comprobador.nombres import describir
from comprobador.principales import principales
from comprobador.series import INE, Serie, comparar, leer_cifra


@pytest.fixture(autouse=True)
def hoy(monkeypatch):
    class Hoy(series.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 23)

    monkeypatch.setattr(series, "date", Hoy)


@pytest.mark.parametrize(
    "frase, esperado",
    [
        ("Los alimentos han subido un 43 % desde 2018", (2018, None, None, "igual")),
        ("El salario subió un 25 % entre 2018 y 2024", (2018, 2024, None, "igual")),
        ("La luz subió un 13 % de 2018 a 2025", (2018, 2025, None, "igual")),
        ("Hay un 15 % más de ocupados que en 2018", (2018, None, None, "igual")),
        ("El paro bajó más de un 20 % respecto a 2018", (2018, None, None, "mas")),
        ("Desde marzo de 2020 los precios subieron un 24 %", (2020, None, None, "igual")),
        ("La vivienda subió un 50 % en los últimos ocho años", (None, None, 8, "igual")),
        ("La vivienda subió un 50 % en 8 años", (None, None, 8, "igual")),
        ("El alquiler subió un 20 % en la última década", (None, None, 10, "igual")),
    ],
)
def test_lee_las_dos_fechas(frase, esperado):
    d = leer_cifra(frase)
    assert (d.desde, d.anio, d.hace, d.operador) == esperado
    assert d.acumula and not d.quiere_variacion


@pytest.mark.parametrize(
    "frase",
    [
        "La vivienda sube un 12 %, su mayor subida desde 2007",
        "La tasa de paro es del 10 %, la más baja desde 2008",
        "La inflación sube un 3 % anual desde 2018",
        "Los precios han subido un 22 % desde que gobierna Sánchez",
    ],
)
def test_no_confunde_un_record_o_una_media_con_lo_acumulado(frase):
    assert leer_cifra(frase) is None


def test_un_anio_suelto_se_lee_como_antes():
    d = leer_cifra("El salario medio fue de 28.050 euros en 2023")
    assert d.anio == 2023 and not d.acumula


class Fuente(INE):
    def __init__(self, filas):
        self.filas = [
            {"Anyo": a, "FK_Periodo": p, "Valor": v, "Fecha": a * 100 + p} for a, p, v in filas
        ]

    def pedir(self, ruta):
        return {"Data": self.filas}


def serie(operacion="IPC", unidad="Índice", nombre="Nacional. Alimentos. Índice."):
    t = Tabla(operacion=operacion, nombre_operacion="Precios", tabla="Tabla", ids=[1])
    return Serie(codigo="S1", nombre=nombre, tabla=t, unidad=unidad)


def juzgar(frase, filas, s=None):
    return comparar(frase, leer_cifra(frase), s or serie(), Fuente(filas))


# Los precios pasan de 100 a 111 durante 2018 y acaban en 150.
PRECIOS = [(2018, m, 99 + m) for m in range(1, 13)] + [(2026, m, 139 + m) for m in range(1, 12)]


@pytest.mark.parametrize(
    "frase, ok",
    [
        ("Los alimentos han subido un 43 % desde 2018", True),
        ("Los alimentos han subido un 55 % desde 2018", False),
        ("Los alimentos han subido un 30 % desde 2018", False),
        ("Los alimentos han subido más de un 40 % desde 2018", True),
        ("Los alimentos han bajado un 43 % desde 2018", False),
        ("Los alimentos han subido un 43 % en los últimos ocho años", True),
    ],
)
def test_en_precios_vale_cualquier_mes_del_anio_de_partida(frase, ok):
    r = juzgar(frase, PRECIOS)
    assert r.se_cumple is ok
    assert round(r.cambio.alto, 1) == 50 and round(r.cambio.bajo, 1) == Decimal("35.1")


def test_en_empleo_compara_el_mismo_trimestre_y_no_mezcla_la_temporada():
    empleo = serie("EPA", "Personas", "Ocupados.")
    filas = [(2018, 19, 100), (2018, 20, 100), (2018, 21, 200), (2018, 22, 100)]
    filas += [(2025, p, 150) for p in range(19, 23)] + [(2026, 19, 110)]
    r = juzgar("El empleo ha subido un 10 % desde 2018", filas, empleo)
    assert r.se_cumple and r.cambio.inicio == "2018-T1" and r.cambio.fin == "2026-T1"
    assert (round(r.cambio.bajo), round(r.cambio.alto)) == (10, 20)


def test_lo_que_se_suma_va_por_anios_completos():
    turistas = serie("FR", "Personas", "Turistas.")
    filas = [(2018, m, 10) for m in range(1, 13)] + [(2025, m, 12) for m in range(1, 13)]
    r = juzgar("Los turistas han subido un 20 % desde 2018", [*filas, (2026, 1, 90)], turistas)
    assert r.se_cumple and r.cambio.fin == "2025" and r.cambio.bajo == r.cambio.alto


@pytest.mark.parametrize("caida, ok", [("más de un 20", True), ("menos de un 20", False)])
def test_una_caida_se_compara_por_su_tamano(caida, ok):
    filas = [(2018, 28, 100), (2025, 28, 70)]
    r = juzgar(f"El paro ha bajado {caida} % desde 2018", filas, serie("EPA", "Personas", "P."))
    assert r.se_cumple is ok


def test_sin_dato_en_el_anio_de_partida_no_hay_veredicto():
    r = juzgar("Los alimentos han subido un 43 % desde 2010", PRECIOS)
    assert r.se_cumple is None and "dos fechas" in r.motivo


def test_la_respuesta_ensena_el_intervalo_y_el_boton_no_da_la_cifra():
    r = juzgar("Los alimentos han subido un 43 % desde 2018", PRECIOS)
    texto = redactar.de_serie(r)
    assert "entre 2018 y noviembre de 2026" in texto and "entre un 35,14 % y un 50 %" in texto
    boton = describir(r.serie, r.dato, r.cambio)
    assert "De 2018 a 2026" in boton and "%" not in boton


@pytest.mark.parametrize(
    "frase, codigos",
    [
        ("Los alimentos han subido un 43 % desde 2018", ["IPC290811"]),
        ("Los precios han subido un 25 % desde 2018", ["IPC290751"]),
        ("El precio de la vivienda ha subido un 70 % desde 2018", ["IPV1209"]),
        ("El precio de la luz ha subido un 13 % desde 2018", ["IPC291483"]),
        ("El alquiler de vivienda ha subido un 45 % desde 2018", []),
        ("Los precios de los hoteles han subido un 45 % desde 2018", []),
    ],
)
def test_las_series_mas_citadas(frase, codigos):
    assert [s.codigo for s in principales(frase)] == codigos


def test_no_juzga_una_ciudad_con_el_dato_de_toda_espana():
    r = juzgar("La comida en Barcelona ha subido un 43 % desde 2018", PRECIOS)
    assert r.se_cumple is None and "lugar" in r.motivo
    vasca = serie(nombre="País Vasco. Alimentos. Índice.")
    assert juzgar("La comida en Euskadi ha subido un 43 % desde 2018", PRECIOS, vasca).se_cumple
