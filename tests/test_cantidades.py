"""Sumas y diferencias entre dos fechas: «han llegado seis millones desde 2018»."""

import pytest
from test_fechas import Fuente as Base
from test_fechas import hoy, serie  # noqa: F401

from comprobador import redactar
from comprobador.principales import principales
from comprobador.series import comparar, leer_cifra, sin_partida


class Fuente(Base):
    """Con escala y con una serie anterior."""

    def __init__(self, filas, escala="1", antes=()):
        super().__init__(filas)
        self.escala, self.antes = escala, Base(antes).filas

    def pedir(self, ruta):
        if ruta.startswith("SERIE/"):
            return {"Escala": {"Factor": self.escala}}
        return {"Data": self.antes if "VIEJA" in ruta else self.filas}


@pytest.mark.parametrize(
    ("frase", "esperado"),
    [
        ("Desde 2018 han llegado 6 millones de personas", ("suma", 2018, None, None)),
        ("Han entrado seis millones en menos de cinco años", ("suma", None, 5, None)),
        ("Se han creado 3 millones de empleos desde 2021", ("diferencia", 2021, None, None)),
        ("Hay 3 millones más de ocupados que en 2018", ("diferencia", 2018, None, None)),
        ("Hay 400.000 parados menos que en 2018", ("diferencia", 2018, None, None)),
        ("Medio millón de empleos creados en el último año", ("diferencia", None, 1, None)),
        ("En 2025 se crearon 600.000 empleos", ("diferencia", 2024, None, 2025)),
        ("El salario ha subido 3.000 euros desde 2018", ("diferencia", 2018, None, None)),
    ],
)
def test_distingue_sumar_de_restar(frase, esperado):
    d = leer_cifra(frase)
    assert (d.cuenta, d.desde, d.hace, d.anio) == esperado


@pytest.mark.parametrize(
    "frase",
    [
        "Los ocupados han subido a 22 millones desde 2018",  # un nivel
        "Han llegado un millón de personas al año desde 2018",  # una media
    ],
)
def test_un_nivel_o_una_media_no_son_un_cambio(frase):
    assert leer_cifra(frase) is None


def test_sin_fecha_pregunta_desde_cuando():
    assert sin_partida("Desde que gobierna Sánchez han entrado ocho millones de extranjeros")
    assert sin_partida("Hemos generado tres millones de puestos de trabajo")
    assert not sin_partida("Hemos creado medio millón de empleos en el último año")
    assert not sin_partida("Han entrado ocho millones de extranjeros")


LLEGADAS = [
    (2021, 28, 1000),
    (2022, 28, 1000),
    (2023, 28, 1000),
    (2024, 28, 1000),
    (2025, 28, 1000),
]


def llegadas(frase, antes=()):
    s = serie("EMCR", "Migraciones", "Inmigraciones.").model_copy(update={"anterior": "VIEJA"})
    return comparar(frase, leer_cifra(frase), s, Fuente(LLEGADAS, antes=antes))


@pytest.mark.parametrize(
    ("frase", "ok"),
    [
        ("Desde 2021 han llegado 5.000 personas", True),
        ("Desde 2021 han llegado 4.000 personas", True),  # sin contar 2021
        ("Desde 2021 han llegado 2.500 personas", False),
        ("Desde 2021 han llegado más de 8.000 personas", False),
        ("Han llegado 3.000 personas en los últimos tres años", True),
        ("Han llegado 4.000 personas en los últimos tres años", None),  # falta 2026
        ("Han llegado 4.000 personas entre 2022 y 2024", False),
        ("Desde 2018 han llegado 8.000 personas", None),  # no hay datos de 2018
    ],
)
def test_suma_los_anios(frase, ok):
    assert llegadas(frase).se_cumple is ok


def test_encadena_la_estadistica_anterior_y_lo_dice():
    antes = [(a, s, 500) for a in (2018, 2019, 2020, 2021) for s in (26, 27)]
    r = llegadas("Desde 2018 han llegado 8.000 personas", antes)
    assert r.se_cumple and r.cambio.alto == 8000 and r.cambio.bajo == 7000
    assert "Hasta 2020 uso la estadística anterior" in redactar.de_serie(r)


def test_no_suma_lo_que_es_una_foto():
    frase = "Desde 2021 ha habido 5.000 ocupados"
    r = comparar(frase, leer_cifra(frase), serie("EPA", "Personas", "Ocupados."), Fuente(LLEGADAS))
    assert r.se_cumple is None


@pytest.mark.parametrize(
    ("frase", "ok"),
    [
        ("Se han creado 200.000 empleos desde 2018", True),
        ("Se han destruido 200.000 empleos desde 2018", False),
        ("Se han creado más de 300.000 empleos desde 2018", False),
        ("Se han creado 50.000 empleos en el último año", True),
    ],
)
def test_resta_y_aplica_la_escala(frase, ok):
    empleo = serie("EPA", "Personas", "Ocupados.")
    filas = [(2018, p, 1000) for p in range(19, 23)] + [(2025, p, 1150) for p in range(19, 23)]
    r = comparar(frase, leer_cifra(frase), empleo, Fuente([*filas, (2026, 19, 1200)], "1000"))
    assert r.se_cumple is ok


def test_las_llegadas_ofrecen_tambien_el_saldo_pero_no_los_turistas():
    dos = principales("Han entrado X millones de extranjeros desde 2018")
    assert [s.nombre for s in dos] == [
        "Inmigraciones procedentes del extranjero.",
        "Saldo migratorio con el extranjero.",
    ]
    turistas = principales("Han llegado X millones de turistas extranjeros desde 2018")
    assert [s.codigo for s in turistas] == ["FREG651"]
