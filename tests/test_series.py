from decimal import Decimal

import pytest

from comprobador import series
from comprobador.buscar import PorPalabras, Tabla
from comprobador.series import (
    INE,
    Serie,
    buscar_tablas,
    candidatas,
    comparar,
    leer_cifra,
    leer_dato,
    margen,
    ocultar_cifra,
)

TURISTAS = Tabla(operacion="FR", nombre_operacion="Fronteras", tabla="Turistas llegados", ids=[1])


class Falso(INE):
    """API del INE con respuestas fijas."""

    def __init__(self, series, valores, unidad="Personas", factor="1E0", periodicidad=1):
        self.respuestas = {
            "SERIES_TABLA/1": [{"COD": c, "Nombre": n} for c, n in series.items()],
        }
        for c in series:
            self.respuestas[f"SERIE/{c}?det=1"] = {
                "Unidad": {"Nombre": unidad},
                "Escala": {"Factor": factor},
                "Periodicidad": {"Id": periodicidad},
            }
            self.respuestas[f"DATOS_SERIE/{c}?nult=80"] = {
                "Data": [
                    {"Anyo": a, "FK_Periodo": p, "Valor": v, "Fecha": a * 100 + p}
                    for a, p, v in valores
                ]
            }

    def pedir(self, ruta):
        return self.respuestas[ruta]


def mensual(valor, meses=12):
    return [(2025, m, valor) for m in range(1, meses + 1)]


def juzgar(frase, ine):
    dicho = leer_cifra(frase)
    tablas = buscar_tablas(frase, PorPalabras([TURISTAS]))
    return comparar(frase, dicho, candidatas(frase, dicho, tablas, ine)[0], ine)


@pytest.mark.parametrize(
    ("frase", "valor", "unidad", "operador", "anio"),
    [
        ("Vinieron 96,8 millones de turistas en 2025", "96800000", "recuento", "igual", 2025),
        ("Gastaron 134.743 millones de euros", "134743000000", "euros", "igual", None),
        ("El paro de los menores de 25 años es del 23,3 %", "23.3", "porcentaje", "igual", None),
        ("Hay más de 3 millones de parados", "3000000", "recuento", "mas", None),
        ("La esperanza de vida es de 84 años", "84", "años", "igual", None),
    ],
)
def test_leer_cifra(frase, valor, unidad, operador, anio):
    d = leer_cifra(frase)
    assert (d.valor, d.unidad, d.operador, d.anio) == (Decimal(valor), unidad, operador, anio)


@pytest.mark.parametrize("frase", ["Subió del 3 % al 5 %", "Hay más turistas que nunca"])
def test_leer_cifra_no_adivina(frase):
    assert leer_cifra(frase) is None


def test_la_cifra_no_llega_al_modelo():
    a = ocultar_cifra("En 2025 se vendieron 711.000 viviendas")
    assert a == ocultar_cifra("En 2025 se vendieron 450.000 viviendas") and "2025" in a
    assert "25 años" in ocultar_cifra("El paro de los menores de 25 años es del 23 %")


def test_suma_los_meses_de_un_flujo():
    ine = Falso({"A": "Total. Turista. Dato base."}, mensual(8_000_000))
    assert juzgar("En 2025 llegaron 96 millones de turistas", ine).se_cumple is True
    assert juzgar("En 2025 llegaron 70 millones de turistas", ine).se_cumple is False


def test_no_suma_un_anio_incompleto():
    ine = Falso({"A": "Total. Turista. Dato base."}, mensual(8_000_000, meses=10))
    assert juzgar("En 2025 llegaron 80 millones de turistas", ine).se_cumple is None


def test_sin_anio_no_usa_un_mes_como_si_fuera_el_total():
    ine = Falso({"A": "Total. Turista. Dato base."}, mensual(8_000_000))
    assert juzgar("Llegan 8 millones de turistas", ine).se_cumple is None


