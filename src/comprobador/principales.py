"""Las series que más se citan cuando se comparan dos fechas.

El buscador las pierde: el INE tiene decenas de tablas de ocupados y el total queda detrás de los
detalles. Aquí van a mano y se ponen las primeras de la lista. No se saltan ningún control: el
modelo las puede descartar y el usuario elige.
"""

import re

from .buscar import Tabla
from .series import Dicho, Serie, es_de_otro_grupo

IPC = ("IPC", "Índice de Precios de Consumo (IPC)")
_EPA_EDAD = "Tasas de paro por distintos grupos de edad, sexo y comunidad autónoma"
_ACTIVOS = r"(?:personas|población) activas?\b"
EPA = ("EPA", "Encuesta de Población Activa (EPA)")
EAES = ("EAES", "Encuesta Anual de Estructura Salarial")
ECV = ("ECV", "Encuesta de Condiciones de Vida (ECV)")
# Patrón, código, nombre, operación, tabla, su número y unidad.
_EJECUCIONES = ("EH", "Estadística sobre Ejecuciones Hipotecarias")
CONCRETAS = [
    (
        r"aliment|comida|la compra (?:ha|sub|cuesta)|cesta de la compra",
        "IPC290811",
        "Nacional. Alimentos. Índice.",
        IPC,
        "Índices por comunidades autónomas de subgrupos",
        53458,
        "Índice",
    ),
    (
        r"\bluz\b|electricidad",
        "IPC291483",
        "Nacional. Electricidad. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"di[eé]sel|gas[oó]leo",
        "IPC291535",
        "Nacional. Gasóleo o diésel. Índice.",  # sin «diésel», el modelo no la reconoce
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bhuevos?\b",
        "IPC291439",
        "Nacional. Huevos. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bleche\b",
        "IPC291643",
        "Nacional. Leche entera. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bpatatas?\b",
        "IPC291715",
        "Nacional. Patatas y otros tubérculos. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\blegumbres?\b",
        "IPC291719",
        "Nacional. Legumbres secas. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\blegumbres?\b",
        "IPC291707",
        "Nacional. Legumbres verdes, frescas o refrigeradas. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bpan\b",
        "IPC291595",
        "Nacional. Pan y productos de panadería. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bcafé\b",
        "IPC291767",
        "Nacional. Café y sucedáneos de café. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"\bgasolina\b",
        "IPC291539",
        "Nacional. Gasolina. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"gas natural",
        "IPC291843",
        "Nacional. Gas natural. Índice.",
        IPC,
        "Índices nacionales de subclases ECOICOP ver.2",
        79184,
        "Índice",
    ),
    (
        r"viviend|\bpisos?\b|\bcasas?\b",
        "IPV1209",
        "Nacional. General. Índice.",
        ("IPV", "Índice de Precios de la Vivienda (IPV)"),
        "Índices por CCAA: general, vivienda nueva y de segunda mano",
        79563,
        "Índice",
    ),
    (
        r"salari|sueldo",
        "EAES417",
        "Ambos sexos. Total. Dato base. Total Nacional. Salario medio bruto.",
        EAES,
        "Sexo y nacionalidad",
        28202,
        "Euros",
    ),
    (
        r"ocupad[oa]s|\bempleos?\b|trabajadores|puestos de trabajo"
        r"|(?:gente|personas)(?: más)? trabajando",
        "EPA395871",
        "Ocupados. Total Nacional. Ambos sexos. Total. Valor absoluto.",
        EPA,
        "Ocupados por sexo y relación de parentesco con la persona de referencia",
        65111,
        "Personas",
    ),
    (
        r"(?:\bvend|\bventas?\b|compraventa).*(?:viviend|\bpisos?\b|\bcasas?\b)"
        r"|(?:viviend|\bpisos?\b|\bcasas?\b).*(?:\bvend|\bventas?\b|compraventa)",
        "ETDP1826",
        "Total Nacional. Viviendas. General. Compraventa. Número.",
        ("ETDP", "Estadística de Transmisión de Derechos de la Propiedad"),
        "Compraventa de viviendas según régimen y estado",
        6150,
        "Vivienda",
    ),
    (
        r"^(?!.*(?:inter[eé]s|\btipos?\b|importe|cuota|eur[ií]bor|ejecuci)).*\bhipotecas\b",
        "HPT34618",
        "Viviendas. Número de hipotecas. Total Nacional. Base nueva. Mensual.",
        ("HPT", "Estadística de Hipotecas"),
        "Hipotecas constituidas sobre el total de fincas por naturaleza de la finca",
        13896,
        "Hipotecas",
    ),
    (
        r"(?:comercio|ventas|comercios) (?:minorista|al por menor)|\bminoristas\b",
        "ICM3821",
        "Ventas del comercio minorista, sin contar la subida de precios. Índice.",
        ("ICM", "Índices de Comercio al por Menor"),
        "Índices por actividad",
        75807,
        "Índice",
    ),
    (
        r"(?:\bembarg|\bejecuci).*\bhabitual",
        "EH1296",
        "Viviendas habituales de particulares. Número.",
        _EJECUCIONES,
        "Viviendas habituales de personas físicas con ejecución hipotecaria. Total nacional",
        24468,
        "Vivienda",
    ),
    (
        r"^(?!.*(?:viviend|\bpisos?\b|\bcasas?\b)).*ejecuci\w+ hipotec",
        "EH99",
        "Pisos, locales, solares y demás fincas. Número.",
        _EJECUCIONES,
        "Ejecuciones hipotecarias iniciadas e inscritas en los registros de la propiedad",
        76198,
        "Finca",
    ),
    (
        r"^(?!.*habitual).*(?:\bembarg\w+ .*(?:viviend|\bpisos?\b|\bcasas?\b)|ejecuci\w+ hipotec)",
        "EH219",
        "Viviendas, habituales o no. Número.",
        _EJECUCIONES,
        "Viviendas con ejecución hipotecaria iniciada según estado de la vivienda",
        76199,
        "Vivienda",
    ),
    (
        r"^(?!.*habitual).*ejecuci\w+ hipotec",
        "EH1296",
        "Viviendas habituales de particulares. Número.",
        _EJECUCIONES,
        "Viviendas habituales de personas físicas con ejecución hipotecaria. Total nacional",
        24468,
        "Vivienda",
    ),
    (
        r"^(?!.*(?:residentes|extranjer|nacional|apartament|camping|rural|albergue)).*"
        r"(?:\bpernoctaciones|\bnoches de hotel)",
        "EOT25",
        "Nacional. Pernoctaciones. Total categorías. Total.",
        ("EOH", "Encuesta de Ocupación Hotelera"),
        "Viajeros y pernoctaciones por categorías",
        2009,
        "Pernoctaciones",
    ),
    (
        r"(?:\bcrea|\bconstitu|\bnuevas).*(?:\bempresas|\bsociedades)",
        "SM21483",
        "Sociedades Constituídas. Número de Sociedades. Total Nacional. Mercantiles.",
        ("SM", "Estadística de Sociedades Mercantiles"),
        "Sociedades constituidas, clasificadas por Comunidades, Ciudades Autónomas y Provincias, "
        "forma jurídica número y capital",
        6295,
        "Empresas",
    ),
    (
        r"^(?=.*(?:\bturistas\b|turismo (?:internacional|extranjero)))"
        r"(?=.*(?:\bgast|\bingres|\bdivisas))(?!.*(?:\bmedio|diari|al día|cada|estancia))",
        "FREG647",
        "Turista. Gasto total. Total Nacional.",
        ("EG", "Encuesta de Gasto Turístico"),
        "Gasto de los turistas internacionales según país de residencia",
        75715,
        "Euros",
    ),
    (
        r"^(?!.*(?:\bgast|\bingres|\bdivisas))"
        r".*(?:\bturistas\b(?! (?:nacional|español|residentes))"
        r"|\bvisitantes (?:internacional|extranjer))",
        "FREG651",
        "Turistas extranjeros. Turista. Total Nacional.",
        ("FR", "Estadística de Movimientos Turísticos en Fronteras (FRONTUR)"),
        "Número de visitantes según tipología",
        75721,
        "Personas",
    ),
    (
        r"\bpoblación (?:de españa |española |residente )?(?:ha |crec|aument|sub|baj)|habitantes"
        r"|\bresidentes\b",
        "ECP4961",
        "Total Nacional. Población residente. Todas las edades. Total.",
        ("ECP", "Estadística Continua de Población"),
        "Población residente por fecha, sexo, grupo de edad y nacionalidad",
        56936,
        "Personas",
    ),
    (
        r"^(?!.*(?:juvenil|jóvenes)).*(?:parad[oa]s\b|desemplead|\bparo\b|desempleo)",
        "EPA425308",
        "Parados. Total Nacional. Ambos sexos. Total. Valor absoluto.",
        EPA,
        "Parados por tiempo de búsqueda de empleo, sexo y según hayan o no trabajado antes",
        65235,
        "Personas",
    ),
    (
        r"^(?!.*(?:juvenil|jóvenes|mujer|hombre|extranjer|inmigr|migrant|españoles)).*"
        r"(?:\bparo\b|desempleo)",
        "EPA452434",
        "Tasa de paro de la población. Ambos sexos. Total Nacional. Total.",
        EPA,
        _EPA_EDAD,
        75803,
        "Porcentaje",
    ),
    (
        r"(?:\bparo\b|desempleo).*(?:juvenil|jóvenes)|(?:juvenil|jóvenes).*(?:\bparo\b|desempleo)",
        "EPA452436",
        "Tasa de paro de la población. Ambos sexos. Total Nacional. Menores de 25 años.",
        EPA,
        _EPA_EDAD,
        75803,
        "Porcentaje",
    ),
    (
        # El buscador solo daba la de «pobreza o exclusión», que es otra cifra.
        r"^(?!.*(?:exclusión|arope|infantil|niñ|menores|jóvenes|mayores|mujer|hombre|inquilin"
        r"|alquiler|trabajador|ocupad|parad|extranjer|severa|extrema|energétic))"
        r"(?=.*(?:tasa|riesgo) de pobreza)",
        "ECV4740",
        "Ambos sexos. Total. Total Nacional. Tasa de riesgo de pobreza. Base 2013.",
        ECV,
        "Tasa de riesgo de pobreza por edad y sexo.",
        9958,
        "Porcentaje",
    ),
    (
        _ACTIVOS,
        "EPA388851",
        "Activos. Total Nacional. Ambos sexos. Total. Total. Valor absoluto.",
        EPA,
        "Activos por nacionalidad, sexo y estado civil",
        65088,
        "Personas",
    ),
]
# Lo que se suma año a año: llegadas, nacionalidades, nacimientos y muertes.
_LLEGAN = (
    r"\b(?:entr(?:ad|[aoó]\b|aron)|lleg(?:ad|[aoó]\b|aron)|ven(?:id|ir)|vien|vin|met(?:id|i)|recib"
    r"|acog|inmigraciones)"
)
_MIGRACION = ("EMCR", "Estadística de Migraciones y Cambios de Residencia")
FLUJOS = [
    (
        "EM1770185",
        "Inmigraciones procedentes del extranjero.",
        "Inmigraciones procedentes del extranjero por año, sexo, edad, nacionalidad y nacimiento",
        69688,
        "EM1615436",
    ),
    (
        "EM2258843",
        "Saldo migratorio con el extranjero.",
        "Saldos por año, sexo, nacionalidad y tipo de saldo",
        69758,
        "EM1622396",
    ),
]
# Solo si la frase no habla de los precios de algo.
GENERAL = (
    r"\bprecios\b|\bipc\b|inflación|coste de la vida",
    "IPC290751",
    "Nacional. Índice general. Índice.",
    IPC,
    "Índice general nacional. Series desde enero de 1961",
    24077,
    "Índice",
)
# "Vivienda" aparece, pero no se habla de lo que cuesta comprarla.
NO_ES_PRECIO = (
    r"embarg|ejecuci|alquil|hipotec|constru|\bvend|\bventas?\b|\bcompraventa|turístic|vací|visad"
    r"|oferta"
)


