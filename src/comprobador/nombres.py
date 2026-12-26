"""Pone en lenguaje normal el nombre que el INE da a una serie.

«Urbano por metro. Viajeros transportados» -> «viajeros en metro»

Es un glosario escrito a mano. Se probó a pedírselo al LLM y cambiaba lo que mide la serie: al metro
lo llamó «tren», y a los ingresos «por debajo del 60 % de la mediana», «mayores de 60 años». Lo que
no está en el glosario se queda como lo escribe el INE.
"""

import re

from .series import Cambio, Dato, Dicho, Serie, limpiar, trozos

# Trozos del nombre: lo que se busca y cómo se dice. Vacío: no aporta nada a quien lee.
GLOSARIO = [
    (r"viajeros transportados|lugar de residencia( de la madre)?|lugar de celebración", ""),
    (r"dato|general|todos|todas las ocupaciones|valor total", ""),
    (r"porcentaje|índice|media|media anual|total fincas|eurostat|incoados", ""),
    (r"poblaci[oó]n de 16 y más años|entre personas de distinto sexo", ""),
    (r"indicadores de crecimiento y estructura de la población", ""),
    (r"total de viajeros", "viajeros en todos los transportes"),
    (r"urbano por metro", "viajeros en metro"),
    (r"ocupados|ocupado/a|personas ocupadas", "personas con trabajo"),
    (r"parados", "personas en paro"),
    (r"activos", "personas que trabajan o buscan trabajo"),
    (r"inactivos", "personas que ni trabajan ni buscan trabajo"),
    (r"asalariados", "trabajadores por cuenta ajena"),
    (r"trabajador por cuenta propia", "autónomos"),
    (r"asalariado sector público", "en el sector público"),
    (r"asalariado sector privado", "en el sector privado"),
    (r"sector privado, con autónomos", "en el sector privado, con autónomos"),
    (r"temporal: total", "con contrato temporal"),
    (r"de duración indefinida: total", "con contrato indefinido"),
    (r"con contrato o relación laboral temporal", "con contrato temporal"),
    (r"jornada a tiempo parcial", "a tiempo parcial"),
    (r"jornada a tiempo completo", "a tiempo completo"),
    (r"2 años o más", "desde hace dos años o más"),
    (r"tasa de paro de la población", "tasa de paro"),
    (r"tasa de empleo de la población", "porcentaje de gente con trabajo"),
    (r"tasa de riesgo de pobreza o exclusión social.*", "riesgo de pobreza o exclusión social"),
    (r"(tasa de riesgo de pobreza).*año 2008.*", "riesgo de pobreza con el umbral de 2008"),
    (r"tasa de riesgo de pobreza.*", "riesgo de pobreza"),
    (r"población con dificultad para llegar a fin de mes", "gente que llega a fin de mes"),
    (r"nacimiento", "nacimientos"),
    (r"defunción", "muertes"),
    (r"parto|total partos", "partos"),
    (r"española", "españoles"),
    (r"extranjer[ao](: total)?", "extranjeros"),
    (r"extranjera \(ue\)", "extranjeros de la UE"),
    (r"extranjera \(resto del mundo\)", "extranjeros de fuera de la UE"),
    (r"resto de países", "otros países"),
    (r"no residente", "no residentes"),
    (r"pernoctaciones", "noches de alojamiento"),
    (r"turista", "turistas extranjeros"),
    (r"excursionista", "visitantes que no duermen en España"),
    (r"persona física|personas físicas", "personas particulares"),
    (r"hogares en viviendas familiares", "hogares"),
    (r"vivienda segunda mano", "viviendas de segunda mano"),
    (r"vivienda nueva", "viviendas nuevas"),
    (r"vivienda principal", "vivienda habitual"),
    (r"compraventa", "ventas"),
    (r"disueltas", "empresas disueltas"),
    (r"sociedades constitu[ií]das", "empresas creadas"),
    (r"número de sociedades|mercantiles|total de empresas", ""),
    (r"divorcio no contencioso", "de mutuo acuerdo"),
    (r"violencia de genero", "violencia de género"),
    (r"fecundidad|mortalidad", ""),
    (r"flujo de inmigraciones procedentes del extranjero", "llegadas desde el extranjero"),
    (r"flujo de emigraciones con destino el extranjero", "salidas al extranjero"),
    (r"emigraciones con destino al extranjero", "salidas al extranjero"),
    (r"inmigraciones procedentes del extranjero", "llegadas desde el extranjero"),
    (r"saldo (?:migratorio con el extranjero|exterior)", "llegadas menos salidas al extranjero"),
    (r"matrimonio[;,]? mismo y distinto sexo", "matrimonios"),
    (r"matrimonio diferente sexo", "matrimonios entre hombre y mujer"),
    (r"poblacion|población", "habitantes"),
]
# Cambian según la operación: en los nacimientos, «Española» es la madre.
PROPIOS = {
    "EAES": [
        (r"media|salario medio bruto", "salario medio"),
        (r"mediana", "salario mediano (la mitad gana menos)"),
    ],
    "ECV": [(r"alquiler a precio de mercado", "gente que alquila a precio de mercado")],
    "MNPN": [
        (r"española", "de madre española"),
        (r"extranjera.*", "de madre extranjera"),
        (r"resto de países", "de madre nacida en otros países"),
    ],
    "ETDP": [(r"general|total viviendas", "viviendas"), (r"compraventa", "vendidas")],
    "ECM": [(r"tumores", "cáncer y otros tumores")],
}
# De qué trata cada operación, cuando el nombre de la serie no lo dice: antes o después de él.
ANTES = {
    "ECM": "muertes por ",
    "CNEAG": "empleo en ",
    "CONA": "adultos condenados, ",
    "CONM": "menores condenados, ",
    "ANES": "nacionalidades españolas concedidas, ",
    "IPV": "precio de la vivienda, ",
    "IPC": "precios de consumo, ",
    "IPVA": "precio del alquiler, ",
}
DESPUES = {
    "EOH": " en hoteles",
    "EOAC": " en campings",
    "EOAP": " en apartamentos turísticos",
    "EOTR": " en casas rurales",
    "EOA": " en albergues",
    "OAT": " en todo tipo de alojamientos",
    "TF": " en tren",
    "HPT": " en las hipotecas nuevas",
    "EH": " con una ejecución hipotecaria",
}
# Estos trozos completan al anterior y no llevan coma: «personas en paro desde hace dos años».
SIGUEN = re.compile(r"(?:en el sector|con contrato|por |desde |que |de madre|vendidas|a tiempo)")
NOMBRES_PROPIOS = (
    r"España|Unión|Europa|Europea|UE|Seguridad Social|Administración Pública|Resto del mundo|"
    r"Andalucía|Aragón|Asturias|Balears|Canarias|Cantabria|Castilla|Cataluña|Comunitat|Comunidad|"
    r"Extremadura|Galicia|Madrid|Murcia|Navarra|País Vasco|Rioja|Ceuta|Melilla|Barcelona|Valencia|"
    r"Sevilla|Zaragoza|Málaga|Marruecos|Rumanía|Colombia|Venezuela|Ecuador|Perú|Argentina|Italia|"
    r"Reino Unido|Francia|Alemania|Portugal|China|Ucrania|Estados Unidos"
)


