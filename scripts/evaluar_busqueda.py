"""Mide si el buscador encuentra la tabla correcta del INE para cada frase.

python scripts/evaluar_busqueda.py            # frases de ajuste
python scripts/evaluar_busqueda.py prueba     # frases reservadas: solo para la medida final
"""

import sys
import time
from pathlib import Path

from comprobador.buscar import PorPalabras, cargar_catalogo, leer_casos, medir
from comprobador.evaluar import wilson

CASOS = Path(__file__).parents[1] / "datos" / "busqueda.jsonl"


def main() -> None:
    parte = "prueba" if "prueba" in sys.argv else "ajuste"
    casos, tablas = leer_casos(CASOS, parte), cargar_catalogo()
    print(f"{len(casos)} frases de {parte}, {len(tablas)} tablas\n")
    buscadores = {
        "palabras (BM25)": PorPalabras(tablas),
        "palabras y descripción (BM25)": PorPalabras(tablas, descripcion=True),
    }
    if "--sin-rag" not in sys.argv:
        from comprobador.rag import Semantico

        buscadores["significado (bge-m3 y pgvector)"] = Semantico()
    for nombre, buscador in buscadores.items():
        inicio = time.perf_counter()
        filas = medir(buscador, casos)
        ms = 1000 * (time.perf_counter() - inicio) / len(casos)
        n = len(filas)
        print(f"{nombre}, {ms:.0f} ms por frase")
        for k in (1, 5, 10):
            aciertos = sum(f["puesto"] is not None and f["puesto"] <= k for f in filas)
            bajo, alto = wilson(aciertos, n)
            print(f"  entre las {k:>2} primeras: {aciertos}/{n} (IC 95 %: {bajo:.0%}-{alto:.0%})")
        print(f"  MRR: {sum(1 / f['puesto'] for f in filas if f['puesto']) / n:.2f}")
        for f in filas:
            if "-v" in sys.argv:
                primera = f["hallado"][0].texto[:70] if f["hallado"] else "nada"
                print(f"    {f['puesto'] or '-':>2} {f['frase'][:60]} | {primera}")


if __name__ == "__main__":
    main()
