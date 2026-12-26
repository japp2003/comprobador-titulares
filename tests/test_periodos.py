"""Meses y trimestres: «en mayo», «hasta mayo» y «en el tercer trimestre se crearon...»."""

import pytest
from test_cantidades import Fuente
from test_fechas import hoy, serie  # noqa: F401

from comprobador import redactar, series
from comprobador.agente import ANIO_DEL_PERIODO, completar
from comprobador.chat import Mensaje
from comprobador.extraer import _mide_otra_cosa
from comprobador.nombres import describir
from comprobador.principales import principales
from comprobador.series import (
    INE,
    _signo,
    como_cambio,
    comparar,
    es_de_otro_alojamiento,
    falta_anio,
    leer_cifra,
    no_es_el_cambio,
    sin_partida,
)

TRIMESTRES = [(a, 18 + t, 1000 * (a - 2020) + 10 * t) for a in (2024, 2025) for t in range(1, 5)]
MESES = [(a, m, 100 * m) for a in (2024, 2025) for m in range(1, 13)]
EMPLEO = serie("EPA", "Personas", "Ocupados. Total Nacional.")
HOTELES = serie("EOH", "Viajeros", "Viajeros. Total Nacional.")


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        (
            "En el primer trimestre de 2025 se perdieron 90.000 empleos",
            ("diferencia", "T1", "anterior"),
        ),
        ("En el segundo trimestre de 2025 hubo 21 millones de ocupados", ("variacion", "T2", None)),
        ("En agosto de 2025 hubo 14 millones de viajeros", ("variacion", "M08", None)),
        ("Hubo 90 millones de viajeros hasta octubre de 2025", ("suma", "M10", "hasta")),
        ("Los siete primeros meses de 2025 hubo 60 millones", ("suma", "M07", "hasta")),
        ("Entre enero y abril de 2025 hubo 30 millones", ("suma", "M04", "hasta")),
        ("En el primer semestre de 2025 hubo 50 millones", ("suma", "M06", "hasta")),
        (
            "En el cuarto trimestre de 2025 había 500.000 ocupados más que un año antes",
            ("diferencia", "T4", "anual"),
        ),
        ("Desde enero de 2019 se han creado 2 millones de empleos", ("diferencia", None, None)),
    ],
)
def test_lee_el_mes_o_el_trimestre(frase, esperado):
    d = leer_cifra(frase)
    assert (d.cuenta, d.periodo, d.tramo) == esperado


@pytest.mark.parametrize(
    "frase",
    [
        "Entre abril y junio de 2025 hubo 40 millones de viajeros",
        "En el segundo semestre de 2025 hubo 60 millones de viajeros",
        "Las ventas bajaron un 2 % en mayo de 2025 respecto al mes anterior",
    ],
)
def test_se_calla_con_los_periodos_que_no_sabe_calcular(frase):
    assert leer_cifra(frase) is None


def probar(frase, filas, s):
    return comparar(frase, leer_cifra(frase), s, Fuente(filas))


@pytest.mark.parametrize(
    ("frase", "ok"),
    [
        ("En el tercer trimestre de 2025 había 5.030 ocupados", True),
        ("En el tercer trimestre de 2025 había 5.500 ocupados", False),
        ("En el tercer trimestre de 2025 se crearon 10 empleos", True),
        ("En el primer trimestre de 2025 se crearon 970 empleos", True),
        ("En el tercer trimestre de 2025 había 1.000 ocupados más que un año antes", True),
        ("Hasta septiembre de 2025 se crearon 990 empleos", True),
    ],
)
def test_compara_con_el_trimestre_que_toca(frase, ok):
    assert probar(frase, TRIMESTRES, EMPLEO).se_cumple is ok


@pytest.mark.parametrize(
    ("frase", "ok"),
    [
        ("En agosto de 2025 hubo 800 viajeros", True),
        ("En agosto de 2025 hubo 600 viajeros", False),
        ("Hasta abril de 2025 hubo 1.000 viajeros", True),
        ("En el segundo trimestre de 2025 hubo 1.500 viajeros", True),
    ],
)
def test_suma_meses_solo_cuando_la_frase_lo_dice(frase, ok):
    assert probar(frase, MESES, HOTELES).se_cumple is ok


def test_no_mezcla_un_mes_con_el_dato_de_todo_el_anio():
    r = probar("En agosto de 2025 hubo 800 viajeros", [(2025, 28, 7800)], HOTELES)
    assert r.se_cumple is None and r.dato is None


