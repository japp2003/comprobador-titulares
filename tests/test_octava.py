"""Los fallos que sacó la octava medida, con otras frases y otras cifras."""

from datetime import date
from decimal import Decimal

import pytest

from comprobador.buscar import Tabla
from comprobador.eurostat import Instantanea
from comprobador.fechas import INEEnFecha, datos_en_fecha
from comprobador.organismos import de_otro
from comprobador.principales import principales, sueltas
from comprobador.redactar import de_serie
from comprobador.series import Serie, comparar, es_de_otro_grupo, leer_cifra


def serie(nombre: str, operacion: str = "EPA", tabla: str = "Tabla", **k) -> Serie:
    t = Tabla(operacion=operacion, nombre_operacion="Encuesta", tabla=tabla, ids=[1])
    return Serie(codigo="X1", nombre=nombre, tabla=t, **k)


TODOS = "Ocupados. Total Nacional. Ambos sexos. Total. Valor absoluto."


@pytest.mark.parametrize(
    "frase, otra, buena",
    [
        (
            "El empleo público ha subido un 3 %",
            TODOS,
            "Ocupados. Ambos sexos. Asalariado sector público.",
        ),
        (
            "Los trabajadores del sector privado son 18 millones",
            TODOS,
            "Ocupados. Ambos sexos. Asalariado sector privado.",
        ),
        ("Hay 9 millones de mujeres ocupadas", "Activos. Mujeres.", "Ocupados. Mujeres. Total."),
        ("Hay 9 millones de mujeres ocupadas", TODOS, "Ocupados. Mujeres. Total."),
        ("La construcción ocupa a 1,4 millones", TODOS, "Ocupados. Ambos sexos. Construcción."),
        ("Trabajan 3 millones de jóvenes", TODOS, "Ocupados. Ambos sexos. De 16 a 29 años."),
        (
            "Un tercio de los extranjeros, el 33 %, no trabaja",
            "Tasa de empleo de la población. Extranjera: Total.",
            "Inactivos. Extranjera: Total.",
        ),
        (
            "El 24 % está en riesgo de pobreza o exclusión social",
            "Total. En riesgo de pobreza (renta año anterior a la entrevista).",
            "Total. Tasa de riesgo de pobreza o exclusión social (indicador AROPE).",
        ),
    ],
)
def test_la_serie_nombra_el_grupo_de_la_frase(frase, otra, buena):
    assert es_de_otro_grupo(frase, serie(otra))
    assert not es_de_otro_grupo(frase, serie(buena))


def test_no_trabajar_no_es_estar_en_paro():
    frase = "El 40 % de los extranjeros no trabaja"
    for tasa in ("Tasa de paro de la población", "Tasa de actividad"):
        assert es_de_otro_grupo(frase, serie(f"{tasa}. Extranjera: Total.", "ICV"))


def test_otro_tramo_de_edad():
    frase = "Hay 900.000 personas de 16 a 24 años sin trabajo ni estudios"
    assert es_de_otro_grupo(frase, serie("Inactivos. Ambos sexos. De 20 a 24 años."))
    assert not es_de_otro_grupo(frase, serie("Inactivos. Ambos sexos. De 16 a 24 años."))


def test_inquilinos_a_precio_de_mercado():
    frase = "El 38 % de los inquilinos está en riesgo de pobreza"
    barato = "Alquiler inferior al precio de mercado. Tasa de riesgo de pobreza."
    assert es_de_otro_grupo(frase, serie(barato, "ECV"))
    assert es_de_otro_grupo(frase, serie("Total. Tasa de riesgo de pobreza.", "ECV"))
    mercado = serie("Alquiler a precio de mercado. Tasa de riesgo de pobreza.", "ECV")
    assert not es_de_otro_grupo(frase, mercado)
    assert not es_de_otro_grupo("El 38 % de los que pagan una renta antigua es pobre", mercado)


def test_un_decil_no_es_la_mediana_ni_la_media():
    decil = serie("Total decil. Salario bruto mensual.", tabla="Salario por decil")
    assert es_de_otro_grupo("La mediana de los salarios es de 1.700 euros", decil)
    assert es_de_otro_grupo("Se cobran 1.700 euros al mes", decil)
    assert not es_de_otro_grupo("El decil más alto cobra 5.000 euros al mes", decil)


def test_sin_grupo_en_la_frase_nada_cambia():
    assert not es_de_otro_grupo("Hay 22 millones de ocupados", serie(TODOS))
    assert not es_de_otro_grupo("El empleo crece un 2 %", serie(TODOS))
    ambos = "Suben el empleo público y el privado un 2 %"
    assert not es_de_otro_grupo(ambos, serie(TODOS))


