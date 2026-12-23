import re
from pathlib import Path

from comprobador.buscar import PorPalabras, Tabla, cargar_catalogo, es_buena, leer_casos, medir

CASOS = Path(__file__).parents[1] / "datos" / "busqueda.jsonl"


def tabla(nombre, operacion="X"):
    return Tabla(operacion=operacion, nombre_operacion="Encuesta", tabla=nombre, ids=[1])


def test_encuentra_por_raiz_y_sin_tildes():
    b = PorPalabras([tabla("Defunciones"), tabla("Hipotecas según interés"), tabla("Divorcios")])
    assert b.buscar("las hipotéca y el interes")[0].tabla == "Hipotecas según interés"
    assert b.buscar("zzz") == []


def test_medir_da_el_puesto_de_la_primera_valida():
    b = PorPalabras([tabla("paro paro"), tabla("paro por edad y sexo", "EPA")])
    caso = {"id": "1", "frase": "paro", "tablas": {"EPA": "edad"}}
    assert medir(b, [caso])[0]["puesto"] == 2
    assert medir(b, [caso], k=1)[0]["puesto"] is None


def test_todas_las_frases_tienen_tabla_en_el_catalogo():
    tablas = cargar_catalogo()
    ajuste, prueba = leer_casos(CASOS, "ajuste"), leer_casos(CASOS, "prueba")
    assert len(ajuste) + len(prueba) == 45
    assert not {c["frase"] for c in ajuste} & {c["frase"] for c in prueba}
    for c in ajuste + prueba:
        assert all(re.compile(p) for p in c["tablas"].values())
        assert any(es_buena(t, c["tablas"]) for t in tablas), c["frase"]
