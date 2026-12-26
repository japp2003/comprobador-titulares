"""Los fallos que sacó la séptima medida, con otras frases y otras cifras."""

from decimal import Decimal

import httpx
import pytest

from comprobador.agente import con_trimestre
from comprobador.buscar import Tabla
from comprobador.chat import Mensaje
from comprobador.conceptos import con_versiones
from comprobador.extraer import Ficha, quitar_inventos
from comprobador.organismos import de_otro
from comprobador.principales import sueltas
from comprobador.series import Serie, _signo, leer_cifra


def ficha(frase: str):
    leida = Ficha(
        indicador="paro",
        forma="nivel",
        pais="ES",
        anio=None,
        pais_ref=None,
        anio_ref=None,
        sentido=None,
        cifra=None,
        cifra_ref=None,
        unidad=None,
        precision="exacta",
    )
    return quitar_inventos(leida, frase)


@pytest.mark.parametrize(
    "frase",
    [
        "Hay 800.000 hogares con todos sus miembros en paro",
        "El paro afecta a todos los miembros de 900.000 familias",
    ],
)
def test_un_hogar_en_paro_no_es_la_tasa(frase):
    f = ficha(frase)
    assert f.indicador == "otro"
    assert f.detalle == "los hogares con parados"


def test_millones_en_paro_son_personas():
    assert ficha("Hay casi 3 millones en paro").medida_paro == "personas"
    assert ficha("El paro está en el 11 %").medida_paro is None


def codigos(frase: str) -> list[str]:
    return [s.codigo for s in sueltas(frase, leer_cifra(frase))]


@pytest.mark.parametrize(
    "frase, esperadas",
    [
        ("La temporalidad está en el 14 %", ["EPA416256", "EPA416340"]),
        ("La temporalidad ha caído al 14 %", ["EPA416256", "EPA416340"]),
        ("La temporalidad en el sector privado es del 11 %", ["EPA416340"]),
        ("Hay 2,8 millones de trabajadores temporales", ["EPA416255"]),
        ("Tenemos 15 millones de asalariados indefinidos", ["EPA416249"]),
        ("El 80 % de los asalariados son indefinidos", ["EPA416250"]),
        # De un grupo, no vale el total.
        ("La temporalidad de las mujeres es del 19 %", []),
        ("Se han firmado 5 millones de contratos indefinidos", []),
    ],
)
def test_temporales_e_indefinidos(frase, esperadas):
    assert codigos(frase) == esperadas


class INEFalso:
    """Publicado hasta el segundo trimestre de 2024."""

    def pedir(self, ruta):
        datos = [
            {"Anyo": 2024, "FK_Periodo": 19 + i, "Fecha": i, "Valor": v}
            for i, v in enumerate((1, 2, None))
        ]
        return {"Data": datos}


class INECaido:
    def pedir(self, ruta):
        raise httpx.ConnectError("sin red")


def fechada(frase: str, ine=None) -> str:
    return con_trimestre([Mensaje(de="usuario", texto=frase)], ine or INEFalso())[0].texto


def test_el_ultimo_trimestre_es_el_ultimo_publicado():
    frase = "En el último trimestre se crearon 90.000 empleos"
    assert fechada(frase) == "En el segundo trimestre de 2024 se crearon 90.000 empleos"
    assert fechada(frase, INECaido()) == frase


@pytest.mark.parametrize(
    "frase",
    [
        "En el último trimestre del año se crearon 90.000 empleos",
        "En el último trimestre de 2023 se crearon 90.000 empleos",
        "En 2023 el empleo creció un 2 % en el último trimestre",
        "En el último trimestre vinieron 20 millones de turistas",
    ],
)
def test_con_fecha_o_de_otro_tema_no_se_toca(frase):
    assert fechada(frase) == frase


def test_irse_al_paro_es_un_aumento():
    frase = "En el primer trimestre de 2024, 90.000 personas se fueron al paro"
    d = leer_cifra(frase)
    assert (d.cuenta, d.tramo, d.valor) == ("diferencia", "anterior", Decimal(90000))
    assert _signo(frase) == 1


@pytest.mark.parametrize(
    "frase, ajena",
    [
        ("El precio del alquiler ha subido un 30 % desde 2019", True),
        ("El del alquiler se ha encarecido un 30 %", True),
        ("El 24 % de los hogares vive de alquiler", False),
        ("Los contratos de alquiler han bajado un 20 %", False),
        ("El IPC del alquiler ha subido un 2 %", False),
    ],
)
def test_el_precio_del_alquiler_no_se_juzga(frase, ajena):
    assert bool(de_otro(frase)) == ajena


def test_una_serie_nueva_encuentra_a_la_vieja():
    t = Tabla(operacion="EPA", nombre_operacion="EPA", tabla="Ocupados", ids=[1])
    nueva = Serie(codigo="EPA715213", nombre="Ocupados.", tabla=t)
    assert "EPA395871" in [s.codigo for s in con_versiones(nueva).otras]
    rara = nueva.model_copy(update={"codigo": "NO1"})
    assert con_versiones(rara) is rara


def test_caer_al_15_es_un_nivel():
    assert not leer_cifra("La temporalidad ha caído al 15 %").es_cambio
    assert leer_cifra("La temporalidad ha caído un 15 %").es_cambio
