# Comprobador de titulares

Contrasta frases de políticos y titulares sobre España con datos del INE y Eurostat, y da un
veredicto: **correcto, falso, engañoso o no comprobable**.

> **Estado: primer chat local.** Un modelo abierto lee el titular y el código hace la cuenta.
> Para otros temas, un agente propone hasta tres series del INE, eliges una y juzga la cifra.
> Todavía no detecta titulares engañosos, y falta medir los 30 titulares etiquetados.

## Idea

El LLM entiende el titular; **la cuenta la hace código**. Toda afirmación se reduce a una forma:

    dato(país, año)  > | < | ≈  valor
    dato(país, año)  > | < | ≈  factor × dato(otro país u otro año)

"El paro español casi duplicó la media europea en 2024" es `paro ES 2024 ≈ 2 × paro UE 2024`.

## Probarlo

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m comprobador E03 E21        # la cuenta de dos titulares
pytest                               # etiquetas frente a datos
python scripts/actualizar_datos.py   # compara con Eurostat y el INE en vivo
python -m comprobador --evaluar predicciones.jsonl
```

### Chat

Necesita [Ollama](https://ollama.com) abierto. Todo se ejecuta en tu ordenador.

```bash
ollama pull qwen3.5:4b
python -m comprobador.web            # http://127.0.0.1:8000
```

La respuesta es una frase ("Según el INE, en 2024 nacieron 318.005 niños en España…") que escribe el código
con plantillas, no el modelo, para que no pueda inventar cifras.

Si falta el país, el año o la medida, pregunta. El código descarta países, años y cifras que el
modelo ponga sin que estén en el texto.

## Hoja de ruta

- [x] Datos, verificación, 30 titulares y evaluador
- [x] Chat local con extracción mediante un LLM (salida estructurada)
- [ ] Medir la extracción y el veredicto
- [ ] CI
- [x] INE como segunda fuente: meses y trimestres de España
- [x] RAG con PostgreSQL y pgvector sobre el catálogo de tablas del INE
- [ ] Notas metodológicas para detectar lo engañoso
- [x] Servidor MCP con el verificador, la búsqueda y los datos del INE
- [x] Agente con LangGraph que une las piezas
- [ ] Trazas con Langfuse y Docker
- [ ] Despliegue en Azure

## Datos

| Indicador | Conjunto de Eurostat | Medida |
|---|---|---|
| Paro | `une_rt_a` | % de la población activa, 15-74 años |
| Inflación | `prc_hicp_aind` | variación media anual del IPCA |
| PIB | `nama_10_gdp` | variación del volumen |
| Vivienda | `prc_hpi_a` | variación media anual del precio |

`datos/eurostat.json` está congelado para que la evaluación sea reproducible: Eurostat revisa
sus series y una revisión puede cambiar una etiqueta.

Del INE (`datos/ine.json`), solo para España y desde 2002 (vivienda, desde 2007; inmigraciones y
saldo, desde 2021): paro de la EPA (`EPA423474`), IPC (`IPC290750`), PIB trimestral y anual (`CNTR6653`, `CNTR6654`) y vivienda (`IPV1376`). También
población (`ECP4961`), extranjeros (`ECP701`), nacidos fuera (`ECP5381`), inmigraciones
(`EM1770185`), saldo migratorio (`EM2258843`), nacimientos (`MNP17544`) y defunciones (`MNP17542`).
No es una fuente independiente: los datos españoles de Eurostat salen del INE.

## Buscador de tablas (RAG)

El INE publica 7.120 tablas; quitando las cerradas antes de 2023 y juntando las que se llaman igual,
quedan 3.815. El buscador encuentra cuáles podrían servir para una frase aunque no compartan palabras:
"El cáncer mata más que el corazón" → "Defunciones por causas". Usa LangChain, `bge-m3` en Ollama y
pgvector, todo en local.

Resultado en 23 frases reservadas, usadas una sola vez y después de cerrar el diseño:

| ¿Sale una tabla válida? | Por palabras (BM25) | Por significado |
|---|---|---|
| La primera | 1 (IC 95 %: 1-21 %) | 9 (22-59 %) |
| Entre las 5 primeras | 3 (5-32 %) | 12 (33-71 %) |
| Entre las 10 primeras | 5 (10-42 %) | 15 (45-81 %) |

- Las frases y sus tablas válidas las escribió un LLM (Claude). Falta que las revise una persona.
- Hay tablas útiles sin marcar como válidas, así que algún fallo no lo es.
- Con 3.815 tablas, pgvector no hace falta por velocidad. Se usa para tener vectores y datos juntos.

```bash
pip install -e ".[dev,rag]"          # además: Postgres.app y `ollama pull bge-m3`
sh scripts/base_datos.sh arrancar
python -m comprobador.rag            # crea los vectores de tablas y cifras
python scripts/evaluar_busqueda.py
```

## Juzgar con las tablas encontradas

1. El buscador trae las tablas; el código descarta proyecciones y prepara hasta 15 series candidatas.
2. El LLM elige la serie que mide lo mismo, o ninguna. **No ve los datos ni la cifra de la frase**: al
   principio la veía, y la misma frase con otra cifra acababa en otra serie.
3. El código lee el dato en la API del INE, suma o promedia los periodos del año y compara. Si no
   coinciden la unidad o el orden de magnitud, o el año está incompleto, no hay veredicto.

Resultado en 28 frases reservadas (12 hechos, cada uno en versión cierta y falsa, y 4 que el INE no
puede responder): **22 bien, 4 abstenciones de más y 2 errores**. Un acierto con la serie equivocada
cuenta como error.

- Es una sola medida, hecha antes de corregir el fallo que causó los dos errores (la esperanza de vida
  "a los 10 años"). Las parejas no son independientes: en la práctica son 16 casos, muy pocos.
- Las frases las escribió un LLM (Claude) y son más claras que las de un debate.
- Mide el buscador y la elección de serie, no el recorrido completo del chat.

Esa medida es de la primera versión. Con temas nuevos salió peor: la que manda está en el apartado siguiente.

## Agente (LangGraph)

    leer → reglas ─┬→ fin                       (hay serie fija, o hay que preguntar)
                   ├→ proponer → fin            (no hay una cifra que comprobar)
                   └→ reescribir → buscar → elegir → comparar → confirmar → fin
                                     ↑         └─ ninguna sirve ─┤
                                     └───────────────────────────┴→ proponer → fin

LangGraph aporta dos cosas: **volver atrás** (si ninguna serie sirve, busca otra vez) y **parar a
mitad** para preguntarte. Te enseña hasta tres series y eliges tú, o "Ninguna". No enseña el dato al
preguntar, para no influirte.

Busca en dos sitios a la vez y mezcla los resultados:

- **Tablas**, con la frase tal cual.
- **Cifras**, con la frase en términos de estadístico. Son 25.252 cifras nacionales generales sacadas de
  esas tablas ("divorcios con custodia compartida"), con sus versiones anual, trimestral o mensual.

Antes de elegir, el código quita las series cuya unidad no es la de la frase (euros, personas, %).
Después, pregunta al modelo si cada elegida mide lo mismo que la frase y mira **cuánta probabilidad da al
"Sí"**. Por debajo de 0,3 no la propone; las demás salen ordenadas. Su respuesta a secas no servía, pero
la probabilidad permite fijar un umbral con ejemplos.

Los nombres del INE ("Urbano por metro. Viajeros transportados") se aclaran con un glosario escrito a mano
("viajeros en metro"). Se probó a pedírselo al modelo y cambiaba lo que mide la serie: llamó "tren" al metro.

### Última medida

26 frases nuevas (12 que el INE puede responder y 14 que no), usadas una sola vez y con el código cerrado.
"Sin filtro" es el mismo agente sin el umbral.

| | Sin filtro | Con filtro |
|---|---|---|
| Sin respuesta en el INE, y no propone nada | 5 de 14 | 12 de 14 |
| La serie buena está entre las propuestas | 10 de 12 (IC 95 %: 55-95 %) | 8 de 12 (39-86 %) |
| La serie buena sale la primera | 7 de 12 | 8 de 12 |

- **El filtro tiene un coste:** se pierden dos series buenas (partos y esperanza de vida de las mujeres). Se
  acepta porque proponer una serie que no es puede acabar en un veredicto falso, y callarse no.
- Aún se cuela lo que se parece mucho: al salario mínimo le propone el salario medio, y a los delitos
  denunciados, los delitos con condena. Ahí hay que pulsar "Ninguna".
- Las frases las escribió un LLM (Claude) y son pocas.

### Medida anterior


18 frases sobre temas nuevos (13 que el INE puede responder y 5 que no), usadas una sola
vez y con el código ya cerrado. La versión anterior buscaba solo tablas y elegía una única serie.

| | Una serie, solo tablas | Hasta tres, sin filtro |
|---|---|---|
| Encuentra la serie buena | 3 de 13 (IC 95 %: 8-50 %) | 9 de 13 (42-87 %) |
| De ellas, la pone la primera | 3 | 5 |
| Sin respuesta en el INE, y no propone nada | 5 de 5 | 2 de 5 |

- **Parte de la mejora viene de proponer hasta tres series en vez de una.** Contando solo la primera, pasa
  de 3 a 5.
- **Empeoró cuando el INE no tiene la respuesta**: casi siempre ofrecía series que no son. Por eso se
  añadió el filtro.
- Hubo una medida limpia anterior, con otras 34 frases, y salió mal: 8 de 26 (6 de 26 la versión de antes).
  Enseñó dos fallos: las reglas fijas juzgaban frases de otra cosa ("murieron 1.815 personas en accidentes
  de tráfico" se comparaba con todas las defunciones) y no se sumaban los meses de transporte y campings.
  Al corregirlos llegó a 16 de 26, pero esas frases ya no valen como prueba.
- "Serie buena" es la que da la cifra oficial, con un margen del 3 %. Las frases las escribió un LLM
  (Claude) y son pocas: con 13 casos el intervalo es enorme.
- Preguntar no lo arregla todo: hay series casi iguales con datos distintos (25,7 % y 25,5 % de riesgo de
  pobreza o exclusión) y con el nombre no se distinguen.

```bash
python scripts/crear_conceptos.py                # rehace las cifras, unos 9 minutos
python scripts/evaluar_series.py ajuste prueba agente conceptos final
python scripts/evaluar_series.py huecos          # añade «sinfiltro» para comparar
```

## Servidor MCP

[MCP](https://modelcontextprotocol.io) permite que otro asistente (Claude, por ejemplo) use el verificador
sin copiar su código. Usa el mismo agente y los mismos datos que la página.

| Herramienta | Qué hace |
|---|---|
| `comprobar_frase` | Da el veredicto con su fuente o las series entre las que hay que elegir |
| `confirmar_serie` | Termina la comprobación con la serie elegida |
| `buscar_series` | Busca series del INE por tema, sin enseñar los datos |
| `leer_dato` | Lee el dato de un año, o el último, y su enlace |

```bash
pip install -e ".[rag,mcp]"
sh scripts/base_datos.sh arrancar    # y Ollama abierto
```

Claude Code lo encuentra solo: el proyecto trae un `.mcp.json` que usa `.venv`. Al abrir una sesión en esta
carpeta pide permiso para arrancarlo. En otro asistente, con la ruta completa al Python del entorno:

```json
{"mcpServers": {"verificalacifra": {
  "command": "/ruta/al/entorno/bin/python",
  "args": ["-m", "comprobador.servidor_mcp"]}}}
