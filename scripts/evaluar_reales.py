"""Pasa por el chat frases reales de políticos y enseña qué responde a cada una.

    python scripts/evaluar_reales.py frases_reales_2          # todas
    python scripts/evaluar_reales.py frases_reales_2 0 10     # solo una parte
    python scripts/evaluar_reales.py frases_reales_6 --con-fecha   # con los datos de cuando se dijo

Hace lo que haría una persona: si el chat separa la frase, comprueba cada parte; si pregunta desde
qué año, responde el que está anotado. No elige serie: enseña qué saldría con cada una.

El veredicto de referencia es el del verificador enlazado, no uno propio. Hay que revisar a mano si
las series propuestas miden lo que dice la frase.

Necesita la base de datos, Ollama e internet.
"""

import json
import sys
from collections import Counter
from datetime import date

from evaluar_series import DATOS, INEGuardado, elector, lector, medidor, redactor

from comprobador.agente import DESDE_CUANDO, Agente
from comprobador.arranque import datos
from comprobador.chat import ES_ESO, Mensaje
from comprobador.rag import Semantico, SemanticoConceptos


def comprobar(
    agente: Agente,
    frase: str,
    desde: int | None,
    sangria: str = "    ",
    anio: int | None = None,
    fecha: date | None = None,
) -> list[str]:
    """Escribe el recorrido y devuelve en qué acaba la frase o cada una de sus partes."""
    mensajes = [Mensaje(de="usuario", texto=frase)]
    r = agente.responder(mensajes, fecha)
    if r.texto == DESDE_CUANDO and desde:
        print(f"{sangria}pregunta desde qué año -> {desde}")
        mensajes += [Mensaje(de="chat", texto=r.texto), Mensaje(de="usuario", texto=str(desde))]
        r = agente.responder(mensajes, fecha)
    elif r.tipo == "pregunta" and r.texto.startswith("¿De qué año") and anio:
        print(f"{sangria}pregunta de qué año -> {anio}")
        mensajes += [Mensaje(de="chat", texto=r.texto), Mensaje(de="usuario", texto=str(anio))]
        r = agente.responder(mensajes, fecha)
    if r.tipo == "partes":
        finales = []
        for parte in r.opciones:
            print(f"{sangria}parte: {parte}")
            finales += comprobar(agente, parte, desde, sangria + "    ", anio, fecha)
        return finales
    resultado = r.veredicto or r.tipo
    print(f"{sangria}chat: {resultado} | {r.texto[:230]}")
    if r.tipo == "confirmar":
        if r.texto == ES_ESO:
            print(f"{sangria}  lee: {r.opciones[0]}")
            r = agente.confirmar(r.hilo, 1)
            print(f"{sangria}  si se confirma: {r.veredicto} | {r.texto[:230]}")
            return ["lectura fija"]
        estado = agente.grafo.get_state({"configurable": {"thread_id": r.hilo}}).values
        salidas = {True: "correcto", False: "falso", None: "no juzga"}
        for nombre, o in zip(r.opciones, estado["opciones"], strict=True):
            valor = f"{o.dato.valor:.2f} ({o.dato.periodo})"
            print(f"{sangria}  - {salidas[o.se_cumple]}, {valor}: {nombre[:120]}")
    return [str(resultado)]


def main() -> None:
    con_fecha = "--con-fecha" in sys.argv
    fichero, *corte = [a for a in sys.argv[1:] if a != "--con-fecha"] or ["frases_reales_2"]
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
        fecha = date.fromisoformat(c["fecha"]) if con_fecha else None
        for resultado in comprobar(
            agente, c["frase"], c.get("desde"), anio=c.get("anio"), fecha=fecha
        ):
            cuenta[c["tipo"], resultado] += 1
    for (tipo, resultado), n in sorted(cuenta.items()):
        print(f"{tipo:7} {resultado:15} {n}")


if __name__ == "__main__":
    main()
