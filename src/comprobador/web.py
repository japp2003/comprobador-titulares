"""Chat local: python -m comprobador.web y abre http://127.0.0.1:8000"""

import os
from datetime import date
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import chat as reglas
from .arranque import abrir_agente, datos, ine
from .chat import Mensaje, Respuesta, responder
from .extraer import ModeloNoDisponible
from .fechas import valida

app = FastAPI(title="Comprobador de titulares")
agente = abrir_agente()


class Peticion(BaseModel):
    mensajes: list[Mensaje] = Field(min_length=1, max_length=20)
    fecha: date | None = None  # cuándo se dijo la frase


@app.get("/")
def pagina() -> FileResponse:
    return FileResponse(Path(__file__).with_name("chat.html"))


def _sin_servicio(e: Exception) -> HTTPException:
    if isinstance(e, ModeloNoDisponible):
        return HTTPException(503, "El modelo local no responde. ¿Está abierto Ollama?")
    return HTTPException(503, "El INE no responde ahora mismo. Prueba dentro de un rato.")


@app.post("/api/chat")
def chat(p: Peticion) -> Respuesta:
    try:
        valida(p.fecha)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    try:
        if agente:
            return agente.responder(p.mensajes, p.fecha)
        return responder(p.mensajes, datos, fecha=p.fecha, ine=ine)
    except (ModeloNoDisponible, httpx.HTTPError) as e:
        raise _sin_servicio(e) from e


class Confirmacion(BaseModel):
    hilo: str = Field(max_length=64)
    opcion: int = Field(ge=0)


@app.post("/api/confirmar")
def confirmar(c: Confirmacion) -> Respuesta:
    try:
        return (agente or reglas).confirmar(c.hilo, c.opcion)
    except KeyError as e:
        raise HTTPException(404, "Esa comprobación ya no existe. Escribe la frase otra vez.") from e
    except (ModeloNoDisponible, httpx.HTTPError) as e:  # si dice que no, se busca otra serie
        raise _sin_servicio(e) from e


if __name__ == "__main__":
    # Solo se ve desde este ordenador. En Docker escucha dentro del contenedor y compose lo limita.
    uvicorn.run(app, host=os.environ.get("COMPROBADOR_HOST", "127.0.0.1"), port=8000)
