"""Una vuelta de chat: leer, preguntar lo que falte, hacer la cuenta y citar la fuente."""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Literal, NamedTuple
from urllib.parse import urlencode

from pydantic import BaseModel

from . import ine, redactar
from .buscar import Tabla
from .eurostat import API, SERIES, DatoNoDisponible, Instantanea
from .extraer import Ficha, FichaRevisada, leer, normalizar, numero, quitar_inventos
from .fechas import INEEnFecha, datos_en_fecha, valida
from .modelos import (
    EXISTENCIAS,
    PORCENTAJES,
    RECUENTOS,
    Afirmacion,
    Indicador,
    Operador,
    Punto,
    Veredicto,
)
from .redactar import NOMBRES, Dice
from .series import INE, Resultado
from .verificar import comprobar_variacion, se_cumple

OPERADORES = {
    "mas_de": Operador.MAYOR,
    "menos_de": Operador.MENOR,
    "exacta": Operador.APROX,
}

# El PIB se revisa durante años. Si la cifra se queda a menos de estos puntos del dato actual, pudo
# ser cierta al publicarse: no se llama falsa. Es un criterio prudente, no un dato oficial.
MARGEN_REVISION = {"anual": Decimal("1.0"), "trimestral": Decimal("0.5")}
# El INE adelanta el IPC a fin de mes y lo corrige dos semanas después: puede cambiar una décima.
MARGEN_ADELANTO = Decimal("0.1")
# Temas sin serie propia que sí se pueden buscar en las tablas del INE.
CON_TABLAS = {"salarios o pensiones", "un grupo de población", "un tipo de vivienda"}
SENTIDOS = {"mayor": Operador.MAYOR, "menor": Operador.MENOR, "igual": Operador.APROX}


class Mensaje(BaseModel):
    de: Literal["usuario", "chat"]
    texto: str


class Respuesta(BaseModel):
    tipo: Literal["pregunta", "veredicto", "confirmar", "partes"]
    texto: str
    veredicto: Veredicto | None = None
    posible_revision: bool = False
    cuenta: str | None = None  # la comprobación exacta, para auditarla; la página no la enseña
    supuestos: list[str] = []
    fuentes: list[dict[str, str]] = []
    pasos: list[str] = []
    opciones: list[str] = []  # series entre las que elegir, o las partes de la frase
    hilo: str | None = None  # comprobación que espera esa elección
    dato: float | None = None  # el valor oficial de la serie elegida por el agente
    lectura: str | None = None  # qué ha comparado una regla fija; hay que confirmarlo antes
    rechazo: str = "Ninguna"  # lo que dice el botón de no aceptar


ES_ESO = "Esto es lo que voy a comparar. ¿Es lo que dice tu frase?"
NO_ES_ESO = (
    "Entonces no la juzgo. Escríbela otra vez diciendo de qué año es y qué mide la cifra, "
    "y lo intento de nuevo."
)


def pedir_confirmacion(r: Respuesta, hilo: str) -> Respuesta:
    """Lo que se enseña en vez del veredicto: qué se compara, sin el dato ni si se cumple."""
    return Respuesta(
        tipo="confirmar", texto=ES_ESO, opciones=[r.lectura], hilo=hilo, rechazo="No, es otra cosa"
    )


# Sin el agente no hay grafo que se pare: los veredictos por confirmar esperan aquí.
_en_espera: dict[str, Respuesta] = {}
MAX_EN_ESPERA = 100


def confirmar(hilo: str, opcion: int) -> Respuesta:
    """El veredicto que esperaba. KeyError si ya no existe o la opción no es válida."""
    if opcion not in (0, 1):
        raise KeyError(hilo)
    r = _en_espera.pop(hilo)
    return r if opcion else _no(NO_ES_ESO)


def _no(texto: str) -> Respuesta:
    return Respuesta(tipo="veredicto", veredicto=Veredicto.NO_COMPROBABLE, texto=texto)


def _fuentes(indicador: Indicador, punto: Punto) -> list[dict[str, str]]:
    if indicador in PORCENTAJES:
        partes = (PORCENTAJES[indicador], Indicador.POBLACION)
        return [x for i in partes for x in _fuentes(i, punto)]
    if punto.periodo or indicador in RECUENTOS:
        codigo, nombre = ine.SERIES[indicador, punto.variacion]
        url = f"https://www.ine.es/consul/serie.do?s={codigo}&nult=40"
        return [{"nombre": f"INE, {nombre} ({codigo})", "url": url}]
    conjunto, filtros = SERIES[indicador]
    tabla = f"https://ec.europa.eu/eurostat/databrowser/view/{conjunto}/default/table?lang=en"
    q = urlencode({"format": "JSON", "geo": punto.geo, "sinceTimePeriod": "2019", **filtros})
    return [
        {"nombre": f"Eurostat, tabla {conjunto}", "url": tabla},
        {"nombre": f"Serie exacta de {NOMBRES[punto.geo]} (JSON)", "url": f"{API}/{conjunto}?{q}"},
    ]