# Datos sueltos que el buscador no encuentra con las palabras de la calle, o solo en versión anual.
_EPA_ORIGEN = "Tasas de paro por nacionalidad, sexo y comunidad autónoma"
_PARO = "Tasa de paro de la población. Ambos sexos. Total Nacional."
_CONTRATOS = "Asalariados por sexo y tipo de contrato o relación laboral"
_TODOS = (
    r"^(?!.*(?:mujer|hombre|jóvenes|juvenil|menores|extranjer|inmigra|públic|administraci|firmad))"
)
_TEMPORAL = r".*(?:\btemporalidad\b|(?:contratos?|empleos?|trabajador\w*|asalariad\w*) temporal)"
_INDEFINIDO = r".*\bindefinid[oa]s?\b"
SUELTAS = [
    # La temporalidad se cita con todos los asalariados o solo con los del sector privado, y son
    # cifras distintas: se ofrecen las dos.
    (
        rf"{_TODOS}(?!.*privad){_TEMPORAL}",
        ("EPA416256", "EPA641595", "EPA450652", "EPA665811"),
        "Asalariados. Total Nacional. Ambos sexos. Temporal: Total. Porcentaje.",
        EPA,
        _CONTRATOS,
        65194,
        "Porcentaje",
    ),
    (
        rf"{_TODOS}{_TEMPORAL}",
        ("EPA416340", "EPA666457"),
        "Asalariado sector privado. Total Nacional. Ambos sexos. Temporal: Total. Porcentaje.",
        EPA,
        "Asalariados del sector privado por sexo y tipo de contrato o relación laboral",
        65195,
        "Porcentaje",
    ),
    (
        rf"{_TODOS}(?!.*privad){_TEMPORAL}",
        ("EPA416255", "EPA450651", "EPA400159", "EPA716353"),
        "Asalariados. Total Nacional. Ambos sexos. Temporal: Total. Valor absoluto.",
        EPA,
        _CONTRATOS,
        65194,
        "Personas",
    ),
    (
        rf"{_TODOS}(?!.*privad){_INDEFINIDO}",
        ("EPA416249", "EPA450649", "EPA400155", "EPA716352"),
        "Asalariados. Total Nacional. Ambos sexos. De duración indefinida: Total. Valor absoluto.",
        EPA,
        _CONTRATOS,
        65194,
        "Personas",
    ),
    (
        rf"{_TODOS}(?!.*privad){_INDEFINIDO}",
        ("EPA416250", "EPA641589", "EPA450650"),
        "Asalariados. Total Nacional. Ambos sexos. De duración indefinida: Total. Porcentaje.",
        EPA,
        _CONTRATOS,
        65194,
        "Porcentaje",
    ),
    (
        r"(?=.*(?:\bparo\b|parad|desemple))(?=.*\bespañoles\b)",
        ("EPA453102", "EPA668192"),
        f"{_PARO} Española.",
        EPA,
        _EPA_ORIGEN,
        65336,
        "Porcentaje",
    ),
    (
        r"(?=.*(?:\bparo\b|parad|desemple))(?=.*(?:\bextranjer[oa]s\b|\binmigrantes|\bmigrantes))",
        ("EPA453103", "EPA668193"),
        f"{_PARO} Extranjera: Total.",
        EPA,
        _EPA_ORIGEN,
        65336,
        "Porcentaje",
    ),
    (
        r".*(?:\bparo\b|desempleo).*juvenil",
        ("EPA452436",),
        f"{_PARO} Menores de 25 años.",
        EPA,
        _EPA_EDAD,
        75803,
        "Porcentaje",
    ),
    (
        rf".*{_ACTIVOS}",
        ("EPA388851",),
        "Activos. Total Nacional. Ambos sexos. Total. Total. Valor absoluto.",
        EPA,
        "Activos por nacionalidad, sexo y estado civil",
        65088,
        "Personas",
    ),
    (
        r"\bvacantes\b|(?:puestos|empleos)\b.*(?:sin cubrir|no se cubren|vacíos|por cubrir)",
        ("ETCL2925",),
        "Puestos de trabajo vacantes. Total Nacional.",
        ("ETCL", "Encuesta Trimestral de Coste Laboral (ETCL)"),
        "Número de vacantes comunidad autónoma",
        6064,
        "Puestos",
    ),
    # «Pobre» puede ser las dos cosas, y se llevan más de diez puntos: se ofrecen las dos.
    (
        r"(?=.*(?:\binquilin|de alquiler\b))(?=.*\bpobre)(?!.*exclusión)",
        ("ECV6556",),
        "Alquiler a precio de mercado. Tasa de riesgo de pobreza.",
        ECV,
        "Tasa de riesgo de pobreza por régimen de tenencia de la vivienda",
        59960,
        "Porcentaje",
    ),
    # El INE sigue publicando la definición de 2020 junto a la actual, y no dan lo mismo.
    *(
        (
            r"(?=.*(?:\binquilin|de alquiler\b))(?=.*\bpobre)",
            (codigo,),
            "Alquiler a precio de mercado. Tasa de riesgo de pobreza o exclusión social (AROPE).",
            ECV,
            f"Riesgo de pobreza o exclusión social ({cual}) por régimen de tenencia de la vivienda",
            tabla,
            "Porcentaje",
        )
        for codigo, cual, tabla in (
            ("ECV8976", "definición actual, Europa 2030", 60263),
            ("ECV9064", "definición anterior, Europa 2020", 61790),
        )
    ),
    (
        rf"{_TODOS}.*(?:mediana (?:salarial|de (?:los )?(?:salario|sueldo))"
        r"|(?:salario|sueldo) median)",
        ("EAES738",),
        "Ambos sexos. Total Nacional. Dato base. Mediana.",
        EAES,
        "Medias y percentiles por sexo y CCAA",
        80180,
        "Euros",
    ),
    (
        rf"{_TODOS}.*(?:salario|sueldo) medio",
        ("EAES417",),
        "Ambos sexos. Total. Dato base. Total Nacional. Salario medio bruto.",
        EAES,
        "Sexo y nacionalidad",
        28202,
        "Euros",
    ),
]