def test_los_textos_dicen_el_periodo():
    r = probar("En el tercer trimestre de 2025 se crearon 10 empleos", TRIMESTRES, EMPLEO)
    texto = describir(r.serie, r.dato, r.cambio, r.dicho)
    assert "Del segundo trimestre de 2025 al tercer trimestre de 2025" in texto
    assert "el segundo trimestre de 2025" in redactar.de_serie(r)
    r = probar("En agosto de 2025 hubo 800 viajeros", MESES, HOTELES)
    assert "Dato de agosto de 2025" in describir(r.serie, r.dato, r.cambio, r.dicho)


def test_sin_anio_se_pregunta_y_la_respuesta_se_une():
    frase = "En mayo hubo 9 millones de viajeros"
    assert falta_anio(leer_cifra(frase))
    juntos = completar(
        [
            Mensaje(de="usuario", texto=frase),
            Mensaje(de="chat", texto=ANIO_DEL_PERIODO),
            Mensaje(de="usuario", texto="2025"),
        ]
    )
    d = leer_cifra(juntos[0].texto)
    assert (d.periodo, d.anio) == ("M05", 2025)


def test_nuevos_ocupados_sin_fecha_se_pregunta():
    assert sin_partida("La hostelería suma 30.000 nuevos ocupados")


def test_calcula_la_variacion_si_el_ine_no_la_publica():
    frase = "Los viajeros suben un 20 % en junio de 2025"
    filas = [(2024, 6, 500), (2025, 5, 100), (2025, 6, 600)]
    dicho = como_cambio(leer_cifra(frase), frase)
    r = comparar(frase, dicho, HOTELES, Fuente(filas))
    assert r.se_cumple and "entre junio de 2024 y junio de 2025" in redactar.de_serie(r)
    anual = como_cambio(leer_cifra("Los viajeros suben un 20 % en 2025"), "")
    assert (anual.desde, anual.anio, anual.tramo) == (2024, 2025, None)
    assert como_cambio(leer_cifra("Los viajeros suben un 20 %"), "") is None


def test_encuentra_la_gemela_mensual_de_una_serie_anual(monkeypatch):
    monkeypatch.setattr(series, "_hermanas", lambda: {("EOH", 1): [1, 2]})
    listas = {
        "SERIES_TABLA/1": [{"COD": "ANUAL", "Nombre": "Viajeros. Total.", "FK_Periodicidad": 12}],
        "SERIES_TABLA/2": [
            {"COD": "OTRA", "Nombre": "Noches. Total.", "FK_Periodicidad": 1},
            {"COD": "MES", "Nombre": "Viajeros. Total. ", "FK_Periodicidad": 1},
        ],
    }
    ine = INE()
    ine.pedir = listas.get
    [s] = ine.gemelas(serie("EOH", "Viajeros", "Viajeros. Total."))
    assert s.codigo == "MES"


@pytest.mark.parametrize(
    ("frase", "inicio", "fin"),
    [
        ("La población creció en 10 personas en el tercer trimestre de 2024", "T3", "2024-T4"),
        ("La población creció en 970 personas en el cuarto trimestre de 2024", "T4", "2025-T1"),
        ("La población creció en 30 personas hasta septiembre de 2024", "T1", "2024-T4"),
    ],
)
def test_la_poblacion_se_cuenta_al_empezar_el_trimestre(frase, inicio, fin):
    r = probar(frase, TRIMESTRES, serie("ECP", "Personas", "Total Nacional. Población residente."))
    assert r.se_cumple and r.cambio.inicio == f"2024-{inicio}" and r.cambio.fin == fin


@pytest.mark.parametrize(
    ("nombre", "frase", "sobra"),
    [
        ("Hoteles. Coeficiente de variación.", "Las noches suben un 2 % en octubre", True),
        ("Ventas. Variación mensual.", "Las ventas suben un 2 % en octubre", True),
        ("Ventas. Variación mensual.", "Las ventas suben un 2 % respecto al mes anterior", False),
        ("Ventas. Variación anual.", "Las ventas suben un 2 % en octubre", False),
    ],
)
def test_aparta_el_error_de_la_encuesta_y_lo_que_varia_en_un_mes(nombre, frase, sobra):
    assert no_es_el_cambio(frase, serie("ICM", "Índice", nombre)) is sobra


def test_cuantos_hay_no_es_cuanto_ha_bajado():
    d = leer_cifra("El paro baja en el segundo trimestre de 2024, pero hay 3 millones de parados")
    assert (d.cuenta, d.tramo) == ("variacion", None)
    d = leer_cifra("En el segundo trimestre de 2024 hay 30.000 parados menos")
    assert d.cuenta == "diferencia"


@pytest.mark.parametrize(
    ("tema", "frase"),
    [
        ("vivienda", "los embargos de vivienda suben un 5 %"),
        ("inflacion", "los restaurantes suben sus precios un 5 %"),
    ],
)
def test_las_reglas_fijas_no_juzgan_otra_cosa(tema, frase):
    assert _mide_otra_cosa(tema, frase)