def preparar(mensajes: list[Mensaje]) -> tuple[str, str]:
    """La conversación para el modelo y, aparte, solo lo que ha escrito el usuario."""
    papeles = ["Titular"] + ["Respuesta" if m.de == "usuario" else "Pregunta" for m in mensajes[1:]]
    conversacion = "\n".join(
        f"{papel}: {normalizar(m.texto)}" for papel, m in zip(papeles, mensajes, strict=True)
    )
    return conversacion, " ".join(m.texto for m in mensajes if m.de == "usuario")


def responder(
    mensajes: list[Mensaje],
    datos: Instantanea,
    lector: Callable[[str], Ficha] = leer,
    fecha: date | None = None,
    ine: INE | None = None,
) -> Respuesta:
    """Solo con las series fijas. El agente añade la búsqueda en las tablas del INE."""
    conversacion, dicho = preparar(mensajes)
    if fecha := valida(fecha):
        datos = datos_en_fecha(datos, INEEnFecha(ine or INE(), fecha))
    r = con_fecha(juzgar(quitar_inventos(lector(conversacion), dicho), datos), fecha)
    if not r.lectura:
        return r
    hilo = uuid.uuid4().hex
    while len(_en_espera) >= MAX_EN_ESPERA:
        del _en_espera[next(iter(_en_espera))]
    _en_espera[hilo] = r
    return pedir_confirmacion(r, hilo)


def con_fecha(r: Respuesta, fecha: date | None) -> Respuesta:
    """Avisa de qué datos se han usado, si la respuesta enseña alguno."""
    if fecha is None or not r.cuenta:
        return r
    aviso = (
        f"Uso lo que estaba publicado el {redactar.dia(fecha)}, cuando se dijo. Si una cifra se "
        "corrigió después, uso la corregida."
    )
    return r.model_copy(update={"supuestos": [*r.supuestos, aviso]})


def con_serie(r: Resultado) -> Respuesta:
    serie, dato = r.serie, r.dato
    valor = f"{dato.valor:,.2f}".rstrip("0").rstrip(".")
    valor = valor.replace(",", " ").replace(".", ",")
    veredicto = {
        True: Veredicto.CORRECTO,
        False: Veredicto.FALSO,
        None: Veredicto.NO_COMPROBABLE,
    }[r.se_cumple]
    return Respuesta(
        tipo="veredicto",
        veredicto=veredicto,
        texto=redactar.de_serie(r),
        dato=float(dato.valor),
        cuenta=_operacion(r) or f"{serie.nombre} {dato.periodo}: {valor} ({dato.unidad.lower()})",
        supuestos=["Has elegido tú la serie."],
        fuentes=[
            {"nombre": f"INE, {serie.tabla.tabla} ({serie.codigo})", "url": serie.url},
            {"nombre": f"Tabla completa: {serie.tabla.nombre_operacion}", "url": serie.tabla.url},
        ],
    )


def _operacion(r: Resultado) -> str:
    """La cuenta que da el cambio entre dos fechas."""
    if not (c := r.cambio):
        return ""
    a, b = redactar.cifra(c.valor_inicio), redactar.cifra(c.valor_fin)
    if c.cuenta == "suma":
        que = "" if "-" in c.fin else "los años "
        return f"{r.serie.nombre} Suma de {que}{c.inicio} a {c.fin} = {redactar.cifra(c.alto)}"
    if c.cuenta == "diferencia":
        total = redactar.cifra(c.valor_fin - c.valor_inicio)
        return f"{r.serie.nombre} De {c.inicio} a {c.fin}: {b} − {a} = {total}"
    return (
        f"{r.serie.nombre} De {c.inicio} a {c.fin}: "
        f"({b} / {a} − 1) × 100 = {redactar.cifra(r.dato.valor)} %"
    )


