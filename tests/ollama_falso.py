"""Hace de Ollama para probar Docker sin descargar los modelos (5 GB).

    python tests/ollama_falso.py [puerto]

Los vectores no significan nada y siempre lee la misma frase: sirve para comprobar que las piezas se
hablan, no que acierten.
"""

import json
import random
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FICHA = {
    "indicador": "paro",
    "forma": "nivel",
    "precision": "exacta",
    "medida_paro": "tasa",
    "pais": "ES",
    "anio": 2025,
    "cifra": 10.5,
}


def vector(texto: str) -> list[float]:
    azar = random.Random(texto)
    v = [azar.gauss(0, 1) for _ in range(1024)]
    largo = sum(x * x for x in v) ** 0.5
    return [round(x / largo, 5) for x in v]


def responder(ruta: str, peticion: dict) -> dict:
    if ruta == "/api/embed":
        textos = peticion["input"]
        textos = [textos] if isinstance(textos, str) else textos
        return {"model": peticion["model"], "embeddings": [vector(t) for t in textos]}
    # Al elegir serie devuelve una lista vacía: ninguna.
    pedidos = peticion.get("format", {}).get("properties", {})
    campos = {k: [] if v.get("type") == "array" else None for k, v in pedidos.items()}
    return {"message": {"role": "assistant", "content": json.dumps(campos | FICHA)}}


class Manejador(BaseHTTPRequestHandler):
    def do_POST(self):
        peticion = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cuerpo = json.dumps(responder(self.path, peticion)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else 11434
    ThreadingHTTPServer(("0.0.0.0", puerto), Manejador).serve_forever()
