from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from comprobador import extraer
from comprobador.chat import Mensaje, confirmar, juzgar, responder
from comprobador.eurostat import Instantanea
from comprobador.extraer import Ficha, FichaRevisada, ModeloNoDisponible, leer, quitar_inventos
from comprobador.modelos import Operador
from comprobador.verificar import comprobar_variacion

DATOS = Path(__file__).parents[1] / "datos"


@pytest.fixture(scope="module")
def datos():
    return Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")


def ficha(**k):
    base = dict.fromkeys(Ficha.model_fields)
    base |= {"indicador": "paro", "medida_paro": "tasa", "forma": "nivel", "precision": "exacta"}
    return FichaRevisada(**(base | k))


def cambio(**k):
    return ficha(**({"forma": "relacion", "pais": "ES", "anio": 2025, "anio_ref": 2024} | k))


@pytest.mark.parametrize(
    ("f", "esperado"),
    [
        (ficha(pais="ES", anio=2024, cifra="11,4"), "correcto"),
        (ficha(pais="ES", anio=2024, cifra="12.4"), "falso"),
        (ficha(indicador="pib", pais="ES", anio=2020, cifra="-10.9"), "correcto"),
        (cambio(sentido="menor"), "correcto"),
        (cambio(cifra="10.5", cifra_ref="11.4"), "correcto"),
        (cambio(cifra="10.5", cifra_ref="12.4"), "falso"),
        (cambio(sentido="mayor", cifra="20", unidad="porcentaje"), "falso"),
        (cambio(sentido="menor", cifra="0.9", unidad="puntos"), "correcto"),
        (cambio(sentido="mayor", anio_ref=None), "falso"),
        (cambio(sentido="mayor", pais_ref="FR", anio_ref=None), "correcto"),
        (
            cambio(
                indicador="pib", anio=2023, anio_ref=None, sentido="mayor", ya_es_variacion=True
            ),
            "correcto",
        ),
        (
            cambio(
                indicador="vivienda",
                anio=2024,
                anio_ref=2023,
                sentido="mayor",
                cifra="8.5",
                unidad="porcentaje",
                ya_es_variacion=True,
            ),
            "correcto",
        ),
        (
            cambio(
                indicador="pib",
                anio=2020,
                anio_ref=None,
                sentido="menor",
                cifra="10",
                precision="mas_de",
                ya_es_variacion=True,
            ),
            "correcto",
        ),
        (
            cambio(
                indicador="vivienda",
                anio_ref=2020,
                sentido="mayor",
                cifra="30",
                unidad="porcentaje",
                ya_es_variacion=True,
            ),
            "no_comprobable",
        ),
        (cambio(forma="nivel", indicador="inflacion", sentido="mayor", anio_ref=None), "falso"),
        (
            cambio(
                medida_paro=None,
                pais="DE",
                pais_ref="FR",
                anio=2021,
                anio_ref=2021,
                sentido="menor",
                unidad="porcentaje",
            ),
            "correcto",
        ),
        (cambio(medida_paro="personas"), "no_comprobable"),
        (ficha(pais="otro", anio=2024, cifra="5"), "no_comprobable"),
        (ficha(pais="ES", anio=2010, cifra="5"), "no_comprobable"),
        (ficha(indicador="otro"), "no_comprobable"),
        (ficha(forma="otra"), "no_comprobable"),
    ],
)
def test_veredictos(f, esperado, datos):
    assert juzgar(f, datos).veredicto == esperado


def test_pregunta_lo_que_falta(datos):
    f = ficha(forma="relacion", medida_paro=None, sentido="mayor", cifra="20", unidad="porcentaje")
    r = juzgar(f, datos)
    assert r.tipo == "pregunta"
    assert all(x in r.texto for x in ("año a qué año", "número de parados"))


def test_borra_lo_que_el_modelo_inventa():
    f = quitar_inventos(cambio(cifra="20", unidad="porcentaje"), "El paro ha subido un 20%")
    assert (f.pais, f.anio, f.anio_ref, f.cifra) == (None, None, None, "20")
    assert quitar_inventos(ficha(cifra=20.0), "un 20 %").cifra == "20"
    assert quitar_inventos(ficha(cifra="7"), "El paro español en 2024").cifra is None


@pytest.mark.parametrize(
    ("texto", "leido", "campo", "esperado"),
    [
        ("El salario español subió un 4 % en 2024", {"indicador": "vivienda"}, "indicador", "otro"),
        ("Bajó el número de parados en España", {}, "medida_paro", "personas"),
        ("La tasa de paro en España", {}, "medida_paro", "tasa"),
        ("El paro en Italia", {"pais": "ES"}, "pais", "otro"),
    ],
)
def test_el_texto_manda_sobre_el_modelo(texto, leido, campo, esperado):
    assert getattr(quitar_inventos(ficha(**leido), texto), campo) == esperado


def test_la_aclaracion_llega_al_modelo(datos):
    visto = []

    def lector(texto):
        visto.append(texto)
        return ficha(pais="ES", anio=2024, cifra="11.4")

    hilo = [("usuario", "El paro fue del 11,4 %"), ("chat", "¿País?"), ("usuario", "España, 2024")]
    r = responder([Mensaje(de=d, texto=t) for d, t in hilo], datos, lector)
    assert r.tipo == "confirmar" and r.veredicto is None
    r = confirmar(r.hilo, 1)
    assert r.veredicto == "correcto" and r.fuentes
    assert "Titular: El paro" in visto[0] and "Respuesta: España, 2024" in visto[0]