def con_tablas(r: Respuesta, tablas: list[Tabla], buscado: bool = False) -> Respuesta:
    """Sin serie no hay veredicto, pero se puede decir dónde mirar."""
    if not tablas:
        return r
    return r.model_copy(
        update={
            "texto": (
                "No encuentro en el INE un dato que mida justo eso; puede que lo publique otro "
                "organismo. Estas tablas son las más parecidas y podrían ayudar:"
                if buscado
                else "Todavía no sé comprobar esa frase. Estas tablas del INE podrían ayudar:"
            ),
            "fuentes": [
                {"nombre": f"{t.nombre_operacion}: {t.tabla}", "url": t.url} for t in tablas
            ],
        }
    )


def juzgar(f: FichaRevisada, datos: Instantanea) -> Respuesta:
    if f.detalle:
        return _no(f"Solo tengo las series generales y la frase habla de {f.detalle}.")
    if f.tema_dudoso:
        raras = " ni ".join(f"«{p}»" for p in f.sin_reconocer[:3])
        return _no(f"No entiendo {raras} y puede cambiar lo que mide la cifra. Prueba sin eso.")
    if f.indicador == "otro":
        return _no("Por ahora compruebo paro, inflación, PIB, vivienda, población y migraciones.")
    if f.forma == "otra":
        return _no("Los datos anuales no bastan para confirmar ni desmentir esa afirmación.")
    if "otro" in (f.pais, f.pais_ref):
        return _no("Por ahora solo tengo datos de España, Alemania, Francia y la UE.")
    if f.indicador == "paro" and f.medida_paro == "personas":
        return _no("Tengo la tasa de paro, pero todavía no el número de parados.")

    if f.periodo and {f.pais, f.pais_ref} - {"ES", None}:
        return _no("Los datos mensuales y trimestrales que tengo son solo de España.")
    supuestos = []
    if f.pais is None:
        f = f.model_copy(update={"pais": "ES"})
        supuestos.append("Entiendo que hablas de España.")

    n, inicial = numero(f.cifra), numero(f.cifra_ref)
    # "Del X al Y" son dos cifras de dos años: hay que comprobar ambas.
    del_al = n is not None and inicial is not None
    sin_cifra = n is None and f.sentido is not None
    relacion = (f.forma == "relacion" or sin_cifra) and not del_al
    entre_paises = (relacion or del_al) and f.pais_ref not in (None, f.pais)
    if f.ya_es_variacion and not del_al and not entre_paises and f.unidad != "veces":
        if f.anio_ref and f.periodo is None and (f.anio is None or f.anio - f.anio_ref != 1):
            return _no("Todavía no acumulo variaciones de varios años; prueba con un solo año.")
        relacion = False
        if n is None and f.sentido in ("mayor", "menor"):
            n = Decimal(0)
            f = f.model_copy(
                update={"precision": {"mayor": "mas_de", "menor": "menos_de"}[f.sentido]}
            )
        elif n is None and f.sentido == "igual":
            n = Decimal(0)
        elif n is not None and f.sentido == "mayor":
            n = abs(n)
        elif n is not None and f.sentido == "menor":
            n = -abs(n)
            # "Cayó más de un 5 %" es una variación por debajo de -5.
            giro = {"mas_de": "menos_de", "menos_de": "mas_de"}
            f = f.model_copy(update={"precision": giro.get(f.precision, "exacta")})
    if entre_paises and f.ya_es_variacion and f.es_caida and f.sentido in ("mayor", "menor"):
        # Caer menos es tener una variación más alta, y al revés.
        f = f.model_copy(update={"sentido": "menor" if f.sentido == "mayor" else "mayor"})
        n = -abs(n) if n is not None and f.unidad != "veces" else n
    faltan = []
    compara = (del_al or relacion) and not entre_paises
    vale_lo_ultimo = (
        f.ultimo_anio or f.anio_ref or ((f.reciente or f.ya_es_variacion) and not compara)
    )
    if f.anio is None and (f.periodo or not vale_lo_ultimo):
        faltan.append("¿De qué año a qué año?" if compara else "¿De qué año?")
    if not relacion and n is None:
        faltan.append("¿Qué cifra quieres comprobar?")
    if relacion and n is None and f.sentido is None:
        faltan.append("¿Dice que sube, que baja o que es igual?")
    pct = f.unidad == "porcentaje" and n is not None
    if f.indicador == "paro" and f.medida_paro is None and relacion and pct:
        faltan.append("¿Es la tasa de paro o el número de parados?")
    if faltan:
        return Respuesta(tipo="pregunta", texto=" ".join(faltan))
    # "Creció un 3 % en 2024 tras un 0,8 % en el cuarto trimestre": cada cifra es de un periodo.
    if f.sobra_texto or (del_al and f.periodo and f.ya_es_variacion):
        return _no("Veo más de una afirmación y no puedo comprobarlas juntas. Prueba una a una.")

    if f.indicador == "paro" and f.medida_paro is None:
        supuestos.append("Entiendo que hablas de la tasa de paro.")

    opciones, resultados, falta = [], [], None
    try:
        opciones = _interpretaciones(f, n, relacion, datos)
    except DatoNoDisponible as e:
        falta = e
    if f.anio is None and opciones:
        supuestos.append("Uso el último dato disponible.")
    for indicador, sujeto, nombre in opciones:
        try:
            resultados.append(_cuenta(f, datos, indicador, sujeto, nombre, n, inicial, relacion))
        except DatoNoDisponible as e:
            falta = falta or e
    if not resultados:
        return _no("No tengo el dato de esa fecha o ese país en mi copia de Eurostat y el INE.")
    lectura = _lectura(resultados, relacion)
    # Si el titular admite dos lecturas, basta con que una se cumpla, pero se dice cuál.
    buenos = [r for r in resultados if r.ok] or resultados
    ok = buenos[0].ok
    if ok:
        buenos = buenos[:1]
    if len(opciones) > 1:
        leidas = " y ".join(r.nombre for r in buenos)
        supuestos.append(f"Se cumple tomando {leidas}." if ok else f"He probado {leidas}.")
        if ok:
            supuestos += [
                f"No se cumple con {r.nombre}: {r.hechos}." for r in resultados if not r.ok
            ]
    for r in buenos:
        supuestos += [x for x in r.supuestos if x not in supuestos]
    fuentes = []
    for r in buenos:
        fuentes += [x for p in r.puntos for x in _fuentes(r.indicador, p) if x not in fuentes]
    if not ok and f.indicador == "pib" and not relacion and inicial is None:
        # Solo cuentan las lecturas que tenían dato.
        sujetos = [r.puntos[0] for r in resultados]
        if any(
            abs(datos.dato(Indicador.PIB, p) - n) < MARGEN_REVISION[p.variacion] for p in sujetos
        ):
            actual = _redactar(buenos).replace("no se cumple", "no coincide")
            return Respuesta(
                tipo="veredicto",
                veredicto=Veredicto.NO_COMPROBABLE,
                posible_revision=True,
                lectura=lectura,
                texto=f"{actual} Pero el PIB se revisa: la cifra pudo ser correcta al "
                "publicarse, y no guardo los datos de entonces.",
                cuenta="; ".join(r.cuenta for r in buenos),
                supuestos=supuestos,
                fuentes=fuentes,
            )
    if not ok and f.indicador == "inflacion" and not relacion and inicial is None:
        if duda := _duda_del_ipc(f, n, resultados[0], datos):
            return Respuesta(
                tipo="veredicto",
                veredicto=Veredicto.NO_COMPROBABLE,
                posible_revision=True,
                lectura=lectura,
                texto=f"{_redactar(buenos).replace('no se cumple', 'no coincide')} {duda}",
                cuenta="; ".join(r.cuenta for r in buenos),
                supuestos=supuestos,
                fuentes=fuentes,
            )
    return Respuesta(
        tipo="veredicto",
        lectura=lectura,
        veredicto=Veredicto.CORRECTO if ok else Veredicto.FALSO,
        texto=_redactar(buenos),
        cuenta="; ".join(r.cuenta for r in buenos),
        supuestos=supuestos,
        fuentes=fuentes,
    )