def test_promedia_la_epa_y_aplica_la_escala():
    ine = Falso({"A": "x"}, [(2025, p, 2600) for p in range(19, 23)], "Personas", "1E3", 3)
    serie = Serie(codigo="A", nombre="x", tabla=TURISTAS.model_copy(update={"operacion": "EPA"}))
    assert leer_dato(serie, 2025, ine).valor == 2_600_000


@pytest.mark.parametrize(
    ("frase", "unidad"),
    [
        ("El 96 % de los turistas en 2025", "Personas"),
        ("En 2025 llegaron 5.000 turistas", "Personas"),
    ],
)
def test_otra_unidad_u_otra_magnitud_no_se_juzga(frase, unidad):
    ine = Falso({"A": "Total. Turista. Dato base."}, mensual(8_000_000), unidad)
    assert juzgar(frase, ine).se_cumple is None


def test_candidatas_prefiere_el_total_y_ve_las_edades():
    nombres = {
        "A": "Esperanza de vida. 10 años. Total.",
        "B": "Esperanza de vida. Al nacer. Total.",
        "C": "Esperanza de vida. Total. Total.",
    }
    frase = "La esperanza de vida es de 84 años"
    orden = candidatas(frase, leer_cifra(frase), [TURISTAS], Falso(nombres, []))
    assert orden[0].codigo == "C"


def test_si_la_version_nueva_de_la_tabla_esta_vacia_usa_la_anterior():
    ine = Falso({"A": "Total. Turista."}, mensual(1))
    ine.respuestas["SERIES_TABLA/2"] = []
    assert [s.codigo for s in ine.series(TURISTAS.model_copy(update={"ids": [1, 2]}))] == ["A"]


def dos_versiones(datos_a, datos_b):
    ine = Falso({"A": "Turista.", "B": "Turista."}, [])
    for c, datos in (("A", datos_a), ("B", datos_b)):
        ine.respuestas[f"DATOS_SERIE/{c}?nult=80"]["Data"] = [
            {"Anyo": 2025, "FK_Periodo": 28, "Valor": v, "Fecha": 1} for v in datos
        ]
    a, b = (Serie(codigo=c, nombre="Turista.", tabla=TURISTAS) for c in "AB")
    frase = "En 2025 llegaron 70 millones de turistas"
    return comparar(frase, leer_cifra(frase), a.model_copy(update={"otras": [b]}), ine)


def test_con_un_dato_valido_no_prueba_otras_versiones():
    r = dos_versiones([96_000_000], [70_000_000])
    assert r.se_cumple is False and r.serie.codigo == "A"


def test_si_falta_el_dato_usa_otra_version():
    r = dos_versiones([], [70_000_000])
    assert r.se_cumple is True and r.serie.codigo == "B"


def test_margen():
    assert margen(leer_cifra("El 19,5 % es pobre")) == Decimal("0.05")
    assert margen(leer_cifra("Hay 711.000 casas")) == Decimal("14220")


@pytest.mark.parametrize("anio, ok", [(2022, None), (2024, False)])
def test_no_juzga_el_presente_con_una_serie_que_ya_no_se_actualiza(anio, ok, monkeypatch):
    class Hoy(series.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 23)

    monkeypatch.setattr(series, "date", Hoy)
    tabla = Tabla(operacion="EAES", nombre_operacion="Op", tabla="Salarios", ids=[1])
    serie = Serie(codigo="S1", nombre="Salario medio bruto.", tabla=tabla)
    dato = {"Anyo": anio, "FK_Periodo": 28, "Valor": 26000, "Fecha": 1}

    class Fuente(INE):
        def __init__(self):
            pass

        def pedir(self, ruta):
            return {"Unidad": {"Nombre": "Euros"}} if "SERIE/S1?det" in ruta else {"Data": [dato]}

    frase = "El salario medio en España está en 30.000 euros"
    r = comparar(frase, leer_cifra(frase), serie, Fuente())
    assert r.se_cumple is ok
    # Si la frase dice el año, un dato antiguo es justo el que hace falta.
    con_anio = f"El salario medio fue de 30.000 euros en {anio}"
    assert comparar(con_anio, leer_cifra(con_anio), serie, Fuente()).se_cumple is False