def _minuscula(t: str) -> str:
    """Quita la mayúscula inicial, salvo en siglas, lugares y nombres propios."""
    if t[:2].isupper() or re.match(NOMBRES_PROPIOS, t):
        return t
    return t[:1].lower() + t[1:]


def _claro(trozo: str, operacion: str) -> str:
    for patron, texto in [*PROPIOS.get(operacion, []), *GLOSARIO]:
        if re.fullmatch(patron, trozo, re.I):
            return texto
    return _minuscula(trozo)


def _de_la_tabla(tabla: str) -> str:
    titulo = re.split(r"[\s,]+(?:por|según)\s", tabla.strip(". "))[0]
    return " ".join(_minuscula(p) for p in titulo.split())


def nombre_claro(serie: Serie) -> str:
    """Las partes del nombre traducidas; si no queda ninguna, el título de la tabla."""
    operacion, nombre = serie.tabla.operacion, serie.nombre
    if nombre.startswith("Total Nacional,"):
        nombre = nombre.replace(", ", ". ")
    # «II.Tumores» o «2. Hogares»: el número del capítulo no es parte del nombre.
    nombre = re.sub(r"\b[IVXL]+\.(?=\S)", "", limpiar(nombre))
    nombre = re.sub(r"^\d+\. ", "", nombre)
    partes = list(dict.fromkeys(p for t in trozos(nombre) if (p := _claro(t, operacion))))
    if not partes and operacion in ("IPV", "IPC", "IPVA"):
        return ANTES[operacion].strip(", ")
    if not partes:
        return _de_la_tabla(serie.tabla.tabla)
    # «Española. Nacimiento» -> «nacimientos de madre española».
    partes.sort(key=lambda p: bool(SIGUEN.match(p)))
    texto = partes[0]
    for p in partes[1:]:
        texto += f" {p}" if SIGUEN.match(p) else f", {p}"
    return ANTES.get(operacion, "") + texto + DESPUES.get(operacion, "")


def describir(
    serie: Serie,
    dato: Dato | None = None,
    cambio: Cambio | None = None,
    dicho: Dicho | None = None,
) -> str:
    """Lo que se enseña al dar a elegir: el nombre claro, de qué año es y de dónde sale."""
    nombre = nombre_claro(serie)
    partes = (nombre[:1].upper() + nombre[1:], serie.tabla.tabla, serie.tabla.nombre_operacion)
    if dato:  # el año sí, la cifra no: el usuario elegiría la que cuadra
        cuando = re.search(r"[0-9]{4}", dato.periodo)[0]
        if dicho and dicho.periodo:
            from .redactar import mes  # redactar importa este módulo

            cuando = mes(dato.periodo)
        partes = (partes[0], f"Dato de {cuando}".replace("de el ", "del "), *partes[1:])
    if cambio:
        inicio, fin = cambio.inicio[:4], cambio.fin[:4]
        if inicio == fin and "-" in cambio.fin or dicho and dicho.tramo:
            from .redactar import mes  # redactar importa este módulo

            inicio, fin = mes(cambio.inicio), mes(cambio.fin)
        tramo = f"De {inicio} a {fin}".replace("De el ", "Del ").replace(" a el ", " al ")
        partes = (partes[0], tramo, *partes[2:])
    return " | ".join(p.strip(". ") for p in partes)
