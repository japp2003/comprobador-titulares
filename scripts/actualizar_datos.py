"""Compara los datos congelados con Eurostat y el INE. Con --guardar FUENTE, los escribe."""

import argparse
import json
from datetime import date
from pathlib import Path

from comprobador import eurostat, ine
from comprobador.modelos import Indicador

DATOS = Path(__file__).parents[1] / "datos"


def series_eurostat(viejas: list[dict]) -> list[dict]:
    return [eurostat.descargar(Indicador(v["indicador"]), v["geo"]) for v in viejas]


def series_ine(_: list[dict]) -> list[dict]:
    return [ine.descargar(indicador, variacion) for indicador, variacion in ine.SERIES]


FUENTES = {"eurostat": ("Eurostat", series_eurostat), "ine": ("INE", series_ine)}

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--guardar", choices=FUENTES, help="fuente cuyos datos se escriben")
a = p.parse_args()

for clave, (nombre, bajar) in FUENTES.items():
    ruta = DATOS / f"{clave}.json"
    doc = {"fuente": nombre, "nota": "", "series": []}
    if ruta.exists():
        doc = json.loads(ruta.read_text(encoding="utf-8"))
    viejas = {(s["conjunto"], s["geo"]): s["valores"] for s in doc["series"]}
    nuevas, cambios = bajar(doc["series"]), 0
    for s in nuevas:
        antes = viejas.get((s["conjunto"], s["geo"]), {})
        for periodo in sorted(antes.keys() | s["valores"].keys()):
            x, y = antes.get(periodo), s["valores"].get(periodo)
            if x != y:
                cambios += 1
                if antes:
                    print(f"{s['indicador']} {s['geo']} {periodo}: {x} -> {y}")
    print(f"{nombre}: {cambios} cambios")
    if a.guardar == clave:
        doc["series"] = nuevas
        doc["nota"] = f"Descargado con scripts/actualizar_datos.py el {date.today()}."
        ruta.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Guardado. Ejecuta pytest: si falla, hay etiquetas que revisar.")