# El empleo de un grupo. Sirven para un dato suelto y para comparar fechas. Quedan fuera las frases
# que juntan dos grupos («mujeres en la industria»): para eso, el buscador.
_OCUPADOS = (
    r"(?=.*(?:\bemple[oa]|ocupad[oa]s|trabaj|puestos))(?!.*(?:\bparo\b|parad[oa]s|desemple))"
)
_SEXO = r"(?!.*(?:mujer|hombre|jóvenes|juvenil|extranjer|inmigra|temporal|indefinid|salari|sueldo))"
_SECTORES = "Ocupados por sexo y sector económico. Valores absolutos"
_SIN_SECTOR = r"(?!.*(?:públic|privad|industri|construcci|agricultur|servicios))"
_RESTO = r"(?!.*(?:jóvenes|juvenil|extranjer|inmigra|temporal|indefinid|salari|sueldo))"
GRUPOS = [
    (
        rf"^{_OCUPADOS}{_SEXO}(?!.*privad)(?=.*(?:emple\w*|trabajador\w*|ocupad\w*|sector) públic)",
        "EPA399407",
        "Ocupados. Total Nacional. Ambos sexos. Asalariado sector público. Valor absoluto.",
        "Ocupados por sexo y tipo de sector (público o privado)",
        65183,
    ),
    (
        # El INE lo llama «asalariado», pero es todo lo que no es público: 22,85 − 3,74 millones.
        rf"^{_OCUPADOS}{_SEXO}(?!.*públic)(?=.*(?:emple\w*|trabajador\w*|ocupad\w*|sector) privad)",
        "EPA413946",
        "Ocupados. Sector privado, con autónomos.",
        "Ocupados por sexo y tipo de sector (público o privado)",
        65183,
    ),
    *(
        (
            rf"^{_OCUPADOS}{_SEXO}(?=.*{patron})",
            codigo,
            f"Total Nacional. Ocupados. Ambos sexos. {nombre}. Valor absoluto.",
            _SECTORES,
            65354,
        )
        for patron, codigo, nombre in (
            (r"(?:agricultura|sector agrari)", "EPA443051", "Agricultura"),
            (r"(?:\bindustria\b|sector industrial)", "EPA443052", "Industria"),
            (r"construcción", "EPA443053", "Construcción"),
            (r"sector servicios", "EPA443054", "Servicios"),
        )
    ),
    (
        r"(?:trabajador\w*|ocupad\w*|emplead\w*) (?:extranjer|inmigra|migrant)\w+"
        r"(?!.*(?:mujer|hombre|jóvenes|industri|construcci|agricultur|afiliad|cotiz))",
        "EPA442564",
        "Ocupados. Ambos sexos. Total Nacional. Extranjera: Total. Valor absoluto.",
        "Ocupados por nacionalidad, sexo y comunidad autónoma",
        65309,
    ),
    (
        rf"^{_OCUPADOS}{_RESTO}{_SIN_SECTOR}(?=.*\bmujeres\b)(?!.*\bhombres\b)",
        "EPA387960",
        "Total Nacional. Ocupados. Mujeres. Total. Valor absoluto.",
        "Ocupados por grupo de edad, sexo y comunidad autónoma. Valores absolutos",
        65302,
    ),
    (
        rf"^{_OCUPADOS}{_RESTO}{_SIN_SECTOR}(?=.*\bhombres\b)(?!.*\bmujeres\b)",
        "EPA387880",
        "Total Nacional. Ocupados. Hombres. Total. Valor absoluto.",
        "Ocupados por grupo de edad, sexo y comunidad autónoma. Valores absolutos",
        65302,
    ),
]