def test_la_subida_hasta_un_mes_solo_se_calcula_si_los_meses_se_suman():
    frase = "Los viajeros suben un 20 % hasta febrero de 2025"
    filas = [(2024, 1, 100), (2024, 2, 100), (2025, 1, 110), (2025, 2, 130)]
    r = comparar(frase, leer_cifra(frase), HOTELES, Fuente(filas))
    assert r.se_cumple
    assert "frente a los mismos meses del año anterior" in redactar.de_serie(r)
    precios = leer_cifra("Los precios han subido un 3 % hasta mayo de 2025")
    assert not series.misma_unidad(serie("IPC", "Índice", "Índice general."), precios)


def test_una_diferencia_pequena_puede_ser_una_revision():
    filas = [(2024, 6, 1000), (2025, 6, 1155)]
    for cifra, juzga in (("15,8", None), ("15,5", True), ("17", False)):
        frase = f"Los viajeros suben un {cifra} % en junio de 2025"
        r = comparar(frase, como_cambio(leer_cifra(frase), frase), HOTELES, Fuente(filas))
        assert r.se_cumple is juzga
        assert r.revisado is (juzga is None)
        assert ("revisa" in redactar.de_serie(r)) is r.revisado


@pytest.mark.parametrize(
    ("frase", "codigos"),
    [
        ("Las ventas minoristas caen un 1 %", ["ICM3821"]),
        ("Los embargos de vivienda habitual suben", ["EH1296"]),
        ("Las ejecuciones hipotecarias suben", ["EH99", "EH219", "EH1296"]),
        ("Las ejecuciones hipotecarias sobre viviendas suben", ["EH219", "EH1296"]),
        ("El gasto de los turistas sube", ["FREG647"]),
        ("El gasto medio diario de los turistas sube", []),
        ("Las pernoctaciones en campings suben", []),
        ("Las pernoctaciones suben", ["EOT25"]),
        ("La creación de empresas cae", ["SM21483"]),
    ],
)
def test_series_mas_citadas(frase, codigos):
    assert [s.codigo for s in principales(frase)] == codigos


def test_un_trimestre_de_una_serie_mensual_compara_los_tres_meses():
    frase = "Los viajeros suben un 20 % en el primer trimestre de 2025"
    filas = [(2024, m, 100) for m in (1, 2, 3)] + [(2025, 1, 90), (2025, 2, 110), (2025, 3, 160)]
    r = comparar(frase, como_cambio(leer_cifra(frase), frase), HOTELES, Fuente(filas))
    assert r.se_cumple and r.cambio.inicio == "2025-M01"
    assert "desde enero de 2025 hasta marzo de 2025" in redactar.de_serie(r)


@pytest.mark.parametrize("cuando", ["el 3T de 2025", "el T3 de 2025", "el 3º trimestre de 2025"])
def test_el_numero_del_trimestre_no_es_una_cifra(cuando):
    d = leer_cifra(f"Los viajeros suben un 5 % en {cuando}")
    assert (d.texto, d.periodo, d.anio) == ("5", "T3", 2025)


@pytest.mark.parametrize(
    ("frase", "signo"),
    [
        ("Los viajeros suben un 5 % en junio tras cinco meses a la baja", 1),
        ("Los viajeros suben un 5 % pese a caer los precios", 1),
        ("Los viajeros vuelven a caer y se desploman un 5 % tras subir en mayo", -1),
        ("Los viajeros son un 5 % menos tras la subida de precios", -1),
        ("Se han perdido 500 empleos", -1),
    ],
)
def test_el_signo_es_el_del_verbo_de_la_cifra(frase, signo):
    assert _signo(frase) == signo


def test_no_mira_los_albergues_si_la_frase_habla_de_hoteles():
    albergues = serie("EOA", "Pernoctaciones", "Pernoctaciones.")
    assert es_de_otro_alojamiento("Las noches de hotel suben", albergues)
    assert not es_de_otro_alojamiento("Las noches en albergues suben", albergues)


@pytest.mark.parametrize("cuando", ["en Semana Santa", "en un solo mes"])
def test_no_inventa_el_periodo_si_el_ine_no_lo_publica(cuando):
    assert leer_cifra(f"Los viajeros suben un 5 % {cuando}") is None


def test_primera_vez_en_cinco_anios_no_es_un_plazo():
    d = leer_cifra("Las ventas caen un 0,2 % en julio y el empleo, por primera vez en casi 5 años")
    assert (d.hace, d.periodo, d.texto) == (None, "M07", "0,2")