def _duda_del_ipc(f: FichaRevisada, n: Decimal, r: "Cuenta", datos: Instantanea) -> str:
    """Por qué una cifra del IPC que no cuadra podría no ser falsa. Vacío si no hay motivo."""
    punto = r.puntos[0]
    if not (punto.periodo or "").startswith("M"):
        return ""
    if abs(datos.dato(r.indicador, punto) - n) <= MARGEN_ADELANTO:
        return (
            "Pero solo hay una décima de diferencia: el INE adelanta el dato a fin de mes y luego "
            "lo corrige, y no guardo el adelanto."
        )
    if f.periodo and f.variacion is None and abs(n) < 2:
        return "Pero la frase puede hablar de lo que cambió solo ese mes, y ese dato no lo tengo."
    return ""


Opcion = tuple[Indicador, Punto, str]


class Cuenta(NamedTuple):
    ok: bool
    cuenta: str
    hechos: str  # los datos oficiales, en una frase
    conclusion: str
    supuestos: list[str]
    puntos: list[Punto]
    nombre: str
    indicador: Indicador


def _lectura(cuentas: list[Cuenta], compara: bool) -> str:
    """Todas las lecturas que se han probado, no solo la que se cumple: decirlo sería una pista."""
    leidas = [redactar.lectura(c.indicador, c.puntos, compara) for c in cuentas]
    que, cuando = (" o ".join(dict.fromkeys(x)) for x in zip(*leidas, strict=True))
    fuente = redactar.fuente(cuentas[0].indicador, cuentas[0].puntos[0])
    return f"{que} | {cuando} | {fuente.removeprefix('el ')}"


