"""Chat local: python -m comprobador.web y abre http://127.0.0.1:8000"""

from datetime import date
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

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
    except ModeloNoDisponible as e:
        raise HTTPException(503, "El modelo local no responde. ¿Está abierto Ollama?") from e
    except httpx.HTTPError as e:
        raise HTTPException(503, "El INE no responde ahora mismo. Prueba dentro de un rato.") from e


class Confirmacion(BaseModel):
    hilo: str = Field(max_length=64)
    opcion: int = Field(ge=0)


@app.post("/api/confirmar")
def confirmar(c: Confirmacion) -> Respuesta:
    try:
        if agente is None:
            raise KeyError(c.hilo)
        return agente.confirmar(c.hilo, c.opcion)
    except KeyError as e:
        raise HTTPException(404, "Esa comprobación ya no existe. Escribe la frase otra vez.") from e


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
