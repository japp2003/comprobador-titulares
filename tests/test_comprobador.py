from collections import Counter
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from comprobador.eurostat import DatoNoDisponible, Instantanea, descargar, leer_jsonstat
from comprobador.evaluar import metricas, wilson
from comprobador.modelos import Afirmacion, Indicador, Punto, Titular, Veredicto
from comprobador.verificar import se_cumple

DATOS = Path(__file__).parents[1] / "datos"
TITULARES = [
    Titular.model_validate_json(x)
    for x in (DATOS / "titulares.jsonl").read_text(encoding="utf-8").splitlines()
]
RESPUESTA = {
    "updated": "2026-12-10T23:00:00+0100",
    "id": ["freq", "age", "unit", "sex", "geo", "time"],
    "size": [1, 1, 1, 1, 1, 3],
    "dimension": {"time": {"category": {"index": {"2023": 0, "2024": 1, "2025": 2}}}},
    "value": {"0": 6.1, "2": 6.0},
}


@pytest.fixture(scope="module")
def datos():
    return Instantanea.cargar(DATOS / "eurostat.json")


@pytest.mark.parametrize("t", TITULARES, ids=lambda t: t.id)
def test_etiqueta_coherente_con_los_datos(t, datos):
    """Correcto y engañoso son literalmente ciertos; falso no; no comprobable no tiene cuenta."""
    if t.veredicto is Veredicto.NO_COMPROBABLE:
        assert t.afirmacion is None
        return
    cierto, cuenta = se_cumple(t.afirmacion, datos)
    assert cierto == (t.veredicto is not Veredicto.FALSO), cuenta


def test_ids_unicos_y_todas_las_clases():
    assert len({t.id for t in TITULARES}) == len(TITULARES) == 30
    assert set(Counter(t.veredicto for t in TITULARES)) == set(Veredicto)


def _paro(valor):
    return Afirmacion.model_validate(
        {
            "indicador": "paro",
            "sujeto": {"geo": "ES", "anio": 2025},
            "operador": "≈",
            "valor": valor,
        }
    )


def test_la_tolerancia_depende_de_los_decimales(datos):
    assert se_cumple(_paro("11"), datos)[0]
    assert not se_cumple(_paro("11.0"), datos)[0]


def test_afirmacion_exige_valor_o_referencia():
    with pytest.raises(ValidationError):
        _paro(None)


def test_dato_ausente(datos):
    with pytest.raises(DatoNoDisponible):
        datos.dato(Indicador.PARO, Punto(geo="ES", anio=1990))


def test_descarga_lee_jsonstat_y_omite_huecos():
    def responder(peticion):
        assert peticion.url.params["geo"] == "EU27_2020"
        return httpx.Response(200, json=RESPUESTA)

    with httpx.Client(transport=httpx.MockTransport(responder)) as c:
        serie = descargar(Indicador.PARO, "EU27_2020", cliente=c)
    assert serie["valores"] == {"2023": "6.1", "2025": "6.0"}
    assert Decimal(serie["valores"]["2025"]) == Decimal("6")


def test_jsonstat_rechaza_varias_series():
    with pytest.raises(ValueError):
        leer_jsonstat({**RESPUESTA, "size": [1, 1, 1, 1, 2, 3]})


def test_wilson():
    assert wilson(24, 30) == pytest.approx((0.627, 0.905), abs=0.001)


def test_metricas():
    reales = {"a": "correcto", "b": "falso"}
    assert metricas(reales, reales)["acierto"] == 1
    assert metricas(reales, {"a": "correcto"})["acierto"] == 0.5
    with pytest.raises(ValueError):
        metricas(reales, {"z": "falso"})
