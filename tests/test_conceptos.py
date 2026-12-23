from comprobador.buscar import Tabla
from comprobador.conceptos import (
    agrupar,
    cargar,
    generales,
    guardar,
    series_posibles,
    tema_de,
    unir,
)
from comprobador.series import leer_cifra, limpiar


def tabla(n, titulo):
    return Tabla(operacion="EPA", nombre_operacion="Población Activa", tabla=titulo, ids=[n])


def crudas(*nombres, periodo=12):
    return [
        {"COD": f"C{i}", "Nombre": n, "FK_Periodicidad": periodo} for i, n in enumerate(nombres)
    ]


def test_limpiar_deja_solo_lo_que_se_mide():
    nombre = "Ocupados. Total Nacional. Ambos sexos. Trabajador por cuenta propia. Dato base. "
    assert limpiar(nombre) == "Ocupados. Trabajador por cuenta propia"


def test_se_queda_con_lo_nacional_y_poco_detallado(monkeypatch):
    monkeypatch.setattr("comprobador.conceptos.TABLA_PEQUENA", 0)
    lista = crudas(
        "Ocupados. Total Nacional. Total. Total.",
        "Ocupados. Total Nacional. Jornada parcial. Total.",
        "Ocupados. Total Nacional. Jornada parcial. Agricultura.",
        "Ocupados. Andalucía. Total. Total.",
    )
    nombres = [v.codigo for v in generales(tabla(1, "Ocupados por jornada y sector"), lista)]
    assert nombres == ["C0", "C1"]


def test_una_tabla_solo_local_no_aporta():
    lista = crudas("Madrid. Paro.", "Sevilla. Paro.")
    assert generales(tabla(1, "Paro por municipios"), lista) == []


def ejemplo():
    anual = generales(tabla(1, "Ocupados por sexo"), crudas("Ocupados. Total Nacional. Total."))
    mensual = crudas("Total Nacional. Ocupados. Total. Valor absoluto.", periodo=3)
    mensual[0]["COD"] = "T0"
    trimestral = generales(tabla(2, "Ocupados por sexo y edad"), mensual)
    t1, t2 = tabla(1, "Ocupados por sexo"), tabla(2, "Ocupados por sexo y edad")
    return agrupar([(t1, anual), (t2, trimestral)])


def test_la_misma_cifra_en_dos_tablas_es_un_concepto():
    (c,) = ejemplo()
    assert c.tabla == "Ocupados por sexo"
    assert [s.codigo for s in [c.serie(True), *c.serie(True).otras]] == ["C0", "T0"]
    assert c.serie(False).codigo == "T0"


def test_el_numero_y_el_porcentaje_son_cifras_distintas():
    t = tabla(1, "Ocupados por jornada")
    lista = crudas("Total Nacional. Parcial. Personas.", "Total Nacional. Parcial. Porcentaje.")
    assert len(agrupar([(t, generales(t, lista))])) == 2


def test_no_guarda_edades_sueltas_ni_ponderaciones():
    lista = crudas("Total Nacional. Tasa. 17 años.", "Total Nacional. Pan. Ponderación.")
    t = tabla(1, "Tasa por edad")
    assert agrupar([(t, generales(t, lista))]) == []


def test_guardar_y_cargar(tmp_path):
    guardar(ejemplo(), tmp_path / "c.gz")
    assert cargar(tmp_path / "c.gz") == ejemplo()


def test_series_posibles_separa_niveles_y_variaciones():
    t = tabla(1, "Alquiler")
    lista = crudas("Total Nacional. Índice.", "Total Nacional. Variación anual.")
    conceptos = agrupar([(t, generales(t, lista))])

    class Todo:
        def buscar(self, frase, k):
            return conceptos

    frase = "El alquiler subió un 3 % en 2024"
    assert [s.codigo for s in series_posibles(frase, frase, leer_cifra(frase), Todo())] == ["C1"]


def test_unir_alterna_y_no_repite_versiones():
    (c,) = ejemplo()
    con_versiones, suelta = c.serie(True), c.serie(True).otras[0]
    otra = suelta.model_copy(update={"codigo": "X"})
    assert [s.codigo for s in unir([con_versiones], [suelta, otra])] == ["C0", "X"]


def test_tema_quita_cifras_y_espana():
    assert tema_de("En 2025 había 3 millones de parados en España") == "había millones de parados"


def test_la_unidad_se_comprueba_antes_de_preguntar_al_modelo():
    t = tabla(1, "Ocupados por jornada")
    lista = crudas("Total Nacional. Parcial. Personas.", "Total Nacional. Parcial. Porcentaje.")
    lista[0]["FK_Unidad"], lista[1]["FK_Unidad"] = 3, 101
    conceptos = agrupar([(t, generales(t, lista))])

    class Todo:
        def buscar(self, frase, k):
            return conceptos

    for frase, codigo in (("El 13 % trabaja a tiempo parcial", "C1"), ("Son 3 millones", "C0")):
        series = series_posibles(frase, frase, leer_cifra(frase), Todo())
        assert [s.codigo for s in series] == [codigo]
