"""Servidor MCP: el verificador como herramientas para otro asistente (Claude, por ejemplo).

    python -m comprobador.servidor_mcp      # lo arranca el asistente, no hace falta hacerlo a mano

Habla por la entrada y la salida estándar, así que solo lo usa el programa que lo arranca y no abre
ningún puerto. Por eso mismo, aquí no se puede usar print().

Las mismas reglas que en el chat: la cuenta la hace el código, y una serie, fija o encontrada,
no se juzga hasta que la persona la confirma. Lo segundo aquí solo se puede pedir: el asistente
podría elegir por su cuenta.
"""

from datetime import date
from functools import cache
from threading import Lock
from typing import Annotated, Literal

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import arranque
from . import chat as reglas
from .chat import Mensaje, Respuesta, responder
from .conceptos import Concepto, cargar, tema_de, unir
from .extraer import ModeloNoDisponible
from .fechas import valida
from .nombres import nombre_claro
from .series import PROYECCIONES, Serie, buscar_tablas, candidatas
from .series import leer_dato as leer_del_ine

INSTRUCCIONES = """Comprueba cifras sobre España con datos oficiales del INE y Eurostat.
Para saber si una frase es verdad usa comprobar_frase: no la juzgues tú con leer_dato.
Da siempre el enlace a la fuente. No detecta frases engañosas: solo mira si la cifra se cumple."""

servidor = MCPServer("verificalacifra", instructions=INSTRUCCIONES)
SOLO_LEE = ToolAnnotations(read_only_hint=True, open_world_hint=True)
# Confirmar gasta la comprobación en espera: repetir la llamada da error.
CONFIRMA = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)
SIN_MODELO = "El modelo local no responde. ¿Está abierto Ollama?"
SIN_BASE = "El buscador no está disponible: sh scripts/base_datos.sh arrancar, y abre Ollama."


class Fuente(BaseModel):
    nombre: str
    url: str


class Opcion(BaseModel):
    numero: int
    que_mide: str


class Comprobacion(BaseModel):
    estado: Literal["veredicto", "elegir_serie", "falta_informacion", "varias_cifras"]
    texto: str
    veredicto: str | None = None
    supuestos: list[str] = []
    fuentes: list[Fuente] = []
    opciones: list[Opcion] = []
    comprobacion: str | None = Field(None, description="Identificador para confirmar_serie")


class SerieEncontrada(BaseModel):
    codigo: str
    que_mide: str
    tabla: str
    estadistica: str
    url: str


class DatoOficial(BaseModel):
    que_mide: str
    valor: float
    unidad: str
    periodo: str = Field(description="Año, mes o trimestre; dice si es una suma o una media")
    codigo: str
    fuente: Fuente


_cerrojo = Lock()
_agente = None
# Las que ha enseñado buscar_series y no están en el catálogo de cifras.
_vistas: dict[str, Serie] = {}
TABLAS = 5


def agente():
    """Se abre con la primera petición, para que el servidor arranque al momento.

    Si falla no se recuerda: basta con arrancar la base y volver a preguntar.
    """
    global _agente
    with _cerrojo:
        _agente = _agente or arranque.abrir_agente()
        return _agente


@cache
def catalogo() -> dict[str, Concepto]:
    return {v.codigo: c for c in cargar() for v in c.versiones}


def _comprobacion(r: Respuesta) -> Comprobacion:
    estados = {
        "veredicto": "veredicto",
        "confirmar": "elegir_serie",
        "pregunta": "falta_informacion",
        "partes": "varias_cifras",
    }
    return Comprobacion(
        estado=estados[r.tipo],
        texto=r.texto,
        veredicto=r.veredicto,
        supuestos=r.supuestos,
        fuentes=[Fuente(**f) for f in r.fuentes],
        opciones=[Opcion(numero=i, que_mide=o) for i, o in enumerate(r.opciones, 1)],
        comprobacion=r.hilo,
    )


@servidor.tool(title="Comprobar una frase", annotations=SOLO_LEE)
def comprobar_frase(
    frase: Annotated[
        str, Field(min_length=3, max_length=500, description="Tal como se dijo, con su cifra")
    ],
    fecha: Annotated[
        date | None,
        Field(description="Cuándo se dijo, si se sabe: usa los datos publicados hasta ese día"),
    ] = None,
) -> Comprobacion:
    """Comprueba si una frase con una cifra sobre España es cierta. Tarda hasta un minuto.

    Según `estado`:
    - veredicto: ya está. Da el texto y la fuente.
    - elegir_serie: enseña las opciones a la persona, espera a que elija y llama a
      confirmar_serie, también si solo hay una. No elijas por ella: varias se parecen y miden
      cosas distintas.
    - falta_informacion: pregunta lo que falta y repite la llamada con la frase completa.
    - varias_cifras: `opciones` son las partes de la frase. Llama a esta herramienta con cada una.
    """
    mensajes = [Mensaje(de="usuario", texto=frase)]
    try:
        valida(fecha)
    except ValueError as e:
        raise ToolError(str(e)) from e
    try:
        a = agente()
        if a:
            return _comprobacion(a.responder(mensajes, fecha))
        return _comprobacion(responder(mensajes, arranque.datos, fecha=fecha, ine=arranque.ine))
    except (ModeloNoDisponible, httpx.HTTPError) as e:
        raise ToolError(SIN_MODELO) from e