@pytest.mark.parametrize(
    ("dato", "ref", "dicho", "operador", "ok"),
    [
        ("12", "10", "20", Operador.APROX, True),
        ("11", "10", "20", Operador.APROX, False),
        ("9.5", "10", "5", Operador.APROX, False),
        ("8", "10", "-15", Operador.MAYOR, True),
        ("8", "10", "-25", Operador.MAYOR, False),
        ("8", "10", "-25", Operador.MENOR, True),
        ("12", "0", "20", Operador.APROX, False),
    ],
)
def test_variacion(dato, ref, dicho, operador, ok):
    r = comprobar_variacion(Decimal(dato), Decimal(ref), Decimal(dicho), "porcentaje", operador)
    assert r[0] is ok


def test_leer_valida_la_respuesta_del_modelo():
    def con(contenido, codigo=200):
        t = httpx.MockTransport(
            lambda _: httpx.Response(codigo, json={"message": {"content": contenido}})
        )
        return httpx.Client(transport=t)

    esperada = ficha(pais="ES", anio=2024, cifra="11.4")
    leida = leer("x", con(esperada.model_dump_json(exclude={"medida_paro"})))
    assert (leida.pais, leida.anio, leida.cifra) == ("ES", 2024, "11.4")
    for cliente in (con("no es json"), con("{}", 500)):
        with pytest.raises(ModeloNoDisponible):
            leer("x", cliente)


def test_las_instrucciones_no_contienen_titulares_de_evaluacion():
    from comprobador.modelos import Titular

    lineas = (DATOS / "titulares.jsonl").read_text(encoding="utf-8").splitlines()
    for x in lineas:
        titular = Titular.model_validate_json(x).titular.lower().rstrip(".")
        assert titular not in extraer.INSTRUCCIONES.lower()


@pytest.mark.parametrize(
    ("texto", "leido", "esperado"),
    [
        ("El paro juvenil en España fue del 25 % en 2025", {"cifra": 25}, "no_comprobable"),
        ("España tuvo menos paro que Italia en 2025", {"pais_ref": "DE"}, "no_comprobable"),
        ("El paro español bajó 1 punto en 2025, al 10,5 %", {"cifra": 10.5}, "no_comprobable"),
        (
            "El PIB español cayó un 10,9 % en 2025",
            {"indicador": "pib", "anio_ref": 2025, "cifra": -10.9, "sentido": "menor"},
            "falso",
        ),
        (
            "En 2020 la economía de la UE cayó menos que la española",
            {
                "indicador": "pib",
                "forma": "relacion",
                "pais": "EU27_2020",
                "pais_ref": "ES",
                "anio": 2020,
                "sentido": "menor",
            },
            "correcto",
        ),
        (
            "La vivienda subió un 12,7 % en España en 2025, frente al 5,5 % de la UE",
            {
                "indicador": "vivienda",
                "forma": "relacion",
                "pais_ref": "EU27_2020",
                "cifra": 12.7,
                "cifra_ref": 5.5,
                "sentido": "mayor",
            },
            "correcto",
        ),
        (
            "El PIB español aumentó un 2,6 % en 2025",
            {"indicador": "pib", "cifra": -2.6, "sentido": "menor"},
            "correcto",
        ),
        ("El paro francés lleva cayendo desde 2019", {"pais": "FR"}, "no_comprobable"),
        ("La tasa de paro bajó un 10 % en España en 2025", {"cifra": 10}, "falso"),
        (
            "La vivienda subió menos de un 3 % en España en 2025",
            {"indicador": "vivienda", "cifra": 3, "sentido": "menor"},
            "falso",
        ),
        (
            "El PIB español rebotó un 6,7 % en 2021 tras hundirse en 2020",
            {"indicador": "pib", "anio": 2021, "anio_ref": 2020, "cifra": 6.7, "cifra_ref": -6.7},
            "correcto",
        ),
        (
            "El PIB alemán se estancó en 2024",
            {"indicador": "pib", "pais": "DE", "anio": 2024, "sentido": "menor"},
            "correcto",
        ),
    ],
)
def test_lecturas_problematicas_del_modelo(texto, leido, esperado, datos):
    base = {"pais": "ES", "anio": 2025}
    f = quitar_inventos(ficha(**(base | leido)), texto)
    assert juzgar(f, datos).veredicto == esperado


@pytest.mark.parametrize(
    "texto, indicador, esperado",
    [
        ("La ocupación es el 0,057 de todo el parque de viviendas", "vivienda", "otro"),
        ("El 14 % de las viviendas de España está vacío", "vivienda", "otro"),
        ("La economía digital pesa un 26 % en España", "pib", "otro"),
        ("Los precios de los hoteles crecieron un 6 % en 2025", "inflacion", "otro"),
        ("La vivienda subió un 12,7 % en 2025, frente al 5,5 % de la UE", "vivienda", "vivienda"),
        ("La vivienda está un 12 % más cara que hace un año", "vivienda", "vivienda"),
        ("La economía alemana entró en números rojos en 2023", "pib", "pib"),
        ("Los precios de España subieron un 2,7 % en 2025", "inflacion", "inflacion"),
    ],
)
def test_las_reglas_fijas_solo_juzgan_variaciones(texto, indicador, esperado):
    assert quitar_inventos(ficha(indicador=indicador), texto).indicador == esperado
