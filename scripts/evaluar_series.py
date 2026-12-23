"""Mide los veredictos del chat completo con frases que tienen una cifra oficial conocida.

    python scripts/evaluar_series.py ajuste prueba agente conceptos
    python scripts/evaluar_series.py huecos             # la última medida limpia
    python scripts/evaluar_series.py huecos sinfiltro   # lo mismo, sin descartar por parecido
    python scripts/evaluar_series.py huecos 0 9         # solo una parte

Todas las frases están ya usadas: sirven para ajustar, no para una medida limpia nueva.

Necesita la base de datos, Ollama e internet. Lo que responden el modelo y el INE se guarda en
~/.comprobador/cache para no repetirlo.
"""

import hashlib
import json
import sys
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

from comprobador import agente as modulo
from comprobador import extraer, series
from comprobador.agente import Agente
from comprobador.chat import Mensaje
from comprobador.eurostat import Instantanea
from comprobador.evaluar import wilson
from comprobador.rag import Semantico, SemanticoConceptos

DATOS = Path(__file__).parents[1] / "datos"
CACHE = Path.home() / ".comprobador" / "cache"


def recordar(clave: str, calcular: Callable[[], str]) -> str:
    """La clave incluye las instrucciones: si cambian, se vuelve a preguntar al modelo."""
    CACHE.mkdir(parents=True, exist_ok=True)
    ruta = CACHE / hashlib.sha256(f"{extraer.MODELO}|{clave}".encode()).hexdigest()
    if not ruta.exists():
        ruta.write_text(calcular(), encoding="utf-8")
    return ruta.read_text(encoding="utf-8")


class INEGuardado(series.INE):
    """Guarda en disco lo descargado hoy: repetir la medida no vuelve a pedirlo."""

    def pedir(self, ruta: str):
        clave = f"{date.today()}|{ruta}"
        return json.loads(recordar(clave, lambda: json.dumps(super(INEGuardado, self).pedir(ruta))))


def lector(texto: str) -> extraer.Ficha:
    crudo = recordar(extraer.INSTRUCCIONES + texto, lambda: extraer.leer(texto).model_dump_json())
    return extraer.Ficha.model_validate_json(crudo)


def elector(frase: str, lista: list[series.Serie]) -> list[int]:
    clave = series.INSTRUCCIONES + frase + "|".join(s.codigo + s.completa for s in lista)
    return json.loads(recordar(clave, lambda: json.dumps(series.elegir(frase, lista))))


def medidor(frase: str, serie: series.Serie) -> float:
    clave = series.MISMA_COSA + frase + serie.completa
    return float(recordar(clave, lambda: str(series.parecido(frase, serie))))


def redactor(frase: str) -> str:
    return recordar(modulo.REESCRIBIR + frase, lambda: modulo.reescribir(frase))


NOTAS = (
    "buena, la primera",
    "buena, entre las otras",
    "solo otras",
    "no propone",
    "calla bien",
    "ERROR",
)


def calificar(caso: dict, r, version: Agente) -> str:
    """Mira si entre las series que propone está la que da la cifra oficial."""
    if r.veredicto in ("correcto", "falso"):
        # Lo ha juzgado con una serie fija. Aquí ninguna frase es de esas.
        return "ERROR"
    if r.tipo != "confirmar":
        return "calla bien" if caso["veredicto"] == "no_comprobable" else "no propone"
    estado = version.grafo.get_state({"configurable": {"thread_id": r.hilo}}).values
    for puesto, o in enumerate(estado["opciones"]):
        if caso["real"] and abs(float(o.dato.valor) / caso["real"] - 1) <= 0.03:
            return NOTAS[0] if puesto == 0 else NOTAS[1]
    return "solo otras"


def main() -> None:
    partes = {a for a in sys.argv[1:] if a.isalpha()} - {"sinfiltro"} or {"ajuste"}
    corte = [int(a) for a in sys.argv if a.isdigit()]
    with (DATOS / "series.jsonl").open(encoding="utf-8") as f:
        casos = [c for c in map(json.loads, f) if c["parte"] in partes]
    casos = casos[slice(*corte)] if corte else casos

    datos = Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")
    # «sinfiltro» propone todo lo que elige el modelo: es como funcionaba antes.
    medir = (lambda *_: 1.0) if "sinfiltro" in sys.argv else medidor
    agente = Agente(
        datos, Semantico(), SemanticoConceptos(), INEGuardado(), lector, elector, redactor, medir
    )
    notas = Counter()
    for c in casos:
        r = agente.responder([Mensaje(de="usuario", texto=c["frase"])])
        nota = calificar(c, r, agente)
        notas[nota] += 1
        print(f"{c['id']} {c['frase'][:75]} | {nota}", flush=True)
        if "-v" in sys.argv or nota in ("solo otras", "no propone", "ERROR"):
            print("     " + "\n     ".join(p[:150] for p in r.pasos), flush=True)
    comprobables = sum(c["veredicto"] != "no_comprobable" for c in casos)
    bien = notas[NOTAS[0]] + notas[NOTAS[1]]
    print(f"{len(casos)} frases: { {n: notas[n] for n in NOTAS} }")
    if comprobables:
        bajo, alto = wilson(bien, comprobables)
        sin = len(casos) - comprobables
        print(f"  sin respuesta en el INE y no propone nada: {notas['calla bien']}/{sin}")
        print(
            f"  la buena entre las propuestas: {bien}/{comprobables}, IC 95 % {bajo:.0%}-{alto:.0%}"
        )


if __name__ == "__main__":
    main()
