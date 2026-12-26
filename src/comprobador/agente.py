"""El recorrido completo como un grafo de LangGraph.

    leer → reglas ─┬→ fin                       (hay que preguntar o no se puede juzgar)
                   ├→ entender → fin o buscar   (hay serie fija: se confirma antes de juzgar)
                   ├→ partir → fin              (varias cifras: se enseñan por separado)
                   ├→ proponer → fin            (no hay una cifra que comprobar)
                   └→ reescribir → buscar → elegir → comparar → confirmar → fin
                                     ↑        └── ninguna sirve ──┤
                                     └────────────────────────────┴→ proponer → fin

Busca a la vez tablas, con las palabras de la frase, y cifras concretas, con términos de
estadístico. Si ninguna serie sirve, vuelve atrás y cruza las consultas, sin repetir las que
descartó.

Tres frenos contra los veredictos con series equivocadas:
- Ningún veredicto sale sin confirmar. En `entender` se enseña qué se va a comparar cuando la serie
  es fija: en la décima medida, 3 de los 7 veredictos dados sin preguntar estaban mal.
- En `confirmar` el grafo se para y el usuario elige entre hasta tres series, sin ver el dato para
  no influirle. En la medida con frases nuevas, 7 de los 17 veredictos dados
  sin preguntar usaban otra serie.
- Que la cifra no cuadre no descarta una serie ni lleva a buscar otra. Sería pescar la que cuadre.
"""

import operator
import re
import uuid
from collections.abc import Callable
from datetime import date
from typing import Annotated, TypedDict

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .buscar import Buscador, Tabla
from .chat import (
    CON_TABLAS,
    NO_ES_ESO,
    Mensaje,
    Respuesta,
    con_fecha,
    con_serie,
    con_tablas,
    juzgar,
    pedir_confirmacion,
    preparar,
)
from .conceptos import BuscadorConceptos, con_versiones, series_posibles, unir
from .eurostat import Instantanea
from .extraer import (
    MODELO,
    OLLAMA,
    TEMAS,
    VARIOS_ANIOS,
    Ficha,
    FichaRevisada,
    leer,
    normalizar,
    quitar_inventos,
)
from .fechas import INEEnFecha, datos_en_fecha, valida
from .ine import SERIES as SERIES_FIJAS
from .modelos import Indicador, Veredicto
from .nombres import describir, nombre_claro
from .organismos import FUERA, de_otro
from .partir import RECORD as RECORD_FINAL
from .partir import con_la_fecha, fiables, mismo_dato, partir
from .principales import REPETIDAS, general, principales, sueltas
from .series import (
    ANIO_SUELTO,
    INE,
    MAX_OPCIONES,
    Cambio,
    Dato,
    Dicho,
    Elector,
    Resultado,
    Serie,
    buscar_tablas,
    candidatas,
    cifras,
    como_cambio,
    comparar,
    elegir,
    falta_anio,
    leer_cifra,
    misma_unidad,
    ocultar_cifra,
    parecido,
    sin_partida,
)

MAX_BUSQUEDAS = 2
DESDE_CUANDO = (
    "¿Desde cuándo? Dime un año, «en el último año» o un trimestre, como «en el tercer trimestre "
    "de 2026»."
)
ANIO_DEL_PERIODO = "¿De qué año es ese dato?"
MESES_SUELTOS = "varios meses o una variación mensual"
# Por debajo de este parecido, la serie no se propone. Elegido con 94 frases ya usadas: conserva
# 46 de 48 series buenas y se calla en 21 de las 29 frases sin respuesta en el INE (antes, en 6).
UMBRAL = 0.3
# Lo único que se puede recuperar del estado guardado mientras se espera la respuesta del usuario.
GUARDADOS = [
    (c.__module__, c.__name__)
    for c in (
        Mensaje,
        Respuesta,
        FichaRevisada,
        Dicho,
        Tabla,
        Serie,
        Dato,
        Cambio,
        Resultado,
        Veredicto,
    )
]

REESCRIBIR = """Traduces una frase de la calle al lenguaje del catálogo de tablas de un instituto de
estadística. La búsqueda con las palabras de la frase no ha encontrado nada útil.
Escribe solo el nombre técnico del indicador y un par de sinónimos, en menos de 15 palabras.
No respondas a la frase, no des cifras y no cambies de tema.
Ejemplos:
"Cada español tira X kilos de comida" -> desperdicio alimentario por persona, residuos de alimentos
"Hay X coches por familia" -> parque de turismos, vehículos por hogar"""


