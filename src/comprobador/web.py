"""Chat local: python -m comprobador.web y abre http://127.0.0.1:8000"""

import logging
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .chat import Mensaje, Respuesta, responder
from .eurostat import Instantanea
from .extraer import ModeloNoDisponible
from .series import INE

DATOS = Path(__file__).parents[2] / "datos"
app = FastAPI(title="Comprobador de titulares")
datos = Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")
registro = logging.getLogger("uvicorn.error")


def abrir_agente():
    """Sin base de datos o LangGraph el chat funciona igual, pero solo con las series fijas."""
    try:
        from .agente import Agente
        from .rag import Semantico, SemanticoConceptos

        return Agente(datos, Semantico(), SemanticoConceptos(), INE())
    except Exception as e:
        registro.warning("Sin agente (%s). ¿Está arrancada la base?", type(e).__name__)
        return None


agente = abrir_agente()


class Peticion(BaseModel):
    mensajes: list[Mensaje] = Field(min_length=1, max_length=20)


@app.get("/")
def pagina() -> FileResponse:
    return FileResponse(Path(__file__).with_name("chat.html"))


@app.post("/api/chat")
def chat(p: Peticion) -> Respuesta:
    try:
        return agente.responder(p.mensajes) if agente else responder(p.mensajes, datos)
    except ModeloNoDisponible as e:
        raise HTTPException(503, "El modelo local no responde. ¿Está abierto Ollama?") from e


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
