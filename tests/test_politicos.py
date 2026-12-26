"""Lo que falló en la medida con frases de políticos. Aquí las frases y los datos son inventados."""

import re

import pytest
from test_cantidades import Fuente
from test_fechas import hoy, serie  # noqa: F401

from comprobador.agente import DESDE_CUANDO, SIN_SUJETO, completar
from comprobador.chat import Mensaje
from comprobador.principales import principales, sueltas
from comprobador.redactar import de_serie
from comprobador.series import cifras, comparar, leer_cifra, sin_partida

TASA = serie("EPA", "Porcentaje", "Tasa de paro de la población. Total Nacional.")
OCUPADOS = serie("EPA", "Personas", "Ocupados. Total Nacional.")


def trimestres(valores: dict[int, list[float]]):
    return [(a, 19 + i, v) for a, suyos in valores.items() for i, v in enumerate(suyos)]


@pytest.mark.parametrize(
    "frase",
    [
        "El empleo ha crecido en 300.000 personas en los últimos 12 meses",
        "Hay 300.000 personas más trabajando que hace un año",
        "Cada doce meses hay 300.000 nuevos ocupados",
    ],
)
def test_doce_meses_son_un_anio(frase):
    d = leer_cifra(frase)
    assert (d.cuenta, d.hace, int(d.valor)) == ("diferencia", 1, 300_000)


def test_una_franja_de_edad_no_es_una_cifra():
    assert len(cifras("hay 900000 jóvenes de 16 a 29 años en paro")) == 1


def test_puntos_es_la_diferencia_de_una_tasa():
    d = leer_cifra("El paro ha bajado 4 puntos desde 2019")
    assert (d.unidad, d.cuenta, d.desde) == ("porcentaje", "diferencia", 2019)
    assert leer_cifra("La deuda ha bajado 4 puntos de PIB desde 2019").unidad == "recuento"
    datos = trimestres({2019: [14, 14, 14, 14], 2025: [10, 10, 10, 10]})
    r = comparar("El paro ha bajado 4 puntos desde 2019", d, TASA, Fuente(datos))
    assert r.se_cumple and "4 puntos" in de_serie(r)


@pytest.mark.parametrize(
    "frase",
    ["El paro aumenta en 70.000 personas", "El paro ha bajado 4 puntos"],
)
def test_sin_fecha_pregunta_desde_cuando(frase):
    assert leer_cifra(frase) is None and sin_partida(frase)
    dichos = [("usuario", frase), ("chat", DESDE_CUANDO), ("usuario", "en el último año")]
    (unida,) = completar([Mensaje(de=de, texto=t) for de, t in dichos])
    assert leer_cifra(unida.texto).hace == 1


def test_una_tasa_en_porcentaje_solo_si_no_pueden_ser_puntos():
    datos = trimestres({2019: [20, 20, 20, 20], 2025: [10, 10, 10, 10]})
    ine = Fuente(datos)
    frase = "La tasa de paro se ha reducido un 50 % desde 2019"
    assert comparar(frase, leer_cifra(frase), TASA, ine).se_cumple
    datos = trimestres({2019: [60, 60, 60, 60], 2025: [30, 30, 30, 30]})
    assert comparar(frase, leer_cifra(frase), TASA, Fuente(datos)).se_cumple is None


def test_si_depende_del_trimestre_de_partida_no_juzga():
    # Del mismo trimestre salen 2 millones; desde el último de 2021, 2,6.
    datos = trimestres({2021: [19000] * 3 + [19400], 2022: [20000] * 4, 2025: [22000] * 4})
    ine = Fuente(datos, "1000")
    frase = "Desde 2022 se han creado 2,6 millones de empleos"
    r = comparar(frase, leer_cifra(frase), OCUPADOS, ine)
    assert r.se_cumple is None and r.dudoso == ["2021-T4", "2025-T4"]
    assert (
        "desde el cuarto trimestre de 2021 hasta el cuarto trimestre de 2025 sí se cumpliría"
        in de_serie(r)
    )
    frase = "Desde 2022 se han creado 5 millones de empleos"
    assert comparar(frase, leer_cifra(frase), OCUPADOS, ine).se_cumple is False


def test_series_a_mano_del_paro_juvenil_y_los_activos():
    codigos = lambda f: [s.codigo for s in principales(f)]  # noqa: E731
    assert codigos("El paro juvenil ha bajado 9 puntos desde 2019") == ["EPA452436"]
    assert "EPA452434" in codigos("La tasa de paro ha bajado 3 puntos desde 2019")
    frase = "España tiene 24 millones de personas activas"
    assert [s.codigo for s in sueltas(frase, leer_cifra(frase))] == ["EPA388851"]


def test_mas_de_no_se_da_por_bueno_si_sobra_la_mitad():
    datos = trimestres({2025: [40_000] * 4})
    frase = "España tiene más de 25 millones de trabajadores"
    r = comparar(frase, leer_cifra(frase), OCUPADOS, Fuente(datos, "1000"))
    assert r.se_cumple is None and r.otra_magnitud


def test_reconoce_la_parte_que_no_se_entiende_sola():
    assert re.match(SIN_SUJETO, "De las que 50.000 son mujeres", re.I)
    assert re.match(SIN_SUJETO, "De ellos, 50.000 son mujeres", re.I)
    assert not re.match(SIN_SUJETO, "Los parados son 50.000", re.I)
    assert not re.match(SIN_SUJETO, "De los hogares, 50.000 están vacíos", re.I)
