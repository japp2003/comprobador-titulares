from pathlib import Path

import httpx
import pytest

from comprobador import ine
from comprobador.chat import juzgar
from comprobador.eurostat import Instantanea
from comprobador.extraer import Ficha, buscar_periodos, quitar_inventos
from comprobador.modelos import Indicador, Punto

DATOS = Path(__file__).parents[1] / "datos"


@pytest.fixture(scope="module")
def datos():
    return Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")


def leida(**k):
    base = dict.fromkeys(Ficha.model_fields)
    base |= {"indicador": "paro", "forma": "nivel", "precision": "exacta", "pais": "ES"}
    return Ficha(**(base | {"anio": 2025} | k))


def test_leer_y_descargar():
    doc = {
        "COD": "EPA423474",
        "Nombre": "Tasa de paro ",
        "Data": [
            {"Anyo": 2025, "FK_Periodo": 22, "Valor": 9.93},
            {"Anyo": 2025, "FK_Periodo": 12, "Valor": 2.9},
            {"Anyo": 2026, "FK_Periodo": 19, "Valor": None},
        ],
    }
    cliente = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=doc)))
    s = ine.descargar(Indicador.PARO, "anual", cliente=cliente)
    assert s["valores"] == {"2025-T4": "9.93", "2025-M12": "2.9"}
    with pytest.raises(ValueError):
        ine.descargar(Indicador.PIB, "anual", cliente=cliente)


def test_periodo_anterior():
    assert Punto(geo="ES", anio=2025, periodo="T1").anterior().fecha == "2024-T4"
    assert Punto(geo="ES", anio=2025, periodo="M01").anterior().fecha == "2024-M12"
    assert Punto(geo="ES", anio=2025, periodo="M10").anterior().fecha == "2025-M09"


@pytest.mark.parametrize(
    ("texto", "tema", "esperado"),
    [
        ("en el cuarto trimestre", "paro", {"T4"}),
        ("en el 3t", "pib", {"T3"}),
        ("hasta marzo", "vivienda", {"T1"}),
        ("hasta marzo", "inflacion", {"M03"}),
        ("en julio", "inflacion", {"M07"}),
        ("del tercer al cuarto trimestre de mayo", "paro", {"T4", "M05"}),
        ("en 2025", "paro", set()),
    ],
)
def test_buscar_periodos(texto, tema, esperado):
    assert buscar_periodos(texto, tema)[0] == esperado


@pytest.mark.parametrize("indicador", ["paro", "pib", "vivienda", "inflacion"])
@pytest.mark.parametrize("anio", [2023, 2024, 2025])
def test_ine_y_eurostat_cuadran(datos, indicador, anio):
    """La media de los periodos del INE debe parecerse al dato anual de Eurostat."""
    tipos = (
        [f"M{i:02}" for i in range(1, 13)] if indicador == "inflacion" else ["T1", "T2", "T3", "T4"]
    )
    i = Indicador(indicador)
    valores = [datos.dato(i, Punto(geo="ES", anio=anio, periodo=p)) for p in tipos]
    anual = datos.dato(i, Punto(geo="ES", anio=anio))
    assert abs(sum(valores) / len(valores) - anual) < 0.2


@pytest.mark.parametrize(
    ("texto", "leido", "esperado"),
    [
        (
            "El paro en España fue del 9,9 % en el cuarto trimestre de 2025",
            {"cifra": 9.9},
            "correcto",
        ),
        (
            "El paro en España fue del 10,5 % en el cuarto trimestre de 2025",
            {"cifra": 10.5},
            "falso",
        ),
        ("España cerró 2025 con un paro del 9,9 %", {"cifra": 9.9}, "correcto"),
        ("España cerró 2025 con un paro del 10,5 %", {"cifra": 10.5}, "correcto"),
        ("España cerró 2025 con un paro del 12 %", {"cifra": 12}, "falso"),
        (
            "La inflación en España alcanzó el 10,8 % en julio de 2022",
            {"indicador": "inflacion", "anio": 2022, "cifra": 10.8},
            "correcto",
        ),
        (
            "El PIB español creció un 0,7 % en el cuarto trimestre de 2025",
            {"indicador": "pib", "cifra": 0.7, "sentido": "mayor"},
            "correcto",
        ),
        (
            "El PIB español creció un 2,5 % interanual en el cuarto trimestre de 2025",
            {"indicador": "pib", "cifra": 2.5, "sentido": "mayor"},
            "correcto",
        ),
        (
            "El PIB español creció un 0,7 % interanual en el cuarto trimestre de 2025",
            {"indicador": "pib", "cifra": 0.7, "sentido": "mayor"},
            "falso",
        ),
        (
            "El PIB español modera su crecimiento al 0,60 % en el tercer trimestre de 2025",
            {"indicador": "pib", "cifra": 0.6, "sentido": "menor"},
            "correcto",
        ),
        ("El paro bajó en España en el cuarto trimestre de 2025", {"sentido": "menor"}, "correcto"),
        (
            "El paro francés fue del 7 % en el cuarto trimestre de 2025",
            {"pais": "FR", "cifra": 7},
            "no_comprobable",
        ),
        (
            "El PIB de España creció un 3,7 % en 2024 tras un 0,7 % en el cuarto trimestre",
            {"indicador": "pib", "anio": 2024, "cifra": 3.7, "cifra_ref": 0.7},
            "no_comprobable",
        ),
    ],
)
def test_titulares_con_periodo(texto, leido, esperado, datos):
    assert juzgar(quitar_inventos(leida(**leido), texto), datos).veredicto == esperado


def test_dice_como_lo_ha_interpretado_y_cita_al_ine(datos):
    f = quitar_inventos(leida(cifra=9.9), "España cerró 2025 con un paro del 9,9 %")
    r = juzgar(f, datos)
    assert any("último dato del año" in s for s in r.supuestos)
    assert "ine.es" in r.fuentes[0]["url"]


@pytest.mark.parametrize(
    ("texto", "leido", "veredicto", "revision"),
    [
        (
            "El PIB de España creció un 3,2 % en 2024",
            {"anio": 2024, "cifra": 3.2},
            "no_comprobable",
            1,
        ),
        (
            "El PIB alemán cayó un 0,3 % en 2023",
            {"pais": "DE", "anio": 2023, "cifra": -0.3},
            "no_comprobable",
            1,
        ),
        (
            "El PIB alemán cayó en 2024",
            {"pais": "DE", "anio": 2024, "sentido": "menor"},
            "no_comprobable",
            1,
        ),
        ("El PIB de España creció un 6 % en 2024", {"anio": 2024, "cifra": 6}, "falso", 0),
        ("El PIB español cayó en 2025", {"sentido": "menor"}, "falso", 0),
        ("El PIB de España creció un 3,7 % en 2024", {"anio": 2024, "cifra": 3.7}, "correcto", 0),
        (
            "El PIB español creció un 0,9 % en el tercer trimestre de 2025",
            {"cifra": 0.9},
            "no_comprobable",
            1,
        ),
        (
            "La vivienda subió un 12 % en España en 2025",
            {"indicador": "vivienda", "cifra": 12},
            "falso",
            0,
        ),
    ],
)
def test_revisiones_del_pib(texto, leido, veredicto, revision, datos):
    r = juzgar(quitar_inventos(leida(**({"indicador": "pib"} | leido)), texto), datos)
    assert (r.veredicto, r.posible_revision) == (veredicto, bool(revision))