@servidor.tool(title="Confirmar la serie elegida", annotations=CONFIRMA)
def confirmar_serie(
    comprobacion: Annotated[str, Field(max_length=64)],
    opcion: Annotated[int, Field(ge=0, description="El número elegido; 0 si no sirve ninguna")],
) -> Comprobacion:
    """Termina una comprobación con la serie que ha elegido la persona."""
    try:
        return _comprobacion((agente() or reglas).confirmar(comprobacion, opcion))
    except KeyError as e:
        raise ToolError(
            "Esa comprobación ya no existe o la opción no es válida. Llama a comprobar_frase."
        ) from e
    except (ModeloNoDisponible, httpx.HTTPError) as e:  # si dice que no, se busca otra serie
        raise ToolError("No responde el modelo local o el INE. Prueba dentro de un rato.") from e


@servidor.tool(title="Buscar series del INE", annotations=SOLO_LEE)
def buscar_series(
    tema: Annotated[str, Field(min_length=3, max_length=200, description="Sin cifras ni años")],
    cuantas: Annotated[int, Field(ge=1, le=20)] = 8,
) -> list[SerieEncontrada]:
    """Busca por significado qué series nacionales del INE tratan un tema. No da los datos.

    Si no sale lo que buscas, prueba con el nombre técnico o con sinónimos.
    Devuelve siempre las más parecidas, aunque ninguna sirva: comprueba que miden lo que buscas.
    """
    a = agente()
    if a is None:
        raise ToolError(SIN_BASE)
    consulta = tema_de(tema) or tema
    try:
        cifras = a.conceptos.buscar(consulta, 2 * cuantas)
        tablas = buscar_tablas(consulta, a.buscador)[:TABLAS]
    except Exception as e:  # la base o Ollama se han parado
        raise ToolError(SIN_BASE) from e
    series = unir(
        [c.serie(con_anio=True) for c in cifras if c.operacion not in PROYECCIONES],
        candidatas(consulta, None, tablas, arranque.ine),
        cuantas,
    )
    _vistas.update((s.codigo, s) for s in series)
    return [
        SerieEncontrada(
            codigo=s.codigo,
            que_mide=nombre_claro(s),
            tabla=s.tabla.tabla,
            estadistica=s.tabla.nombre_operacion,
            url=s.url,
        )
        for s in series
    ]


@servidor.tool(title="Leer un dato del INE", annotations=SOLO_LEE)
def leer_dato(
    codigo: Annotated[str, Field(max_length=30, description="Uno de los que da buscar_series")],
    anio: Annotated[int | None, Field(ge=1900, le=2100, description="Vacío: el último")] = None,
) -> DatoOficial:
    """Lee en el INE el dato de una serie: el de un año o el último publicado."""
    if concepto := catalogo().get(codigo):
        primera = concepto.serie(con_anio=anio is not None)
    elif codigo in _vistas:
        primera = _vistas[codigo]
    else:
        raise ToolError(f"No conozco la serie {codigo}. Búscala antes con buscar_series.")
    # La misma cifra puede estar en varias tablas o por meses y años: vale la primera con dato.
    fallo = None
    for serie in (primera, *primera.otras):
        try:
            dato = leer_del_ine(serie, anio, arranque.ine)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            fallo = e
            continue
        if dato:
            return _dato_oficial(serie, dato)
    if fallo:
        raise ToolError("El INE no responde bien ahora mismo. Prueba dentro de un rato.") from fallo
    raise ToolError("Esa serie no tiene un dato claro para ese periodo.")


def _dato_oficial(serie: Serie, dato) -> DatoOficial:
    return DatoOficial(
        que_mide=nombre_claro(serie),
        valor=float(dato.valor),
        unidad=dato.unidad,
        periodo=dato.periodo,
        codigo=serie.codigo,
        fuente=Fuente(nombre=f"INE, {serie.tabla.nombre_operacion}", url=serie.url),
    )


if __name__ == "__main__":
    servidor.run()