def _redactar(cuentas: list[Cuenta]) -> str:
    fuente = redactar.fuente(cuentas[0].indicador, cuentas[0].puntos[0])
    if len({c.conclusion for c in cuentas}) == 1:
        hechos = list(dict.fromkeys(c.hechos for c in cuentas))
        return f"Según {fuente}, {' y '.join(hechos)}. {cuentas[0].conclusion}"
    partes = [f"{c.hechos}. {c.conclusion}" for c in cuentas]
    resto = [p[0].upper() + p[1:] for p in partes[1:]]
    return " ".join([f"Según {fuente}, {partes[0]}", *resto])


def _interpretaciones(
    f: FichaRevisada, n: Decimal | None, relacion: bool, datos: Instantanea
) -> list[Opcion]:
    """Las lecturas posibles de la frase: qué serie y qué fecha."""
    if f.indicador != "extranjeros":
        return _fechas(f, Indicador(f.indicador), n, relacion, datos)
    pct = f.porcentaje and not relacion
    nacionalidad = Indicador.PCT_EXTRANJEROS if pct else Indicador.EXTRANJEROS
    nacimiento = Indicador.PCT_NACIDOS_FUERA if pct else Indicador.NACIDOS_FUERA
    lecturas = [
        (nacionalidad, "personas con nacionalidad extranjera", "nacionalidad"),
        (nacimiento, "personas nacidas en el extranjero", "nacimiento"),
    ]
    return [
        (i, punto, f"{nombre}, {cuando}" if cuando else nombre)
        for indicador, nombre, origen in lecturas
        if f.origen in (None, origen)
        for i, punto, cuando in _fechas(f, indicador, n, relacion, datos)
    ]


def _fechas(
    f: FichaRevisada, i: Indicador, n: Decimal | None, relacion: bool, datos: Instantanea
) -> list[Opcion]:
    if f.anio is None:
        base = datos.ultimo(PORCENTAJES.get(i, i), f.pais)
        if not f.ultimo_anio or not base.periodo or i in EXISTENCIAS or i in PORCENTAJES:
            return [(i, base, "")]
        # "En el último año" puede ser el dato más reciente o el último año completo.
        anual = Punto(geo=f.pais, anio=base.anio - 1)
        return [(i, base, "el último dato"), (i, anual, "el último año completo")]
    base = Punto(geo=f.pais, anio=f.anio, periodo=f.periodo)
    if i in EXISTENCIAS or i in PORCENTAJES:
        if f.periodo:
            return [(i, base, "")]
        enero = base.model_copy(update={"periodo": "T1"})
        if relacion and f.anio_ref is None:
            # Crecer "en 2025" es la diferencia entre el 1 de enero de 2026 y el de 2025.
            return [(i, enero.model_copy(update={"anio": f.anio + 1}), "")]
        if f.anio_ref is not None:
            return [(i, enero, "")]
        octubre = base.model_copy(update={"periodo": "T4"})
        return [(i, enero, "el 1 de enero"), (i, octubre, "el 1 de octubre")]
    trimestral = base.model_copy(update={"variacion": "trimestral"})
    if i == Indicador.PIB and f.periodo:
        if f.variacion == "anual":
            return [(i, base, "la variación anual")]
        if f.variacion == "trimestral" or n is None or n == 0:
            return [(i, trimestral, "la variación trimestral")]
        return [(i, trimestral, "la variación trimestral"), (i, base, "la variación anual")]
    cierra = i in (Indicador.PARO, Indicador.INFLACION, Indicador.VIVIENDA)
    if f.cierre and f.periodo is None and f.pais == "ES" and cierra:
        final = base.model_copy(update={"periodo": "M12" if i == Indicador.INFLACION else "T4"})
        return [(i, final, "el último dato del año"), (i, base, "la media del año")]
    return [(i, base, "")]


