"""python -m comprobador [E01 ...] | python -m comprobador --evaluar predicciones.jsonl"""

import argparse
import json
from pathlib import Path

from .eurostat import Instantanea
from .evaluar import metricas
from .modelos import Titular
from .verificar import se_cumple


def main() -> None:
    p = argparse.ArgumentParser(prog="comprobador", description=__doc__)
    p.add_argument("ids", nargs="*", help="titulares que mostrar (por defecto, todos)")
    p.add_argument("--evaluar", type=Path, help='JSONL con {"id": ..., "veredicto": ...}')
    p.add_argument("--datos", type=Path, default=Path("datos"))
    a = p.parse_args()

    lineas = (a.datos / "titulares.jsonl").read_text(encoding="utf-8").splitlines()
    titulares = [Titular.model_validate_json(x) for x in lineas]
    if a.evaluar:
        filas = [json.loads(x) for x in a.evaluar.read_text(encoding="utf-8").splitlines() if x]
        m = metricas(
            {t.id: t.veredicto.value for t in titulares}, {f["id"]: f["veredicto"] for f in filas}
        )
        print(json.dumps(m, indent=2, ensure_ascii=False))
        return

    if faltan := set(a.ids) - {t.id for t in titulares}:
        p.error(f"No existen: {', '.join(sorted(faltan))}")
    datos = Instantanea.cargar(a.datos / "eurostat.json")
    for t in titulares:
        if a.ids and t.id not in a.ids:
            continue
        print(f"{t.id} [{t.veredicto.value}] {t.titular}")
        if t.afirmacion:
            print(f"    {se_cumple(t.afirmacion, datos)[1]}")
        print(f"    {t.motivo}\n")


if __name__ == "__main__":
    main()
