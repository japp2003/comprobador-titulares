"""Rehace datos/conceptos_ine.jsonl.gz: las cifras generales de cada tabla del catálogo.

    python scripts/crear_conceptos.py       # unos 9 minutos; si se corta, sigue donde iba

Lee la lista de series de cada tabla en la API del INE. Las tablas enormes se cortan:
son de detalle y sus totales salen también en otras más pequeñas.
"""

import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from comprobador.buscar import Tabla, cargar_catalogo
from comprobador.conceptos import FUERA, agrupar, generales, guardar
from comprobador.series import API

PARCIAL = Path.home() / ".comprobador" / "series_con_unidad.jsonl.gz"
MAX_BYTES = 3_000_000


def leer(cliente: httpx.Client, tabla: Tabla) -> list[dict] | None:
    """Código, nombre y periodicidad de cada serie. None si falla la red: se reintenta otro día."""
    # A veces la versión más nueva de una tabla está vacía y sirve la anterior.
    for i in sorted(tabla.ids, reverse=True)[:3]:
        try:
            with cliente.stream("GET", f"{API}/SERIES_TABLA/{i}") as r:
                if r.status_code >= 500:
                    return None
                cuerpo = bytearray()
                for trozo in r.iter_bytes():
                    cuerpo += trozo
                    if len(cuerpo) > MAX_BYTES:
                        return []
            crudas = json.loads(cuerpo) if cuerpo.strip() else []
        except httpx.HTTPError:
            return None
        except ValueError:
            continue
        if isinstance(crudas, list) and crudas:
            return [
                {k: c.get(k) for k in ("COD", "Nombre", "FK_Periodicidad", "FK_Unidad")}
                for c in crudas
            ]
    return []


def main() -> None:
    tablas = {max(t.ids): t for t in cargar_catalogo() if t.operacion not in FUERA}
    hechas = {}
    if PARCIAL.exists():
        with gzip.open(PARCIAL, "rt", encoding="utf-8") as f:
            for linea in f:
                d = json.loads(linea)
                hechas[d["id"]] = d["series"]
    faltan = [t for i, t in tablas.items() if i not in hechas]
    with (
        httpx.Client(timeout=30, follow_redirects=True) as cliente,
        gzip.open(PARCIAL, "at", encoding="utf-8") as f,
        ThreadPoolExecutor(6) as ex,
    ):
        for n, (t, crudas) in enumerate(
            zip(faltan, ex.map(lambda t: leer(cliente, t), faltan), strict=True), 1
        ):
            if crudas is not None:
                hechas[max(t.ids)] = crudas
                f.write(json.dumps({"id": max(t.ids), "series": crudas}) + "\n")
            if n % 200 == 0:
                print(f"{n}/{len(faltan)}", flush=True)
    conceptos = agrupar(
        (tablas[i], generales(tablas[i], c)) for i, c in sorted(hechas.items()) if i in tablas and c
    )
    guardar(conceptos)
    print(f"{len(hechas.keys() & tablas)} de {len(tablas)} tablas, {len(conceptos)} conceptos")


if __name__ == "__main__":
    main()