def _cuenta(
    f: FichaRevisada,
    datos: Instantanea,
    indicador: Indicador,
    sujeto: Punto,
    nombre: str,
    n: Decimal | None,
    inicial: Decimal | None,
    relacion: bool,
) -> Cuenta:
    entre_paises = f.pais_ref not in (None, f.pais)
    supuestos = []
    if relacion or inicial is not None:
        if entre_paises:
            ref = sujeto.model_copy(update={"geo": f.pais_ref, "anio": f.anio_ref or sujeto.anio})
        elif f.anio_ref is not None:
            ref = sujeto.model_copy(update={"anio": f.anio_ref})
            if indicador in EXISTENCIAS and f.anio is None:
                # Antes de 2021 la población solo se publica en enero y julio.
                ref = ref.model_copy(update={"periodo": "T1"})
                supuestos.append(f"Cuento desde el 1 de enero de {f.anio_ref}.")
        elif sujeto.periodo and (
            f.variacion == "anual" or f.anio is None or indicador in EXISTENCIAS
        ):
            ref = sujeto.model_copy(update={"anio": sujeto.anio - 1})
            supuestos.append(f"Comparo con un año antes, {redactar.fecha(ref, indicador)}.")
        else:
            ref = sujeto.anterior()
            supuestos.append(f"Comparo con el periodo anterior, {redactar.fecha(ref, indicador)}.")

    def dar(puntos: list[Punto], *partes: tuple[bool, str, Dice]) -> Cuenta:
        """Junta una o dos comprobaciones: tienen que cumplirse todas."""
        ok = all(p[0] for p in partes)
        return Cuenta(
            ok=ok,
            cuenta="; ".join(p[1] for p in partes),
            hechos=redactar.hechos(indicador, [(p, datos.dato(indicador, p)) for p in puntos]),
            conclusion=redactar.concluir(ok, *(p[2] for p in partes)),
            supuestos=supuestos,
            puntos=puntos,
            nombre=nombre,
            indicador=indicador,
        )

    def nivel(punto: Punto, valor: Decimal, operador: Operador) -> tuple[bool, str, Dice]:
        a = Afirmacion(
            indicador=indicador,
            sujeto=punto,
            operador=operador,
            valor=valor,
            aproximada=f.aproximada,
        )
        real = datos.dato(indicador, punto)
        return *se_cumple(a, datos), redactar.frente_a_cifra(
            indicador, real, valor, operador, f.aproximada
        )

    def frente_a_ref(operador: Operador, factor: Decimal = Decimal(1)) -> tuple[bool, str, Dice]:
        a = Afirmacion(
            indicador=indicador, sujeto=sujeto, operador=operador, referencia=ref, factor=factor
        )
        real, otro = datos.dato(indicador, sujeto), datos.dato(indicador, ref)
        dice = redactar.frente_a_otro(indicador, sujeto, ref, real, otro, operador, factor)
        return *se_cumple(a, datos), dice

    operador = OPERADORES[f.precision]
    if inicial is not None:
        return dar([ref, sujeto], nivel(ref, inicial, operador), nivel(sujeto, n, operador))
    if not relacion:
        return dar([sujeto], nivel(sujeto, n, operador))
    if n is None:
        return dar([sujeto, ref], frente_a_ref(SENTIDOS[f.sentido]))
    if f.unidad not in ("porcentaje", "puntos"):
        return dar([sujeto, ref], frente_a_ref(operador, n))
    if entre_paises and f.unidad == "porcentaje" and indicador != Indicador.PARO and f.sentido:
        # "Subió un 8 %, menos que en la UE" afirma dos cosas: la cifra y la comparación.
        return dar([sujeto, ref], nivel(sujeto, n, operador), frente_a_ref(SENTIDOS[f.sentido]))
    real, otro = datos.dato(indicador, sujeto), datos.dato(indicador, ref)
    dicho = -abs(n) if f.sentido == "menor" else abs(n)
    unidad = "personas" if f.unidad == "puntos" and indicador in RECUENTOS else f.unidad
    ok, cuenta = comprobar_variacion(real, otro, dicho, unidad, operador)
    cuenta = (
        f"{indicador.value}: {sujeto.geo} {sujeto.fecha} frente a {ref.geo} {ref.fecha}. {cuenta}"
    )
    dice = redactar.frente_a_cambio(real, otro, dicho, unidad, operador, entre_paises)
    return dar([sujeto, ref], (ok, cuenta, dice))
