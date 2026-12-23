"""El recorrido completo como un grafo de LangGraph.

    leer → reglas ─┬→ fin                       (hay serie fija, o hay que preguntar)
                   ├→ proponer → fin            (no hay una cifra que comprobar)
                   └→ reescribir → buscar → elegir → comparar → confirmar → fin
                                     ↑        └── ninguna sirve ──┤
                                     └────────────────────────────┴→ proponer → fin

Busca a la vez tablas, con las palabras de la frase, y cifras concretas, con términos de
estadístico. Si ninguna serie sirve, vuelve atrás y cruza las consultas, sin repetir las que
descartó.

Dos frenos contra los veredictos con series equivocadas:
- En `confirmar` el grafo se para y el usuario elige entre hasta tres series, sin ver el dato para
  no influirle. En la medida con frases nuevas, 7 de los 17 veredictos dados
  sin preguntar usaban otra serie.
- Que la cifra no cuadre no descarta una serie ni lleva a buscar otra. Sería pescar la que cuadre.
"""

import operator
import re
import uuid
from collections.abc import Callable
from typing import Annotated, TypedDict

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .buscar import Buscador, Tabla
from .chat import (
    CON_TABLAS,
    Mensaje,
    Respuesta,
    con_serie,
    con_tablas,
    juzgar,
    preparar,
)
from .conceptos import BuscadorConceptos, series_posibles, unir
from .eurostat import Instantanea
from .extraer import MODELO, OLLAMA, Ficha, FichaRevisada, leer, quitar_inventos
from .modelos import Veredicto
from .nombres import describir
from .series import (
    INE,
    Dato,
    Dicho,
    Elector,
    Resultado,
    Serie,
    buscar_tablas,
    candidatas,
    comparar,
    elegir,
    leer_cifra,
    ocultar_cifra,
    parecido,
)

MAX_BUSQUEDAS = 2
# Por debajo de este parecido, la serie no se propone. Elegido con 94 frases ya usadas: conserva
# 46 de 48 series buenas y se calla en 21 de las 29 frases sin respuesta en el INE (antes, en 6).
UMBRAL = 0.3
# Lo único que se puede recuperar del estado guardado mientras se espera la respuesta del usuario.
GUARDADOS = [
    (c.__module__, c.__name__)
    for c in (Mensaje, Respuesta, FichaRevisada, Dicho, Tabla, Serie, Dato, Resultado, Veredicto)
]

REESCRIBIR = """Traduces una frase de la calle al lenguaje del catálogo de tablas de un instituto de
estadística. La búsqueda con las palabras de la frase no ha encontrado nada útil.
Escribe solo el nombre técnico del indicador y un par de sinónimos, en menos de 15 palabras.
No respondas a la frase, no des cifras y no cambies de tema.
Ejemplos:
"Cada español tira X kilos de comida" -> desperdicio alimentario por persona, residuos de alimentos
"Hay X coches por familia" -> parque de turismos, vehículos por hogar"""


class Estado(TypedDict, total=False):
    mensajes: list[Mensaje]
    frase: str
    ficha: FichaRevisada
    dicho: Dicho | None
    tecnica: str
    busquedas: int
    tablas: list[Tabla]
    series: list[Serie]
    elegidas: list[Serie]
    opciones: list[Resultado]
    aceptada: bool
    respuesta: Respuesta
    # Estos se acumulan de un paso a otro en vez de sustituirse.
    descartadas: Annotated[list[str], operator.add]
    pasos: Annotated[list[str], operator.add]