class Estado(TypedDict, total=False):
    mensajes: list[Mensaje]
    fecha: date | None  # cuándo se dijo; sin ella, se usan los datos de hoy
    frase: str
    ficha: FichaRevisada
    dicho: Dicho | None
    tecnica: str
    busquedas: int
    tablas: list[Tabla]
    series: list[Serie]
    elegidas: list[Serie]
    anadidas: list[str]
    opciones: list[Resultado]
    aceptada: bool
    respuesta: Respuesta
    ajena: bool
    # Estos se acumulan de un paso a otro en vez de sustituirse.
    descartadas: Annotated[list[str], operator.add]
    pasos: Annotated[list[str], operator.add]


def reescribir(frase: str) -> str:
    r = httpx.post(
        OLLAMA,
        json={
            "model": MODELO,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": 50},
            "messages": [
                {"role": "system", "content": REESCRIBIR},
                {"role": "user", "content": f'"{frase}" ->'},
            ],
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["message"]["content"].strip().split("\n")[0]


def _buscable(f: FichaRevisada, dicho: Dicho | None = None) -> bool:
    """Los detalles que no impiden buscar un cambio en las tablas del INE."""
    if f.detalle == MESES_SUELTOS and dicho and (dicho.periodo or dicho.hace):
        return True  # también «en los últimos 12 meses»
    return not f.detalle or f.detalle in CON_TABLAS | {VARIOS_ANIOS, "una parte del índice"}


RECORD = "una tendencia o un récord"
SIN_SUJETO = r"de (?:l[oa]s (?:que|cuales)|ell[oa]s)\b"


def _citadas(frase: str, dicho: Dicho) -> list[Serie]:
    """Las series puestas a mano que sirven para esta cuenta."""
    if not (dicho.acumula or dicho.periodo):
        return []
    return [s for s in principales(frase) if misma_unidad(s, dicho)]


def _con_record(frase: str, detalle: str) -> bool:
    """«Récord de turistas en 2025, con 96 millones»: la cifra se puede comprobar; el récord, no."""
    t = frase.lower()
    return (
        detalle == RECORD
        and bool(re.search(r"récord|históric", t))
        and not re.search(r"consecutiv|encaden|\blleva\b|\bnunca\b", t)
    )


def _avisar_record(r: Respuesta, detalle: str | None) -> Respuesta:
    if detalle != RECORD:
        return r
    aviso = "Solo compruebo la cifra, no si es un récord."
    return r.model_copy(update={"supuestos": [*r.supuestos, aviso]})


def completar(mensajes: list[Mensaje]) -> list[Mensaje]:
    """Une la frase y la respuesta a «¿Desde qué año?» en una sola frase."""
    if len(mensajes) < 3 or mensajes[-2].texto not in (DESDE_CUANDO, ANIO_DEL_PERIODO):
        return mensajes
    frase, dicho = mensajes[0].texto.rstrip(" ."), mensajes[-1].texto.strip(" .")
    if m := re.fullmatch(r"(?:en |el |el año |en el año )?((?:19|20)\d\d)", dicho, re.I):
        dicho = f"{'en' if mensajes[-2].texto == ANIO_DEL_PERIODO else 'desde'} {m[1]}"
    return [Mensaje(de="usuario", texto=f"{frase} {dicho}")]


# "En el último trimestre", sin más, es el último publicado. "El último del año" es el cuarto.
ULTIMO_TRIMESTRE = (
    r"\b(en|durante) (?:(?:el|este) último trimestre\b(?! del?\b)"
    r"|(?:el|este) trimestre\b(?! (?:del?|anterior|previo|pasado)\b))"
)
_CON_TRIMESTRES = [
    (TEMAS["pib"], SERIES_FIJAS[Indicador.PIB, "trimestral"][0]),
    (r"\bparo\b|parad[oa]s|desemple|emple|ocupad|trabaj|asalariad", "EPA395871"),
]


def con_trimestre(mensajes: list[Mensaje], ine: INE) -> list[Mensaje]:
    """Pone nombre al «último trimestre»: el último que había publicado de ese tema."""
    frase = mensajes[0].texto
    t = frase.lower()
    if not re.search(ULTIMO_TRIMESTRE, t) or re.search(ANIO_SUELTO, " ".join(textos(mensajes))):
        return mensajes
    codigo = next((c for patron, c in _CON_TRIMESTRES if re.search(patron, t)), None)
    if codigo is None:
        return mensajes
    try:
        datos = ine.pedir(f"DATOS_SERIE/{codigo}?nult=80")["Data"]
        ultimo = max((d for d in datos if d["Valor"] is not None), key=lambda d: d["Fecha"])
        orden = ("primer", "segundo", "tercer", "cuarto")[ultimo["FK_Periodo"] - 19]
    except (httpx.HTTPError, KeyError, ValueError, IndexError, TypeError):
        return mensajes
    cual = rf"\1 el {orden} trimestre de {ultimo['Anyo']}"
    frase = re.sub(ULTIMO_TRIMESTRE, cual, frase, flags=re.I)
    return [mensajes[0].model_copy(update={"texto": frase}), *mensajes[1:]]


def textos(mensajes: list[Mensaje]) -> list[str]:
    return [m.texto for m in mensajes if m.de == "usuario"]


def acumula(e: Estado) -> bool:
    """Un cambio de varios años no está en las series fijas, salvo si ya lo han juzgado."""
    f, dicho = e["ficha"], e["dicho"]
    if dicho is None or not dicho.varios_anios or {f.pais, f.pais_ref} - {"ES", None}:
        return False
    if not _buscable(f, dicho):
        return False
    if dicho.cuenta == "suma":
        return True  # las reglas fijas leen un año, no suman varios
    juzgada = e["respuesta"].veredicto in (Veredicto.CORRECTO, Veredicto.FALSO)
    if e["respuesta"].veredicto == Veredicto.FALSO and f.indicador == "paro" and not dicho.anio:
        return True  # las reglas comparan un solo trimestre, y con otro podría cumplirse
    return not (juzgada and dicho.desde and not f.ya_es_variacion)


def sin_versiones_viejas(opciones: list[Resultado]) -> list[Resultado]:
    """De dos series con el mismo nombre, solo la que llega más lejos.

    Si la frase dice el año, un dato suelto ya es de ese año y no hay nada que quitar.
    """
    fin = {}
    hasta = lambda r: re.search(r"\d{4}", r.cambio.fin if r.cambio else r.dato.periodo)[0]  # noqa: E731
    for r in opciones:
        nombre = nombre_claro(r.serie)
        fin[nombre] = max(fin.get(nombre, ""), hasta(r))
    return [r for r in opciones if hasta(r) == fin[nombre_claro(r.serie)]]


class Agente:
    def __init__(
        self,
        datos: Instantanea,
        buscador: Buscador,
        conceptos: BuscadorConceptos,
        ine: INE,
        lector: Callable[[str], Ficha] = leer,
        elector: Elector = elegir,
        redactor: Callable[[str], str] = reescribir,
        medidor: Callable[[str, Serie], float] = parecido,
        max_busquedas: int = MAX_BUSQUEDAS,
        partidor: Callable[[str], list[str]] = partir,
    ):
        self.datos, self.buscador, self.ine = datos, buscador, ine
        self.conceptos = conceptos
        self.lector, self.elector, self.redactor = lector, elector, redactor
        self.medidor, self.max_busquedas = medidor, max_busquedas
        self.partidor = partidor
        self.memoria = InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=GUARDADOS))
        self.grafo = self._montar()

    def _montar(self):
        g = StateGraph(Estado)
        for nombre in (
            "leer",
            "reglas",
            "partir",
            "entender",
            "buscar",
            "elegir",
            "comparar",
            "confirmar",
            "reescribir",
            "proponer",
        ):
            g.add_node(nombre, getattr(self, f"_{nombre}"))
        g.add_edge(START, "leer")
        g.add_edge("leer", "reglas")
        g.add_conditional_edges(
            "reglas", self._tras_reglas, ["partir", "entender", "reescribir", "proponer", END]
        )
        g.add_conditional_edges("entender", self._tras_entender, ["reescribir", END])
        g.add_edge("partir", END)
        g.add_edge("reescribir", "buscar")
        g.add_edge("buscar", "elegir")
        g.add_conditional_edges("elegir", self._tras_elegir, ["comparar", "buscar", "proponer"])
        g.add_conditional_edges(
            "comparar", self._tras_comparar, ["confirmar", "buscar", "proponer"]
        )
        g.add_conditional_edges("confirmar", self._tras_confirmar, ["proponer", END])
        g.add_edge("proponer", END)
        return g.compile(checkpointer=self.memoria)

    def responder(self, mensajes: list[Mensaje], fecha: date | None = None) -> Respuesta:
        entrada = {"mensajes": completar(mensajes), "fecha": valida(fecha)}
        return self._seguir(entrada, uuid.uuid4().hex)

    def confirmar(self, hilo: str, opcion: int) -> Respuesta:
        """Sigue una comprobación en espera con la serie elegida (0, ninguna).

        KeyError si la comprobación ya no existe o la opción no es válida.
        """
        estado = self.grafo.get_state({"configurable": {"thread_id": hilo}})
        if not estado.next or not 0 <= opcion <= len(estado.tasks[0].interrupts[0].value):
            raise KeyError(hilo)
        return self._seguir(Command(resume=opcion), hilo)

    def _seguir(self, entrada, hilo: str) -> Respuesta:
        final = self.grafo.invoke(entrada, {"configurable": {"thread_id": hilo}})
        if parada := final.get("__interrupt__"):
            if "opciones" not in final:  # aún no se ha buscado: espera en `entender`
                return pedir_confirmacion(final["respuesta"], hilo)
            # «Acumulada» sí la entiende el buscador: calcula el cambio entre las dos fechas.
            dudas = [p for p in final["ficha"].sin_reconocer if not p.startswith("acumulad")]
            raras = " ni ".join(f"«{p}»" for p in dudas[:3])
            aviso = f" No entiendo {raras}: si cambia lo que se mide, elige «Ninguna»."
            return Respuesta(
                tipo="confirmar",
                texto="¿Cuál de estas cifras mide lo que dice tu frase?" + (aviso if raras else ""),
                opciones=parada[0].value,
                hilo=hilo,
                pasos=final["pasos"],
            )
        self.memoria.delete_thread(hilo)
        respuesta = con_fecha(final["respuesta"], final.get("fecha"))
        return respuesta.model_copy(update={"pasos": final["pasos"]})

    def _ine(self, e: Estado) -> INE:
        """El INE de hoy o, si se sabe cuándo se dijo la frase, el de aquel día."""
        return INEEnFecha(self.ine, e["fecha"]) if e.get("fecha") else self.ine

    # Nodos: cada uno devuelve solo lo que cambia del estado.

    def _leer(self, e: Estado) -> Estado:
        mensajes = con_trimestre(e["mensajes"], self._ine(e))
        conversacion, dicho = preparar(mensajes)
        ficha = quitar_inventos(self.lector(conversacion), dicho)
        return {
            "ficha": ficha,
            "mensajes": mensajes,
            "frase": mensajes[0].texto,
            "pasos": [f"Leo la frase. Tema: {ficha.indicador}."],
        }

    def _reglas(self, e: Estado) -> Estado:
        datos = datos_en_fecha(self.datos, self._ine(e)) if e.get("fecha") else self.datos
        f, respuesta = e["ficha"], juzgar(e["ficha"], datos)
        de_aqui = not {f.pais, f.pais_ref} - {"ES", None}
        falta = respuesta.tipo == "veredicto" and respuesta.veredicto != Veredicto.CORRECTO
        if respuesta.veredicto not in (Veredicto.CORRECTO, Veredicto.FALSO):
            if ajena := self._ajena(e["frase"]):
                return {"respuesta": ajena, "dicho": leer_cifra(e["frase"]), "ajena": True}
        # «¿De qué año a qué año?» también se resuelve preguntando desde cuándo.
        falta = falta or respuesta.tipo == "pregunta" and leer_cifra(e["frase"]) is not None
        if falta and de_aqui and _buscable(f) and sin_partida(e["frase"]):
            respuesta = Respuesta(tipo="pregunta", texto=DESDE_CUANDO)
        dicho = leer_cifra(e["frase"])
        callada = respuesta.veredicto == Veredicto.NO_COMPROBABLE and not respuesta.posible_revision
        if callada and de_aqui and _buscable(f, dicho) and falta_anio(dicho):
            respuesta = Respuesta(tipo="pregunta", texto=ANIO_DEL_PERIODO)
        return {"respuesta": respuesta, "dicho": dicho, "busquedas": 0}

    def _ajena(self, frase: str) -> Respuesta | None:
        """La respuesta para lo que no publica el INE."""
        if hallado := de_otro(frase):
            que, quien = hallado
            nombre = quien.nombre.removeprefix("el ").removeprefix("la ")
            return Respuesta(
                tipo="veredicto",
                veredicto=Veredicto.NO_COMPROBABLE,
                texto=f"No lo puedo comprobar: el INE no publica {que}. Búscalo en {quien.nombre}.",
                fuentes=[{"nombre": nombre, "url": quien.url}],
            )
        if re.search(FUERA, frase.lower()):
            return Respuesta(
                tipo="veredicto",
                veredicto=Veredicto.NO_COMPROBABLE,
                texto="Fuera de España solo puedo comprobar paro, inflación, PIB y vivienda.",
            )
        return None

    def _entender(self, e: Estado) -> Estado:
        """Se para antes de dar el veredicto de una regla fija."""
        if interrupt([e["respuesta"].lectura]):
            return {"aceptada": True, "pasos": ["Confirmas lo que comparo."]}
        no = Respuesta(tipo="veredicto", veredicto=Veredicto.NO_COMPROBABLE, texto=NO_ES_ESO)
        return {"aceptada": False, "respuesta": no, "pasos": ["Dices que no es eso."]}

    def _partir(self, e: Estado) -> Estado:
        partes = mismo_dato(e["frase"])
        sin_record = bool(partes) and bool(re.search(RECORD_FINAL, e["frase"], re.I))
        if partes or fiables(e["frase"], partes := self.partidor(e["frase"])):
            # «De las que 120.000 son jóvenes» no se entiende sola: no se ofrece.
            enteras = [p for p in partes if not re.match(SIN_SUJETO, p, re.I)] or partes
            avisos = " El récord no lo compruebo." if sin_record else ""
            if len(enteras) < len(partes):
                avisos += " Quito lo que no se entiende por separado."
            return {
                "respuesta": Respuesta(
                    tipo="partes",
                    texto=f"Tu frase lleva {len(partes)} cifras. ¿Cuál compruebo?" + avisos,
                    opciones=con_la_fecha(e["frase"], enteras),
                ),
                "pasos": ["Separo la frase en afirmaciones de una cifra."],
            }
        paso = {"pasos": ["No consigo separar las cifras sin cambiar lo que dice la frase."]}
        if e["respuesta"].tipo == "pregunta" or e.get("ajena"):
            return paso
        texto = "Tu frase lleva varias cifras y no sé separarlas. Prueba con una sola."
        return paso | {"respuesta": e["respuesta"].model_copy(update={"texto": texto})}

    def _reescribir(self, e: Estado) -> Estado:
        tecnica = self.redactor(ocultar_cifra(e["frase"]))
        return {"tecnica": tecnica, "pasos": [f"En términos de estadístico: «{tecnica}»."]}

    def _buscar(self, e: Estado) -> Estado:
        """Junta tablas y cifras concretas. La segunda vez cruza las consultas."""
        frase, tecnica, dicho = e["frase"], e["tecnica"], e["dicho"]
        pasos = []
        if calculable := como_cambio(dicho, frase):
            if e["busquedas"]:
                dicho = calculable
                pasos = ["No hay una serie con esa variación: busco la cantidad para calcularla."]
            elif _citadas(frase, calculable):
                dicho = calculable
                pasos = ["Es una cifra muy citada: calculo su variación con la cantidad."]
        para_tablas, para_cifras = (frase, tecnica) if e["busquedas"] == 0 else (tecnica, frase)
        tablas = buscar_tablas(para_tablas, self.buscador)
        # Las palabras técnicas ayudan a reconocer las partes del nombre de una serie.
        palabras = frase if para_tablas == frase else f"{frase} {re.sub(r'[0-9]+', ' ', tecnica)}"
        series = unir(
            candidatas(palabras, dicho, tablas, self.ine),
            series_posibles(para_cifras, frase, dicho, self.conceptos),
        )
        primeras = _citadas(frase, dicho) or sueltas(frase, dicho)
        if primeras:
            sobran = {p.codigo for p in primeras} | REPETIDAS
            series = primeras + [s for s in series if s.codigo not in sobran]
        if de_siempre := general(e["ficha"].tema_dudoso, dicho):
            series = de_siempre + [s for s in series if s.codigo != de_siempre[0].codigo]
        series = [s for s in series if s.codigo not in e.get("descartadas", [])]
        return {
            "tablas": e.get("tablas") or tablas,
            "series": series,
            "dicho": dicho,
            "busquedas": e["busquedas"] + 1,
            "pasos": [*pasos, f"Búsqueda {e['busquedas'] + 1}: {len(series)} series posibles."],
        }

    def _elegir(self, e: Estado) -> Estado:
        numeros = self.elector(ocultar_cifra(e["frase"]), e["series"]) if e["series"] else []
        # El modelo a veces solo elige la tasa total. Esta también pasa por el filtro de parecido.
        fijas = {
            s.codigo
            for s in general(e["ficha"].tema_dudoso, e["dicho"]) + sueltas(e["frase"], e["dicho"])
        }
        faltan = [i for i, s in enumerate(e["series"], 1) if s.codigo in fijas and i not in numeros]
        if faltan:
            numeros = [*numeros[: MAX_OPCIONES - len(faltan)], *faltan]
        citadas = [s for s in _citadas(e["frase"], e["dicho"]) if s in e["series"]]
        if not numeros and not (citadas and e["dicho"].periodo):
            return {
                "elegidas": [],
                "descartadas": [s.codigo for s in e["series"]],
                "pasos": ["Ninguna mide lo que dice la frase."],
            }
        elegidas = [e["series"][n - 1] for n in numeros]
        anadidas = []
        if citadas:
            # Si el modelo se deja la más citada, se añade y pasa por el mismo filtro de parecido.
            codigos = {s.codigo for s in elegidas}
            faltan = [s for s in citadas if s.codigo not in codigos]
            elegidas = [*elegidas[: MAX_OPCIONES - len(faltan)], *faltan]
            anadidas = [s.codigo for s in faltan]
        return {
            "elegidas": elegidas,
            "anadidas": anadidas,
            "pasos": [f"Podría ser {s.codigo}: {s.nombre}" for s in elegidas],
        }

    def _comparar(self, e: Estado) -> Estado:
        """Quita las que no tienen el dato o miden otra cosa, nunca las que no cuadran."""
        opciones, vistos, descartes = [], set(), []
        for serie in e["elegidas"]:
            r = comparar(e["frase"], e["dicho"], serie, self._ine(e))
            if r.dato is None and (completa := con_versiones(serie)) is not serie:
                r = comparar(e["frase"], e["dicho"], completa, self._ine(e))
            if r.se_cumple is None and not (
                r.otra_magnitud or r.incompleto or r.hace_poco or r.revisado or r.dudoso
            ):
                descartes.append((serie.codigo, r.motivo))
            elif (r.dato.valor, r.dato.periodo) not in vistos:
                vistos.add((r.dato.valor, r.dato.periodo))
                opciones.append(r)
        opciones = sin_versiones_viejas(opciones)
        frase = ocultar_cifra(e["frase"])
        # Las de la lista hecha a mano ya se sabe qué miden: basta con que el modelo las elija.
        citadas = {s.codigo for s in _citadas(frase, e["dicho"])}
        fijas = citadas - set(e.get("anadidas", []))
        puntuadas = [
            (1.0 if r.serie.codigo in fijas else self.medidor(frase, r.serie), r) for r in opciones
        ]
        # El filtro también quita las buenas: «Electricidad» en una frase sobre la electricidad. Las
        # puestas a mano se ofrecen siempre, sin subirlas de puesto, y decide la persona.
        a_mano = citadas | {s.codigo for s in sueltas(e["frase"], e["dicho"])}
        puntuadas = [(max(p, UMBRAL) if r.serie.codigo in a_mano else p, r) for p, r in puntuadas]
        descartes += [(r.serie.codigo, "mide otra cosa") for p, r in puntuadas if p < UMBRAL]
        # La que más se parece, la primera. No se mira si la cifra cuadra.
        puntuadas.sort(key=lambda x: -x[0])
        return {
            "opciones": [r for p, r in puntuadas if p >= UMBRAL],
            "descartadas": [codigo for codigo, _ in descartes],
            "pasos": [f"Descarto {codigo}: {motivo}." for codigo, motivo in descartes],
        }

    def _confirmar(self, e: Estado) -> Estado:
        # Aquí se para el grafo hasta que el usuario responde: 0 es "ninguna".
        n = interrupt([describir(r.serie, r.dato, r.cambio, r.dicho) for r in e["opciones"]])
        if n == 0:
            return {"aceptada": False, "pasos": ["Dices que ninguna mide eso."]}
        r = e["opciones"][n - 1]
        return {
            "aceptada": True,
            "respuesta": _avisar_record(con_serie(r), e["ficha"].detalle),
            "pasos": [f"Eliges {r.serie.codigo}. Leo el dato y lo comparo."],
        }

    def _proponer(self, e: Estado) -> Estado:
        tablas = (e.get("tablas") or buscar_tablas(e["frase"], self.buscador))[:3]
        # Las reglas fijas pudieron juzgarla con otro periodo: sin serie no hay veredicto.
        previa = Respuesta(
            tipo="veredicto", veredicto=Veredicto.NO_COMPROBABLE, texto=e["respuesta"].texto
        )
        return {
            "respuesta": con_tablas(previa, tablas, buscado=e["busquedas"] > 0),
            "pasos": ["No puedo juzgarla: propongo tablas."],
        }

    # Decisiones.

    def _tras_reglas(self, e: Estado) -> str:
        f = e["ficha"]
        if e["respuesta"].texto in (DESDE_CUANDO, ANIO_DEL_PERIODO):
            return END
        if self._varias_cifras(e):
            return "partir"
        if e.get("ajena"):
            return END
        if acumula(e):
            return "reescribir"
        detalle = f.detalle or ""
        parados = f.indicador == "paro" and f.medida_paro == "personas"
        if not (f.indicador == "otro" or detalle in CON_TABLAS or parados):
            return "entender" if e["respuesta"].lectura else END
        if "Interior" in detalle:
            # Las entradas irregulares no están en el INE: proponer tablas despistaría.
            return END
        if detalle == MESES_SUELTOS and e["dicho"] and e["dicho"].periodo:
            return "reescribir"
        if e["dicho"] and _con_record(e["frase"], detalle):
            return "reescribir"
        # Un récord o una tendencia no se comprueban con un solo dato.
        comprobable = e["dicho"] is not None and (not detalle or detalle in CON_TABLAS)
        return "reescribir" if comprobable else "proponer"

    def _tras_entender(self, e: Estado) -> str:
        """Si el año está claro, lo que falla es la medida y se busca otra. Si no, falta el año."""
        f, dicho = e["ficha"], e["dicho"]
        de_aqui = not {f.pais, f.pais_ref} - {"ES", None}
        con_anio = dicho is not None and (dicho.anio or dicho.desde)
        otra = not e["aceptada"] and de_aqui and con_anio and _buscable(f, dicho)
        return "reescribir" if otra else END

    def _varias_cifras(self, e: Estado) -> bool:
        """Solo si las reglas no la han juzgado: ellas ya entienden «del 15 al 10 %»."""
        r = e["respuesta"]
        juzgada = r.veredicto in (Veredicto.CORRECTO, Veredicto.FALSO) or r.posible_revision
        sola = len(e["mensajes"]) == 1
        return sola and not juzgada and len(cifras(normalizar(e["frase"]).lower())) > 1

    def _tras_elegir(self, e: Estado) -> str:
        return "comparar" if e["elegidas"] else self._otra_vez(e)

    def _tras_comparar(self, e: Estado) -> str:
        return "confirmar" if e["opciones"] else self._otra_vez(e)

    def _tras_confirmar(self, e: Estado) -> str:
        return END if e["aceptada"] else "proponer"

    def _otra_vez(self, e: Estado) -> str:
        return "buscar" if e["busquedas"] < self.max_busquedas else "proponer"
