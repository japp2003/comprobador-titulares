"""Descarga del INE la lista de tablas y la guarda como catálogo para el buscador.

    python scripts/crear_catalogo.py

Quita las tablas cerradas hace años y junta las que se llaman igual dentro de una operación.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

API = "https://servicios.ine.es/wstempus/js/ES"
DATOS = Path(__file__).parents[1] / "datos"
SALIDA = DATOS / "catalogo_ine.jsonl"
DESCRIPCIONES = DATOS / "operaciones_ine.json"
LARGO_DESCRIPCION = 400
ULTIMO_ANIO_MINIMO = 2023


def pedir(cliente: httpx.Client, ruta: str) -> list[dict]:
    r = cliente.get(f"{API}/{ruta}")
    r.raise_for_status()
    return r.json() if r.text.strip() else []


def limpiar(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", texto)).strip()


def agrupar(operaciones: list[dict], tablas: list[list[dict]]) -> list[dict]:
    grupos: dict[tuple[str, str], dict] = {}
    for op, lista in zip(operaciones, tablas, strict=True):
        for t in lista:
            fin = t.get("Anyo_Periodo_fin")
            if fin and int(fin) < ULTIMO_ANIO_MINIMO:
                continue
            nombre = limpiar(t["Nombre"])
            ficha = grupos.setdefault(
                (op["Codigo"], nombre.lower().rstrip(".")),
                {
                    "operacion": op["Codigo"],
                    "nombre_operacion": limpiar(op["Nombre"]),
                    "tabla": nombre,
                    "ids": [],
                },
            )
            ficha["ids"].append(t["Id"])
    return list(grupos.values())


def main() -> None:
    with httpx.Client(timeout=40, follow_redirects=True) as cliente:
        operaciones = pedir(cliente, "OPERACIONES_DISPONIBLES")
        with ThreadPoolExecutor(6) as ex:
            tablas = list(
                ex.map(lambda o: pedir(cliente, f"TABLAS_OPERACION/{o['Id']}"), operaciones)
            )
    fichas = agrupar(operaciones, tablas)
    SALIDA.write_text(
        "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in fichas), encoding="utf-8"
    )
    usadas = {f["operacion"] for f in fichas}
    textos = {
        o["Codigo"]: limpiar(o.get("Descripcion") or "")[:LARGO_DESCRIPCION]
        for o in operaciones
        if o["Codigo"] in usadas
    }
    DESCRIPCIONES.write_text(
        json.dumps(textos, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8"
    )
    total = sum(len(t) for t in tablas)
    print(f"{date.today()}: {total} tablas del INE, {len(fichas)} en el catálogo")


if __name__ == "__main__":
    main()