def reescribir(frase: str) -> str:
    r = httpx.post(
        OLLAMA,
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": 50},
            "messages": [
                {"role": "system", "content": REESCRIBIR},
                {"role": "user", "content": f'"{frase}" ->'},
            ],
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["message"]["content"].strip().split("\n")[0]


class Agente:
    def __init__(
        self,
        datos: Instantanea,
        buscador: Buscador,
        conceptos: BuscadorConceptos,
        ine: INE,
        lector: Callable[[str], Ficha] = leer,
        elector: Elector = elegir,
        redactor: Callable[[str], str] = reescribir,
        medidor: Callable[[str, Serie], float] = parecido,
        max_busquedas: int = MAX_BUSQUEDAS,
    ):
        self.datos, self.buscador, self.ine = datos, buscador, ine
        self.conceptos = conceptos
        self.lector, self.elector, self.redactor = lector, elector, redactor
        self.medidor, self.max_busquedas = medidor, max_busquedas
        self.memoria = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=GUARDADOS))
        self.grafo = self._montar()

    def _montar(self):
        g = StateGraph(Estado)
        for nombre in (
            "leer",
            "reglas",
            "buscar",
            "elegir",
            "comparar",
            "confirmar",
            "reescribir",
            "proponer",
        ):
            g.add_node(nombre, getattr(self, f"_{nombre}"))
        g.add_edge(START, "leer")
        g.add_edge("leer", "reglas")
        g.add_conditional_edges("reglas", self._tras_reglas, ["reescribir", "proponer", END])
        g.add_edge("reescribir", "buscar")
        g.add_edge("buscar", "elegir")
        g.add_conditional_edges("elegir", self._tras_elegir, ["comparar", "buscar", "proponer"])
        g.add_conditional_edges(
            "comparar", self._tras_comparar, ["confirmar", "buscar", "proponer"]
        )
        g.add_conditional_edges("confirmar", self._tras_confirmar, ["proponer", END])
        g.add_edge("proponer", END)
        return g.compile(checkpointer=self.memoria)

    def responder(self, mensajes: list[Mensaje]) -> Respuesta:
        return self._seguir({"mensajes": mensajes}, uuid.uuid4().hex)

    def confirmar(self, hilo: str, opcion: int) -> Respuesta:
        """Sigue una comprobación en espera con la serie elegida (0, ninguna).

        KeyError si la comprobación ya no existe o la opción no es válida.
        """
        estado = self.grafo.get_state({"configurable": {"thread_id": hilo}})
        if not estado.next or not 0 <= opcion <= len(estado.values["opciones"]):
            raise KeyError(hilo)
        return self._seguir(Command(resume=opcion), hilo)

    def _seguir(self, entrada, hilo: str) -> Respuesta:
        final = self.grafo.invoke(entrada, {"configurable": {"thread_id": hilo}})
        if parada := final.get("__interrupt__"):
            return Respuesta(
                tipo="confirmar",
                texto="¿Cuál de estas cifras mide lo que dice tu frase?",
                opciones=parada[0].value,
                hilo=hilo,
                pasos=final["pasos"],
            )
        self.memoria.delete_thread(hilo)
        return final["respuesta"].model_copy(update={"pasos": final["pasos"]})

    # Nodos: cada uno devuelve solo lo que cambia del estado.

    def _leer(self, e: Estado) -> Estado:
        conversacion, dicho = preparar(e["mensajes"])
        ficha = quitar_inventos(self.lector(conversacion), dicho)
        return {
            "ficha": ficha,
            "frase": e["mensajes"][0].texto,
            "pasos": [f"Leo la frase. Tema: {ficha.indicador}."],
        }

    def _reglas(self, e: Estado) -> Estado:
        return {
            "respuesta": juzgar(e["ficha"], self.datos),
            "dicho": leer_cifra(e["frase"]),
            "busquedas": 0,
        }

    def _reescribir(self, e: Estado) -> Estado:
        tecnica = self.redactor(ocultar_cifra(e["frase"]))
        return {"tecnica": tecnica, "pasos": [f"En términos de estadístico: «{tecnica}»."]}

    def _buscar(self, e: Estado) -> Estado:
        """Junta tablas y cifras concretas. La segunda vez cruza las consultas."""
        frase, tecnica = e["frase"], e["tecnica"]
        para_tablas, para_cifras = (frase, tecnica) if e["busquedas"] == 0 else (tecnica, frase)
        tablas = buscar_tablas(para_tablas, self.buscador)
        # Las palabras técnicas ayudan a reconocer las partes del nombre de una serie.
        palabras = frase if para_tablas == frase else f"{frase} {re.sub(r'[0-9]+', ' ', tecnica)}"
        series = unir(
            candidatas(palabras, e["dicho"], tablas, self.ine),
            series_posibles(para_cifras, frase, e["dicho"], self.conceptos),
        )
        series = [s for s in series if s.codigo not in e.get("descartadas", [])]
        return {
            "tablas": e.get("tablas") or tablas,
            "series": series,
            "busquedas": e["busquedas"] + 1,
            "pasos": [f"Búsqueda {e['busquedas'] + 1}: {len(series)} series posibles."],
        }

    def _elegir(self, e: Estado) -> Estado:
        numeros = self.elector(ocultar_cifra(e["frase"]), e["series"]) if e["series"] else []
        if not numeros:
            return {
                "elegidas": [],
                "descartadas": [s.codigo for s in e["series"]],
                "pasos": ["Ninguna mide lo que dice la frase."],
            }
        elegidas = [e["series"][n - 1] for n in numeros]
        return {
            "elegidas": elegidas,
            "pasos": [f"Podría ser {s.codigo}: {s.nombre}" for s in elegidas],
        }

    def _comparar(self, e: Estado) -> Estado:
        """Quita las que no tienen el dato o miden otra cosa, nunca las que no cuadran."""
        opciones, vistos, descartes = [], set(), []
        for serie in e["elegidas"]:
            r = comparar(e["frase"], e["dicho"], serie, self.ine)
            if r.se_cumple is None and not r.otra_magnitud:
                descartes.append((serie.codigo, r.motivo))
            elif (r.dato.valor, r.dato.periodo) not in vistos:
                vistos.add((r.dato.valor, r.dato.periodo))
                opciones.append(r)
        frase = ocultar_cifra(e["frase"])
        puntuadas = [(self.medidor(frase, r.serie), r) for r in opciones]
        descartes += [(r.serie.codigo, "mide otra cosa") for p, r in puntuadas if p < UMBRAL]
        # La que más se parece, la primera. No se mira si la cifra cuadra.
        puntuadas.sort(key=lambda x: -x[0])
        return {
            "opciones": [r for p, r in puntuadas if p >= UMBRAL],
            "descartadas": [codigo for codigo, _ in descartes],
            "pasos": [f"Descarto {codigo}: {motivo}." for codigo, motivo in descartes],
        }

    def _confirmar(self, e: Estado) -> Estado:
        # Aquí se para el grafo hasta que el usuario responde: 0 es "ninguna".
        n = interrupt([describir(r.serie) for r in e["opciones"]])
        if n == 0:
            return {"aceptada": False, "pasos": ["Dices que ninguna mide eso."]}
        r = e["opciones"][n - 1]
        return {
            "aceptada": True,
            "respuesta": con_serie(r),
            "pasos": [f"Eliges {r.serie.codigo}. Leo el dato y lo comparo."],
        }

    def _proponer(self, e: Estado) -> Estado:
        tablas = (e.get("tablas") or buscar_tablas(e["frase"], self.buscador))[:3]
        return {
            "respuesta": con_tablas(e["respuesta"], tablas, buscado=e["busquedas"] > 0),
            "pasos": ["No puedo juzgarla: propongo tablas."],
        }

    # Decisiones.

    def _tras_reglas(self, e: Estado) -> str:
        f = e["ficha"]
        detalle = f.detalle or ""
        parados = f.indicador == "paro" and f.medida_paro == "personas"
        if not (f.indicador == "otro" or detalle in CON_TABLAS or parados):
            return END
        if "Interior" in detalle:
            # Las entradas irregulares no están en el INE: proponer tablas despistaría.
            return END
        # Un récord o una tendencia no se comprueban con un solo dato.
        comprobable = e["dicho"] is not None and (not detalle or detalle in CON_TABLAS)
        return "reescribir" if comprobable else "proponer"

    def _tras_elegir(self, e: Estado) -> str:
        return "comparar" if e["elegidas"] else self._otra_vez(e)

    def _tras_comparar(self, e: Estado) -> str:
        return "confirmar" if e["opciones"] else self._otra_vez(e)

    def _tras_confirmar(self, e: Estado) -> str:
        return END if e["aceptada"] else "proponer"

    def _otra_vez(self, e: Estado) -> str:
        return "buscar" if e["busquedas"] < self.max_busquedas else "proponer"