def _grupos(t: str) -> list[Serie]:
    return [
        Serie(
            codigo=codigo,
            nombre=nombre,
            tabla=Tabla(operacion=EPA[0], nombre_operacion=EPA[1], tabla=tabla, ids=[n]),
            unidad="Personas",
        )
        for patron, codigo, nombre, tabla, n in GRUPOS
        if re.search(patron, t)
    ]


def sueltas(frase: str, dicho: Dicho) -> list[Serie]:
    """Como `principales`, para frases con un solo dato."""
    if dicho.acumula or dicho.es_cambio:
        return []
    grupos = _grupos(frase.lower()) if dicho.unidad == "recuento" else []
    return grupos + [
        Serie(
            codigo=codigos[0],
            nombre=nombre,
            tabla=Tabla(operacion=op[0], nombre_operacion=op[1], tabla=tabla, ids=[n]),
            unidad=unidad,
            segura=op is not EAES,  # «2.000 euros» sin decir «al mes» no es un salario anual
        )
        for patron, codigos, nombre, op, tabla, n, unidad in SUELTAS
        if re.search(patron, frase.lower())
        and (dicho.unidad == "porcentaje") == (unidad == "Porcentaje")
    ]


# La cifra general de cada tema, como la usan las reglas fijas. Si a una frase solo le sobra una
# palabra que no conozco, se ofrece junto a lo que encuentre el buscador, sin saltarse su filtro.
_GENERALES = {
    "paro": ("EPA452434", f"{_PARO} Total.", EPA, _EPA_EDAD, 75803),
    "inflacion": (
        "IPC290750",
        "Nacional. Índice general. Variación anual.",
        IPC,
        "Índices nacionales: general y de grupos ECOICOP ver.2",
        76125,
    ),
    "pib": (
        "CNTR6654",
        "Producto interior bruto a precios de mercado. Variación anual. Volumen encadenado.",
        ("CNTR2010", "Contabilidad Nacional Trimestral de España"),
        "PIB pm Oferta (Indices de volumen encadenado)",
        67822,
    ),
    "vivienda": (
        "IPV1376",
        "Nacional. General. Variación anual.",
        ("IPV", "Índice de Precios de Vivienda (IPV)"),
        "Índices por CCAA: general, vivienda nueva y de segunda mano. Trimestrales",
        80270,
    ),
}