```

- **Va por la entrada y la salida estándar**, sin abrir ningún puerto: solo lo usa el programa que lo arranca.
- **`leer_dato` solo acepta series del catálogo o que haya dado `buscar_series`**: un código inventado no
  llega al INE.
- **Quien debe elegir la serie es la persona.** En la página lo garantiza el código; aquí solo se le pide al
  asistente, que podría elegir por su cuenta.
- **Con un asistente en la nube ya no es todo local:** ve la frase y las respuestas.
- `buscar_series` no está medido y a veces mete series que no vienen a cuento ("precio de la vivienda"
  devuelve también tramos de ingresos). Por eso avisa al asistente de que lo compruebe.
- Probado con el cliente oficial de MCP para Python y, con dos frases, desde Claude Code: dio el veredicto de
  una y en la otra preguntó qué serie usar. Son dos pruebas, no una medida.

## Limitaciones

- El PIB se revisa. Si una cifra difiere menos de 1 punto (0,5 en la variación trimestral), el chat
  no la llama falsa: avisa de que pudo ser correcta al publicarse. A cambio, se le escapan errores
  pequeños. Ese margen es una decisión, no una regla oficial, y no se aplica a las comparaciones.
- El chat aún no distingue lo engañoso: puede llamar "correcto" a algo literalmente cierto.
- Si la frase no dice país, entiende España. Si dice "el último año" o habla en presente, usa el
  último dato y lo avisa.
- "Inmigrantes" puede ser por nacionalidad o por país de nacimiento: prueba las dos y dice cuál.
- Las cifras de personas admiten entre un 2 % y un 10 %, según lo redondas que sean. Es una decisión.
- No tiene las entradas irregulares, que publica Interior.
- No acumula variaciones de varios años.
- Con las tablas del INE solo juzga frases con una única cifra. Los datos se leen en el momento, así que
  necesita internet y el resultado puede cambiar si el INE los revisa.
- Los titulares son **inventados**, más limpios que los reales. Los resultados serán optimistas.
- "Engañoso" es un juicio y, de momento, las etiquetas las ha puesto un LLM (Claude). Falta un
  anotador humano y medir el acuerdo (kappa de Cohen).
- Con 30 casos la incertidumbre es grande: 24 aciertos (80 %) dan un IC 95 % de Wilson de
  63 % a 90 %. Hacen falta más para comparar versiones.
- "Casi el doble" admite un ±10 %. Es una decisión, no una verdad.
- De Eurostat solo hay datos anuales de 2019 a 2025 para España, la UE, Alemania y Francia, y no todos los
  indicadores en todos los países.
