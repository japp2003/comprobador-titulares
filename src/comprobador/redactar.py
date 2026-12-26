"""Escribe el resultado en frases normales.

Son plantillas, no el LLM: así la respuesta no puede decir una cifra que no esté en los datos.
"""

import re
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from .modelos import EXISTENCIAS, PORCENTAJES, RECUENTOS, Indicador, Operador, Punto
from .nombres import nombre_claro
from .series import Resultado, clase

NOMBRES = {"ES": "España", "EU27_2020": "la UE", "DE": "Alemania", "FR": "Francia"}
MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
TRIMESTRES = ("primer", "segundo", "tercer", "cuarto")
PRIMER_DIA = ("enero", "abril", "julio", "octubre")
MAS_MENOS = {Operador.MAYOR: "más de ", Operador.MENOR: "menos de ", Operador.APROX: ""}
VECES = {Decimal("0.5"): "la mitad", Decimal(2): "el doble", Decimal(3): "el triple"}
LLEGADAS = "EM1770185"
SIN_NOMBRE = {"", "número", "unidades", "---", "tasas"}


def cifra(n: Decimal) -> str:
    """1234567.8 -> 1.234.567,8, y 24800000 -> 24,8 millones."""
    if abs(n) >= 10**6 and n % 10**5 == 0:
        millones = n / 10**6
        return f"{cifra(millones)} {'millón' if abs(millones) == 1 else 'millones'}"
    # Con cuatro cifras no se pone punto: 1815, pero 18.150.
    texto = f"{n:,.2f}" if abs(n) >= 10**4 else f"{n:.2f}"
    texto = texto.rstrip("0").rstrip(".")
    return texto.translate(str.maketrans(",.", ".,")).replace("-", "−")


def con_unidad(n: Decimal, unidad: str) -> str:
    texto = cifra(n)
    if unidad == "%":
        return f"{texto} %"
    if unidad == "personas" and abs(n) == 1:
        return f"{texto} persona"
    return f"{texto} de {unidad}" if texto.endswith(("millón", "millones")) else f"{texto} {unidad}"


def fecha(p: Punto, i: Indicador) -> str:
    if p.periodo is None:
        return f"en {p.anio}"
    n = int(p.periodo[1:]) - 1
    if i in EXISTENCIAS or i in PORCENTAJES:
        return f"el 1 de {PRIMER_DIA[n]} de {p.anio}"
    if p.periodo[0] == "M":
        return f"en {MESES[n]} de {p.anio}"
    return f"en el {TRIMESTRES[n]} trimestre de {p.anio}"


