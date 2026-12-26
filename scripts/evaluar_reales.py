"""Pasa por el chat frases reales de políticos y enseña qué responde a cada una.

    python scripts/evaluar_reales.py frases_reales_2          # todas
    python scripts/evaluar_reales.py frases_reales_2 0 10     # solo una parte

Hace lo que haría una persona: si el chat separa la frase, comprueba cada parte; si pregunta desde
qué año, responde el que está anotado. No elige serie: enseña qué saldría con cada una.

El veredicto de referencia es el del verificador enlazado, no uno propio. Hay que revisar a mano si
las series propuestas miden lo que dice la frase.

Necesita la base de datos, Ollama e internet.
"""

import json
import sys
from collections import Counter

from evaluar_series import DATOS, INEGuardado, elector, lector, medidor, redactor

from comprobador.agente import DESDE_CUANDO, Agente
from comprobador.arranque import datos
from comprobador.chat import Mensaje
from comprobador.rag import Semantico, SemanticoConceptos


def comprobar(
    agente: Agente,
    frase: str,
    desde: int | None,
    sangria: str = "    ",
    anio: int | None = None,
) -> list[str]:
    """Escribe el recorrido y devuelve en qué acaba la frase o cada una de sus partes."""
    mensajes = [Mensaje(de="usuario", texto=frase)]
    r = agente.responder(mensajes)
    if r.texto == DESDE_CUANDO and desde:
        print(f"{sangria}pregunta desde qué año -> {desde}")
        mensajes += [Mensaje(de="chat", texto=r.texto), Mensaje(de="usuario", texto=str(desde))]
        r = agente.responder(mensajes)
    elif r.tipo == "pregunta" and r.texto.startswith("¿De qué año") and anio:
        print(f"{sangria}pregunta de qué año -> {anio}")
        mensajes += [Mensaje(de="chat", texto=r.texto), Mensaje(de="usuario", texto=str(anio))]
        r = agente.responder(mensajes)
    if r.tipo == "partes":
        finales = []
        for parte in r.opciones:
            print(f"{sangria}parte: {parte}")
            finales += comprobar(agente, parte, desde, sangria + "    ", anio)
        return finales
    resultado = r.veredicto or r.tipo
    print(f"{sangria}chat: {resultado} | {r.texto[:230]}")
    if r.tipo == "confirmar":
        estado = agente.grafo.get_state({"configurable": {"thread_id": r.hilo}}).values
        salidas = {True: "correcto", False: "falso", None: "no juzga"}
        for nombre, o in zip(r.opciones, estado["opciones"], strict=True):
            valor = f"{o.dato.valor:.2f} ({o.dato.periodo})"
            print(f"{sangria}  - {salidas[o.se_cumple]}, {valor}: {nombre[:120]}")
    return [str(resultado)]


def main() -> None:
    fichero, *corte = sys.argv[1:] or ["frases_reales_2"]
    casos = [
        json.loads(linea)
        for linea in (DATOS / f"{fichero}.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    casos = casos[slice(*map(int, corte))] if corte else casos
    agente = Agente(
        datos, Semantico(), SemanticoConceptos(), INEGuardado(), lector, elector, redactor, medidor
    )
    cuenta = Counter()
    for c in casos:
        print(f"{c['id']} [{c['tipo']}] {c['frase']}")
        print(f"    verificador: {c['veredicto_verificador']} ({c['dato']})", flush=True)
        for resultado in comprobar(agente, c["frase"], c.get("desde"), anio=c.get("anio")):
            cuenta[c["tipo"], resultado] += 1
    for (tipo, resultado), n in sorted(cuenta.items()):
        print(f"{tipo:7} {resultado:15} {n}")


if __name__ == "__main__":
    main()