@pytest.mark.parametrize(
    "frase, codigo",
    [
        ("El empleo público ha subido un 12 % desde 2019", "EPA399407"),
        ("El sector privado ha creado 900.000 empleos desde 2019", "EPA413946"),
        ("La industria ha perdido 40.000 puestos de trabajo desde 2019", "EPA443052"),
        ("Se han creado 200.000 empleos en la construcción desde 2019", "EPA443053"),
        ("Las mujeres ocupadas han subido un 9 % desde 2019", "EPA387960"),
    ],
)
def test_el_empleo_de_un_grupo_no_ofrece_el_total(frase, codigo):
    codigos = [s.codigo for s in principales(frase)]
    assert codigo in codigos
    assert "EPA395871" not in codigos


def test_el_total_sigue_saliendo_sin_grupo():
    assert "EPA395871" in [s.codigo for s in principales("Hay 2 millones más de ocupados")]


def codigos_sueltos(frase: str) -> list[str]:
    return [s.codigo for s in sueltas(frase, leer_cifra(frase))]


def test_datos_sueltos_de_un_grupo():
    assert codigos_sueltos("Hay 9 millones de mujeres ocupadas") == ["EPA387960"]
    assert codigos_sueltos("Hay 9 millones de mujeres en paro") == []
    assert codigos_sueltos("El 38 % de los inquilinos es pobre") == [
        "ECV6556",
        "ECV8976",
        "ECV9064",
    ]


def test_turismo_con_otras_palabras():
    gasto = "Los ingresos del turismo internacional suben un 4 % en el segundo trimestre de 2025"
    assert [s.codigo for s in principales(gasto)] == ["FREG647"]
    vienen = "Llegaron 9 millones de visitantes extranjeros en mayo de 2025"
    assert [s.codigo for s in principales(vienen)] == ["FREG651"]
    medio = "El ingreso medio por turista del turismo internacional es de 1.300 euros"
    assert "FREG647" not in [s.codigo for s in principales(medio)]


def test_los_contratos_que_se_registran_son_del_sepe():
    for frase in (
        "Se registraron 1,2 millones de contratos en mayo",
        "El 40 % de los contratos que se firman son indefinidos",
    ):
        assert de_otro(frase)[1].nombre == "el SEPE"
    assert de_otro("El 15 % de los trabajadores tiene un contrato temporal") is None


class Fijo:
    """Un INE de mentira con un solo dato."""

    fecha, hoy = None, date(2026, 6, 1)

    def __init__(self, valor, unidad, periodo=28, anio=2024):
        self.valor, self.unidad = valor, unidad
        self.periodo, self.anio = periodo, anio

    def pedir(self, ruta):
        if ruta.startswith("SERIE/"):
            return {"Unidad": {"Nombre": self.unidad}, "Escala": {"Factor": 1}, "Nombre": "x"}
        return {
            "Data": [
                {"Anyo": self.anio, "FK_Periodo": self.periodo, "Valor": self.valor, "Fecha": 1}
            ]
        }


@pytest.mark.parametrize(
    "cifra, cumple", [("1.500", True), ("1.750", True), ("1.620", False), ("21.000", None)]
)
def test_salario_al_mes(cifra, cumple):
    mediana = serie("Ambos sexos. Mediana.", "EAES", anual=True, unidad="Euros")
    frase = f"La mediana salarial es de {cifra} euros al mes"
    r = comparar(frase, leer_cifra(frase), mediana, Fijo(21000, "Euros"))
    assert r.se_cumple is cumple
    assert r.al_mes == [] if cumple is None else r.al_mes == [Decimal("1500"), Decimal("1750")]
    if cumple is not None:
        assert "1500 al mes en 14 pagas o 1750 en 12" in de_serie(r)


def test_salario_sin_decir_al_mes_no_es_falso():
    (media,) = sueltas("El salario medio es de 2.300 euros", leer_cifra("Son 2.300 euros"))
    frase = "El salario medio es de 2.300 euros"
    r = comparar(frase, leer_cifra(frase), media, Fijo(28000, "Euros"))
    assert r.se_cumple is None and r.otra_magnitud


def test_suma_como_cambio_no_sale_falso():
    """«Suma 50.000 ocupados» es lo que crece: comparado con el total no se juzga."""
    frase = "El empleo público suma 50.000 ocupados en el segundo trimestre de 2024"
    publico = next(s for s in principales(frase) if s.codigo == "EPA399407")
    r = comparar(frase, leer_cifra(frase), publico, Fijo(3600000, "Personas", 20))
    assert r.se_cumple is None and r.otra_magnitud


def test_el_pib_del_anio_sale_con_el_avance_del_ine(monkeypatch):
    clave = ("pib", "ES", "anual", "2024")
    datos = Instantanea(
        [
            {"indicador": "pib", "geo": geo, "valores": {"2024": valor}}
            for geo, valor in (("ES", Decimal("3")), ("DE", Decimal("0")))
        ]
    )
    ine = INEEnFecha(None, date(2025, 1, 31))
    monkeypatch.setattr(ine, "publicado_hasta", lambda codigo: (2024, 12))
    assert list(datos_en_fecha(datos, ine)._valores) == [clave]
    monkeypatch.setattr(ine, "publicado_hasta", lambda codigo: (2024, 9))
    assert not datos_en_fecha(datos, ine)._valores
