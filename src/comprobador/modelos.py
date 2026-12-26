"""Estructuras compartidas por la verificación, la evaluación y (más adelante) el agente."""

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, model_validator


class Veredicto(StrEnum):
    CORRECTO = "correcto"
    FALSO = "falso"
    ENGANOSO = "engañoso"
    NO_COMPROBABLE = "no_comprobable"


class Indicador(StrEnum):
    PARO = "paro"
    INFLACION = "inflacion"
    PIB = "pib"
    VIVIENDA = "vivienda"
    POBLACION = "poblacion"
    EXTRANJEROS = "extranjeros"  # por nacionalidad
    NACIDOS_FUERA = "nacidos_fuera"  # por país de nacimiento
    PCT_EXTRANJEROS = "pct_extranjeros"
    PCT_NACIDOS_FUERA = "pct_nacidos_fuera"
    INMIGRACION = "inmigracion"
    SALDO_MIGRATORIO = "saldo_migratorio"
    NACIMIENTOS = "nacimientos"
    DEFUNCIONES = "defunciones"


# Personas en una fecha (población) y sucesos a lo largo de un año (nacimientos).
EXISTENCIAS = {Indicador.POBLACION, Indicador.EXTRANJEROS, Indicador.NACIDOS_FUERA}
PORCENTAJES = {
    Indicador.PCT_EXTRANJEROS: Indicador.EXTRANJEROS,
    Indicador.PCT_NACIDOS_FUERA: Indicador.NACIDOS_FUERA,
}
FLUJOS = {
    Indicador.INMIGRACION,
    Indicador.SALDO_MIGRATORIO,
    Indicador.NACIMIENTOS,
    Indicador.DEFUNCIONES,
}
RECUENTOS = EXISTENCIAS | FLUJOS


class Operador(StrEnum):
    MAYOR = ">"
    MENOR = "<"
    APROX = "≈"


class Punto(BaseModel):
    geo: str
    anio: int
    periodo: str | None = None  # "T1".."T4" o "M01".."M12"; sin él, el año entero
    variacion: Literal["anual", "trimestral"] = "anual"

    @property
    def fecha(self) -> str:
        return f"{self.anio}-{self.periodo}" if self.periodo else str(self.anio)

    def anterior(self) -> "Punto":
        """El mes, trimestre o año inmediatamente anterior."""
        if self.periodo is None:
            return self.model_copy(update={"anio": self.anio - 1})
        tipo, n = self.periodo[0], int(self.periodo[1:]) - 1
        anio, n = (self.anio, n) if n else (self.anio - 1, 4 if tipo == "T" else 12)
        periodo = f"T{n}" if tipo == "T" else f"M{n:02}"
        return self.model_copy(update={"anio": anio, "periodo": periodo})


class Afirmacion(BaseModel):
    """Forma única: dato(sujeto) operador valor, o dato(sujeto) operador factor * dato(referencia).

    Los números van como texto en el JSON para conservar los decimales con que se publicaron.
    """

    indicador: Indicador
    sujeto: Punto
    operador: Operador
    valor: Decimal | None = None
    referencia: Punto | None = None
    factor: Decimal = Decimal(1)
    aproximada: bool = False  # "ronda el 10 %"

    @model_validator(mode="after")
    def _un_solo_termino(self):
        if (self.valor is None) == (self.referencia is None):
            raise ValueError("Indica 'valor' o 'referencia', pero no ambos")
        return self


class Titular(BaseModel):
    id: str
    titular: str
    veredicto: Veredicto
    afirmacion: Afirmacion | None
    motivo: str