def dia(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _variacion(v: Decimal, sube: str, baja: str) -> str:
    return f"{sube if v > 0 else baja} un {cifra(abs(v))} %" if v else "no variaron"


def hecho(i: Indicador, p: Punto, v: Decimal) -> str:
    """El dato oficial en una frase: «en 2024 nacieron 318.005 niños en España»."""
    donde, cuando = NOMBRES[p.geo], fecha(p, i)
    personas = con_unidad(abs(v), "personas")
    # Un dato mensual o trimestral compara con un año antes o con el periodo previo.
    frente = ""
    if p.periodo:
        frente = (
            " frente al trimestre anterior"
            if p.variacion == "trimestral"
            else " frente a un año antes"
        )
    match i:
        case Indicador.PARO:
            que = f"la tasa de paro de {donde} fue del {cifra(v)} %"
        case Indicador.INFLACION:
            que = f"los precios {_variacion(v, 'subieron', 'bajaron')} en {donde}{frente}"
        case Indicador.VIVIENDA:
            que = f"los precios de la vivienda {_variacion(v, 'subieron', 'bajaron')} en {donde}"
            que += frente
        case Indicador.PIB:
            cambio = _variacion(v, "creció", "cayó") if v else "no varió"
            que = f"el PIB de {donde} {cambio}{frente}"
        case Indicador.POBLACION:
            que = f"vivían {personas} en {donde}"
        case Indicador.EXTRANJEROS:
            que = f"vivían en {donde} {personas} de nacionalidad extranjera"
        case Indicador.NACIDOS_FUERA:
            que = f"vivían en {donde} {personas} nacidas en el extranjero"
        case Indicador.PCT_EXTRANJEROS:
            que = f"el {cifra(v)} % de la población de {donde} tenía nacionalidad extranjera"
        case Indicador.PCT_NACIDOS_FUERA:
            que = f"el {cifra(v)} % de la población de {donde} había nacido en el extranjero"
        case Indicador.INMIGRACION:
            que = f"llegaron a {donde} {personas} desde el extranjero"
        case Indicador.SALDO_MIGRATORIO if v < 0:
            que = f"se fueron de {donde} {personas} más de las que llegaron"
        case Indicador.SALDO_MIGRATORIO:
            que = f"llegaron a {donde} {personas} más de las que se fueron"
        case Indicador.NACIMIENTOS:
            que = f"nacieron {con_unidad(v, 'niños')} en {donde}"
        case Indicador.DEFUNCIONES:
            que = f"murieron {personas} en {donde}"
    return f"{cuando} {que}"


def fuente(i: Indicador, p: Punto) -> str:
    return "el INE" if p.periodo or i in RECUENTOS or i in PORCENTAJES else "Eurostat"


MIDE = {
    Indicador.PARO: "Tasa de paro",
    Indicador.INFLACION: "Inflación: cuánto suben los precios en un año",
    Indicador.VIVIENDA: "Cuánto sube la vivienda en un año",
    Indicador.PIB: "Crecimiento del PIB",
    Indicador.POBLACION: "Habitantes, de cualquier nacionalidad",
    Indicador.EXTRANJEROS: "Personas con nacionalidad extranjera",
    Indicador.NACIDOS_FUERA: "Personas nacidas en el extranjero",
    Indicador.PCT_EXTRANJEROS: "Porcentaje de población con nacionalidad extranjera",
    Indicador.PCT_NACIDOS_FUERA: "Porcentaje de población nacida en el extranjero",
    Indicador.INMIGRACION: "Todas las llegadas desde el extranjero",
    Indicador.SALDO_MIGRATORIO: "Llegadas menos salidas al extranjero",
    Indicador.NACIMIENTOS: "Nacimientos",
    Indicador.DEFUNCIONES: "Defunciones",
}
# Comparar dos tasas no es acumular: «la inflación ha subido un 22 % desde 2018» suele querer decir
# los precios, y aquí se tiene que ver la diferencia.
CAMBIA = {
    Indicador.INFLACION: "Cuánto cambia la inflación, no cuánto han subido los precios",
    Indicador.VIVIENDA: "Cuánto cambia el ritmo al que sube la vivienda, no su precio",
    Indicador.PIB: "Cuánto cambia el ritmo al que crece el PIB, no el PIB",
}


def lectura(i: Indicador, puntos: list[Punto], compara: bool = False) -> tuple[str, str]:
    """Qué dato se va a mirar y de cuándo, sin decir cuánto vale."""
    que = MIDE[i]
    if i == Indicador.PIB and puntos[0].periodo:
        trimestral = puntos[0].variacion == "trimestral"
        que += " frente al trimestre anterior" if trimestral else " frente a un año antes"
    sitios = dict.fromkeys(NOMBRES[p.geo] for p in puntos)
    if compara and len(sitios) == 1:
        que = CAMBIA.get(i) or f"Cuánto cambia entre dos fechas: {que[0].lower() + que[1:]}"
    fechas = [
        fecha(p, i).removeprefix("en ")
        for p in sorted({p.fecha: p for p in puntos}.values(), key=lambda p: p.fecha)
    ]
    cuando = f"De {fechas[0]} a {fechas[1]}" if len(fechas) > 1 else f"Dato de {fechas[0]}"
    cuando = cuando.replace("e el ", "el ").replace(" a el ", " al ")
    return f"{que} ({' y '.join(sitios)})", cuando


def _misma_frase(i: Indicador, a: Punto, b: Punto, v: Decimal) -> str:
    """El segundo dato sin repetir el sujeto: «y en 2020, del 15,5 %»."""
    partes = [fecha(b, i)] if a.fecha != b.fecha else []
    partes += [f"en {NOMBRES[b.geo]}"] if a.geo != b.geo else []
    donde = " ".join(partes)
    match i:
        case Indicador.PARO:
            return f"{donde}, del {cifra(v)} %"
        case Indicador.PIB:
            return f"{donde} {_variacion(v, 'creció', 'cayó') if v else 'no varió'}"
        case Indicador.INFLACION | Indicador.VIVIENDA:
            return f"{donde} {_variacion(v, 'subieron', 'bajaron')}"
    return f"{donde}, {cifra(v)}{' %' if i in PORCENTAJES else ''}"


def hechos(i: Indicador, datos: list[tuple[Punto, Decimal]]) -> str:
    (a, va), *resto = datos
    if not resto:
        return hecho(i, a, va)
    ((b, vb),) = resto
    return f"{hecho(i, a, va)} y {_misma_frase(i, a, b, vb)}"


class Dice(NamedTuple):
    """Lo que afirma la frase y cómo queda frente al dato."""

    texto: str
    antes: str = ""  # el cálculo que hace falta para entenderlo
    redondeo: bool = False
    aproximada: bool = False


def concluir(ok: bool, *partes: Dice) -> str:
    antes = "".join(f"{p.antes} " for p in partes if p.antes)
    dice = " y ".join(dict.fromkeys(p.texto for p in partes))
    dice = dice.replace(" y habla de ", " y de ")
    final = "así que se cumple" if ok else "así que no se cumple"
    if ok and any(p.redondeo and p.aproximada for p in partes):
        final += ": la da como aproximada y se aleja menos de un 10 %"
    elif ok and any(p.redondeo for p in partes):
        final += ", contando el redondeo"
    return f"{antes}La frase {dice}, {final}."


def _lejos(real: Decimal, dicho: Decimal) -> bool:
    return abs(real - dicho) > abs(dicho) * Decimal("0.005")


def frente_a_cifra(
    i: Indicador, real: Decimal, dicho: Decimal, operador: Operador, aproximada: bool = False
) -> Dice:
    dice = _frente_a_cifra(i, real, dicho, operador)
    return dice._replace(aproximada=aproximada)


def _frente_a_cifra(i: Indicador, real: Decimal, dicho: Decimal, operador: Operador) -> Dice:
    mas = MAS_MENOS[operador]
    redondeo = not mas and _lejos(real, dicho)
    if i in RECUENTOS:
        return Dice(f"habla de {mas}{cifra(dicho)}", redondeo=redondeo)
    if dicho == 0:
        que = {Operador.MAYOR: "subió", Operador.MENOR: "bajó", Operador.APROX: "no cambió"}
        return Dice(f"dice que {que[operador]}")
    if dicho < 0:
        # "Menos de −5" es una bajada de más de un 5 %.
        giro = {"más de ": "menos del ", "menos de ": "más del ", "": ""}[mas]
        caida = f"de {giro}" if giro else "del "
        return Dice(f"habla de una bajada {caida}{cifra(-dicho)} %", redondeo=redondeo)
    return Dice(f"habla de {mas}un {cifra(dicho)} %", redondeo=redondeo)


def frente_a_otro(
    i: Indicador,
    sujeto: Punto,
    ref: Punto,
    real: Decimal,
    otro: Decimal,
    operador: Operador,
    factor: Decimal,
) -> Dice:
    paises = sujeto.geo != ref.geo
    if factor == 1:
        if paises:
            que = {Operador.MAYOR: "mayor", Operador.MENOR: "menor", Operador.APROX: "igual"}
            fin = f"en {NOMBRES[sujeto.geo]} que en {NOMBRES[ref.geo]}"
            return Dice(f"dice que la cifra es {que[operador]} {fin}")
        que = {Operador.MAYOR: "subió", Operador.MENOR: "bajó", Operador.APROX: "no cambió"}
        return Dice(f"dice que la cifra {que[operador]}")
    veces = VECES.get(factor, f"{cifra(factor)} veces")
    mas = MAS_MENOS[operador]
    dice = f"habla de {mas}{veces}".replace("de el ", "del ")
    if otro <= 0:
        return Dice(dice)
    n = real / otro
    pct = cifra((n * 100).quantize(Decimal(1)))
    cuanto = f"{cifra(n)} veces la" if n >= 1 else f"el {pct} % de la"
    a, b = (
        (f"de {NOMBRES[sujeto.geo]}", f"de {NOMBRES[ref.geo]}")
        if paises
        else (_de(fecha(sujeto, i)), _de(fecha(ref, i)))
    )
    return Dice(dice, f"La cifra {a} es {cuanto} {b}.", not mas and _lejos(n, factor))


def _de(cuando: str) -> str:
    """«en 2024» -> «de 2024»; «el 1 de enero» -> «del 1 de enero»."""
    sin_en = cuando.removeprefix("en ")
    return f"de {sin_en}".replace("de el ", "del ")


def frente_a_cambio(
    real: Decimal,
    ref: Decimal,
    dicho: Decimal,
    unidad: str,
    operador: Operador,
    entre_paises: bool,
) -> Dice:
    pct = unidad == "porcentaje"

    def decir(n: Decimal, mas: str = "") -> str:
        singular = abs(n) == 1 and unidad != "porcentaje"
        nombre = {"puntos": "punto", "personas": "persona"}.get(unidad) if singular else unidad
        if entre_paises:
            cantidad = f"un {cifra(abs(n))} %" if pct else con_unidad(abs(n), nombre)
            return f"{mas}{cantidad} {'más' if n > 0 else 'menos'}"
        cantidad = f"{cifra(abs(n))} %" if pct else con_unidad(abs(n), nombre)
        articulo = "del " if pct else "de "
        de = f"de {mas.strip()}{'l' if pct else ''} " if mas else articulo
        return f"una {'subida' if n > 0 else 'bajada'} {de}{cantidad}"

    dice = f"habla de {decir(dicho, MAS_MENOS[operador])}"
    if pct and ref <= Decimal("0.05"):
        return Dice(dice, "Desde una cifra tan baja o negativa no tiene sentido un cambio en %.")
    cambio = (real / ref - 1) * 100 if pct else real - ref
    cambio = cambio.quantize(Decimal(1) if unidad == "personas" else Decimal("0.1"))
    return Dice(dice, f"Es {decir(cambio)}." if cambio else "No hay diferencia.")


REVISION = (
    "La diferencia es pequeña y el INE revisa estos datos después de publicarlos, así que pudo ser "
    "la cifra de entonces. No la juzgo."
)


def de_serie(r: Resultado) -> str:
    """El dato de la serie que ha elegido el usuario."""
    if r.cambio:
        return _de_cambio(r) if r.cambio.cuenta == "variacion" else _de_cantidad(r)
    dato, unidad = r.dato, r.dato.unidad.lower()
    nombre = nombre_claro(r.serie)
    if clase(dato.unidad, r.serie.nombre) == "porcentaje":
        valor = f"{cifra(dato.valor)} %"
    elif unidad in SIN_NOMBRE or unidad[:5] in nombre.lower():
        valor = cifra(dato.valor)  # «viajeros en metro» ya lo dice
    else:
        valor = con_unidad(dato.valor, unidad)
    de = "del" if valor.endswith("%") else "de"
    texto = f"Según el INE, {_cuando(dato.periodo)} el dato de {nombre} fue {de} {valor}."
    if r.dicho is None:
        return texto
    dicho, real = r.dicho, dato.valor
    if r.al_mes:
        catorce, doce = r.al_mes
        texto = texto[:-1] + f" al año: {cifra(catorce)} al mes en 14 pagas o {cifra(doce)} en 12."
        real = min(r.al_mes, key=lambda x: abs(x - dicho.valor))
    antes = {"mas": "más de ", "menos": "menos de ", "igual": ""}[dicho.operador]
    cantidad = {
        "porcentaje": f"un {cifra(dicho.valor)} %",
        "recuento": cifra(dicho.valor),
    }.get(dicho.unidad) or con_unidad(dicho.valor, dicho.unidad)
    dice = Dice(
        f"habla de {antes}{cantidad}",
        redondeo=not antes and _lejos(abs(real), abs(dicho.valor)),
        aproximada=dicho.aproximada,
    )
    if r.revisado:
        return f"{texto} La frase {dice.texto}. {REVISION}"
    if r.se_cumple is None:
        return (
            f"{texto} La frase {dice.texto}: están tan lejos que seguramente no miden lo mismo, "
            "así que no lo juzgo."
        )
    return f"{texto} {concluir(r.se_cumple, dice)}"


def _de_cambio(r: Resultado) -> str:
    """«Los precios de los alimentos subieron entre un 41 y un 44 % desde 2018»."""
    c, dicho = r.cambio, r.dicho
    inicio, fin = c.inicio[:4], _cuando(c.fin).removeprefix("en ")
    bajo, alto = sorted((abs(c.bajo), abs(c.alto)))
    if c.bajo < 0 < c.alto:
        cuanto = f"cambió entre un {cifra(c.bajo)} % y un {cifra(c.alto)} %"
    else:
        verbo = "subió" if c.alto > 0 else "bajó"
        a, b = cifra(bajo), cifra(alto)
        cuanto = f"{verbo} un {b} %" if a == b else f"{verbo} entre un {a} % y un {b} %"
    texto = f"Según el INE, entre {inicio} y {fin} el dato de {nombre_claro(r.serie)} {cuanto}"
    if dicho.tramo:
        texto = texto.replace(f"entre {inicio} y", f"entre {mes(c.inicio)} y", 1)
    if c.inicio[:4] == c.fin[:4] and dicho.tramo != "anterior":
        texto = (
            f"Según el INE, desde {mes(c.inicio)} hasta {mes(c.fin)} el dato de "
            f"{nombre_claro(r.serie)} {cuanto} frente a los mismos meses del año anterior"
        )
    if cifra(bajo) != cifra(alto):
        texto += f", según el momento de {inicio} desde el que se cuente"
    antes = {"mas": "más de ", "menos": "menos de ", "igual": ""}[dicho.operador]
    dentro = c.bajo <= dicho.valor <= c.alto or -c.alto <= dicho.valor <= -c.bajo
    dice = Dice(f"habla de {antes}un {cifra(dicho.valor)} %", redondeo=not antes and not dentro)
    if r.revisado:
        return f"{texto}. La frase {dice.texto}. {REVISION}"
    if r.hace_poco:
        return (
            f"{texto}. La frase {dice.texto}. Con los datos de {mes(r.hace_poco)} sí se cumplía, "
            "así que depende de cuándo se dijo y no la juzgo."
        )
    if r.dudoso:
        return f"{texto}. La frase {dice.texto}. {_depende(r)}"
    if r.incompleto:
        return (
            f"{texto}. La frase {dice.texto}. La serie no llega hasta hoy y los precios siguen "
            "cambiando, así que no la juzgo."
        )
    return f"{texto}. {concluir(r.se_cumple, dice)}"


def _depende(r: Resultado) -> str:
    inicio, fin = map(mes, r.dudoso)
    return (
        f"Contando desde {inicio} hasta {fin} sí se cumpliría, así que depende de los trimestres "
        "que se tomen y no la juzgo."
    )


def mes(periodo: str) -> str:
    return _cuando(periodo).removeprefix("en ")


def _de_cantidad(r: Resultado) -> str:
    """«Entre 2018 y 2025 suman 8,9 millones» o «subió en 3,3 millones»."""
    c, dicho = r.cambio, r.dicho
    nombre = nombre_claro(r.serie)
    inicio, fin = c.inicio[:4], _cuando(c.fin).removeprefix("en ")
    if dicho.tramo:
        inicio = mes(c.inicio)
    unidad = {"recuento": "", "porcentaje": "puntos"}.get(dicho.unidad, "euros")
    en = lambda n: con_unidad(n, unidad) if unidad else cifra(n)  # noqa: E731
    if c.cuenta == "suma":
        texto = f"Según el INE, de {inicio} a {fin} el total de {nombre} suma {en(c.alto)}"
        if inicio == fin:
            texto = f"Según el INE, en {fin} el total de {nombre} suma {en(c.alto)}"
        elif c.bajo != c.alto:
            texto += f", o {en(c.bajo)} sin contar {inicio}"
        if r.serie.codigo == LLEGADAS:
            texto += " (incluye a españoles que vuelven y no resta a quienes se fueron)"
        if c.empalme:
            texto += f". Hasta {c.empalme} uso la estadística anterior del INE, con otro método"
    else:
        bajo, alto = c.bajo, c.alto
        if bajo < 0 < alto:
            cuanto = f"cambió entre {en(bajo)} y {en(alto)}"
        else:
            verbo = "subió" if alto > 0 else "bajó"
            a, b = (en(x) for x in sorted((abs(bajo), abs(alto))))
            cuanto = f"{verbo} en {b}" if a == b else f"{verbo} entre {a} y {b}"
        texto = f"Según el INE, entre {inicio} y {fin} el dato de {nombre} {cuanto}"
        if bajo != alto:
            texto += ", según se compare el último dato o el año completo"
    antes = {"mas": "más de ", "menos": "menos de ", "igual": ""}[dicho.operador]
    dentro = c.bajo <= dicho.valor <= c.alto or -c.alto <= dicho.valor <= -c.bajo
    dice = Dice(f"habla de {antes}{en(dicho.valor)}", redondeo=not antes and not dentro)
    if r.dudoso:
        return f"{texto}. La frase {dice.texto}. {_depende(r)}"
    if r.incompleto:
        return (
            f"{texto}. La frase {dice.texto}. Falta contar lo que va desde entonces, y con eso "
            "podría cumplirse, así que no lo juzgo."
        )
    if r.se_cumple is None:
        return (
            f"{texto}. La frase {dice.texto}: están tan lejos que seguramente no miden lo mismo, "
            "así que no lo juzgo."
        )
    return f"{texto}. {concluir(r.se_cumple, dice)}"


def _cuando(periodo: str) -> str:
    """Los periodos de series.leer_dato: «2025», «2025-M03», «suma de 2025» o «media de 2025»."""
    if m := re.fullmatch(r"(\d{4})-([MT]\d+)", periodo):
        return fecha(Punto(geo="ES", anio=int(m[1]), periodo=m[2]), Indicador.PARO)
    if m := re.fullmatch(r"suma de (\d{4})", periodo):
        return f"en todo {m[1]}"
    if m := re.fullmatch(r"media de (\d{4})", periodo):
        return f"de media en {m[1]}"
    return f"en {periodo}"
