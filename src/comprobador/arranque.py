"""Lo que comparten la página y el servidor MCP para ponerse en marcha."""

import logging

from .buscar import DATOS
from .eurostat import Instantanea
from .series import INE

registro = logging.getLogger(__name__)
datos = Instantanea.cargar(DATOS / "eurostat.json", DATOS / "ine.json")
ine = INE()


def abrir_agente():
    """Sin base de datos o LangGraph todo funciona igual, pero solo con las series fijas."""
    try:
        from .agente import Agente
        from .rag import Semantico, SemanticoConceptos

        return Agente(datos, Semantico(), SemanticoConceptos(), ine)
    except Exception as e:
        registro.warning("Sin agente (%s). ¿Está arrancada la base?", type(e).__name__)
        return None