def general(tema: str | None, dicho: Dicho) -> list[Serie]:
    if tema not in _GENERALES or dicho.acumula or dicho.unidad != "porcentaje":
        return []
    if tema == "paro" and dicho.es_cambio:
        return []  # «el paro sube un 5 %» no es la tasa
    codigo, nombre, op, tabla, n = _GENERALES[tema]
    t = Tabla(operacion=op[0], nombre_operacion=op[1], tabla=tabla, ids=[n])
    return [Serie(codigo=codigo, nombre=nombre, tabla=t, unidad="Porcentaje")]


# Las otras copias de estas series: la misma cifra en otra tabla.
REPETIDAS = {codigo for fila in SUELTAS for codigo in fila[1][1:]} | {
    "FREG286",
    "FREG337",
    "FREG567",
    "FREG405",
    "FREG375",
    "ETDP3653",
    "ETDP3337",
}


def principales(frase: str) -> list[Serie]:
    t = frase.lower()
    filas = [f for f in CONCRETAS if re.search(f[0], t)]
    if re.search(NO_ES_PRECIO, t):
        filas = [f for f in filas if f[1] != "IPV1209"]
    elif not filas and re.search(GENERAL[0], t) and not re.search(r"precios? de(?:l| )", t):
        filas = [GENERAL]
    concretas = [
        Serie(
            codigo=codigo,
            nombre=nombre,
            tabla=Tabla(operacion=op[0], nombre_operacion=op[1], tabla=tabla, ids=[n]),
            unidad=unidad,
        )
        for _, codigo, nombre, op, tabla, n, unidad in filas
    ]
    concretas = [s for s in _grupos(t) + concretas if not es_de_otro_grupo(frase, s)]
    return concretas + (_llegadas() if _llegan_personas(t) else [])


def _llegan_personas(t: str) -> bool:
    return bool(
        re.search(_LLEGAN, t)
        and re.search(r"person|inmigr|extranjer|migrant|gente", t)
        and not re.search(r"turis|visitant|viajer|irregular|ilegal|patera|ceuta|melilla", t)
    )


def _llegadas() -> list[Serie]:
    """Las llegadas y el saldo: son cifras muy distintas y las frases no suelen decir cuál usan."""
    return [
        Serie(
            codigo=codigo,
            nombre=nombre,
            tabla=Tabla(
                operacion=_MIGRACION[0], nombre_operacion=_MIGRACION[1], tabla=tabla, ids=[n]
            ),
            anual=True,
            unidad="Migraciones",
            segura=True,
            anterior=anterior,
        )
        for codigo, nombre, tabla, n, anterior in FLUJOS
    ]
