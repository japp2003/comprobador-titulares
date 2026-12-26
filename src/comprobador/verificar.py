"""La cuenta la hace este módulo, nunca el LLM."""

from decimal import Decimal

from .eurostat import Instantanea
from .modelos import RECUENTOS, Afirmacion, Operador

TOLERANCIA_FACTOR = Decimal("0.10")
# «Ronda el 10 %» vale de 9 a 11. Es una decisión, la misma que para «el doble».
TOLERANCIA_APROXIMADA = Decimal("0.10")


def tolerancia_recuento(dicho: Decimal) -> Decimal:
    """Margen para personas: media unidad de la última cifra no nula, entre el 2 % y el 10 %.

    "49 millones" vale para 49,6, "600.000" para 612.770 y "1 millón" no vale para 1,4.
    """
    dicho = abs(dicho)
    media_unidad = Decimal(1).scaleb(dicho.normalize().as_tuple().exponent) / 2
    return max(dicho * Decimal("0.02"), min(media_unidad, dicho * Decimal("0.10")))


def _tolerancia(a: Afirmacion, objetivo: Decimal) -> Decimal:
    """Con una cifra: media unidad del último decimal publicado. Con un múltiplo: 10 %."""
    if a.valor is None:
        return abs(objetivo) * TOLERANCIA_FACTOR
    if a.indicador in RECUENTOS:
        exacta = tolerancia_recuento(a.valor)
    else:
        exacta = Decimal(1).scaleb(a.valor.as_tuple().exponent) / 2
    return max(exacta, abs(a.valor) * TOLERANCIA_APROXIMADA) if a.aproximada else exacta


def se_cumple(a: Afirmacion, datos: Instantanea) -> tuple[bool, str]:
    """Dice si la afirmación es literalmente cierta y enseña la cuenta."""
    dato = datos.dato(a.indicador, a.sujeto)
    if a.valor is not None:
        objetivo, detalle = a.valor, str(a.valor)
    else:
        ref = datos.dato(a.indicador, a.referencia)
        objetivo = a.factor * ref
        detalle = f"{a.factor} × {ref} ({a.referencia.geo} {a.referencia.fecha})"

    match a.operador:
        case Operador.MAYOR:
            ok = dato > objetivo
        case Operador.MENOR:
            ok = dato < objetivo
        case Operador.APROX:
            ok = abs(dato - objetivo) <= _tolerancia(a, objetivo)
    cuenta = f"{a.indicador.value} {a.sujeto.geo} {a.sujeto.fecha} = {dato} {a.operador} {detalle}"
    return ok, f"{cuenta}: {'sí' if ok else 'no'}"


def comprobar_variacion(
    dato: Decimal, ref: Decimal, dicho: Decimal, unidad: str, operador: Operador
) -> tuple[bool, str]:
    """Compara un cambio en % o en puntos, contando con que Eurostat publica cifras redondeadas."""
    medio = Decimal("0.05")

    def cambio(b: Decimal, a: Decimal) -> Decimal:
        return b - a if unidad in ("puntos", "personas") else (b / a - 1) * 100

    if unidad == "porcentaje" and ref <= medio:
        return False, f"{ref} -> {dato}: no tiene sentido un cambio en % desde cero o negativo"
    real = cambio(dato, ref)
    extremos = [cambio(dato + i, ref + j) for i in (-medio, medio) for j in (-medio, medio)]
    margen = Decimal(1).scaleb(dicho.as_tuple().exponent) / 2
    # "Más de un 5 % menos" significa una caída mayor, es decir, un cambio por debajo de -5.
    signo = -1 if dicho < 0 else 1
    match operador:
        case Operador.MAYOR:
            ok = real * signo > abs(dicho)
        case Operador.MENOR:
            ok = 0 < real * signo < abs(dicho)
        case Operador.APROX:
            ok = min(extremos) <= dicho + margen and max(extremos) >= dicho - margen
    simbolo = "puntos" if unidad == "puntos" else "%"
    if unidad == "personas":
        margen, simbolo = tolerancia_recuento(dicho), "personas"
        ok = abs(real - dicho) <= margen if operador == Operador.APROX else ok
    decimales = 0 if unidad == "personas" else 1
    return (
        ok,
        f"{ref} -> {dato}, cambio real {real:+.{decimales}f} {simbolo}; la frase dice {dicho:+}",
    )
