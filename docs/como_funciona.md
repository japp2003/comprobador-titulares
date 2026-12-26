# Cómo funciona

El detalle de cada pieza y las decisiones que hay detrás. [Volver al README](../README.md) · [Medidas](medidas.md)

## Idea

El LLM entiende el titular; **la cuenta la hace código**. Toda afirmación se reduce a una forma:

    dato(país, año)  > | < | ≈  valor
    dato(país, año)  > | < | ≈  factor × dato(otro país u otro año)

"El paro español casi duplicó la media europea en 2024" es `paro ES 2024 ≈ 2 × paro UE 2024`.

## Chat

Necesita [Ollama](https://ollama.com) abierto. Todo se ejecuta en tu ordenador.

```bash
ollama pull qwen3.5:4b
python -m comprobador.web            # http://127.0.0.1:8000
```

La respuesta es una frase ("Según el INE, en 2024 nacieron 318.005 niños en España…") que escribe el código
con plantillas, no el modelo, para que no pueda inventar cifras.

Antes del veredicto dice qué va a comparar («Tasa de paro (España), dato del tercer trimestre de 2026») sin enseñar el dato,
para no influir. Con «No, es otra cosa» busca otra serie si la frase dice el año; si no, no la juzga.

Si falta el año o la medida, pregunta. Sin país, entiende España. El código descarta países, años y cifras que el
modelo ponga sin que estén en el texto.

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

Esa medida es de la primera versión. Con temas nuevos salió peor: la que manda es la décima, en [Medidas](medidas.md).

## Agente (LangGraph)

    leer → reglas ─┬→ fin                       (hay que preguntar o no se puede juzgar)
                   ├→ entender → fin o buscar   (hay serie fija: se confirma antes de juzgar)
                   ├→ partir → fin              (varias cifras: se enseñan por separado)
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

## Qué frases sabe comprobar

### Cambios entre dos fechas

El chat también comprueba frases como «los alimentos han subido un 43 % desde 2018», «entre 2018 y 2024» o «en
los últimos ocho años». Lee la serie del INE y hace la división; el LLM no calcula nada.

- «Desde 2018» no dice el mes. En precios se calcula desde cada mes de ese año; en empleo, con el mismo trimestre
  de los dos años y con el año completo. La respuesta enseña el intervalo, y basta con que la frase caiga dentro.
- Lo que se suma, como los turistas o los nacimientos, se compara por años completos.
- No se aplica a tasas, porque «baja un 20 %» puede ser en puntos o en porcentaje. Con «desde que gobierna»
  pregunta el año.
- Las series más citadas (empleo, paro, precios, alimentos, luz, gasóleo, vivienda y salarios) están en una lista
  corta hecha a mano, `principales.py`: el buscador las perdía entre cientos de tablas de detalle.
- Si la frase nombra una comunidad o ciudad de la lista, no se usa el dato de toda España.

Probado con unas veinte frases escritas durante el desarrollo, que no sirven como medida. **Falta medirlo con
frases reales nuevas**.

### Sumas y diferencias entre años

- **Suma** lo que ocurre cada año: «han entrado ocho millones desde 2018» suma las llegadas de esos años completos.
  Como «desde 2018» no aclara si ese año cuenta, da un intervalo con y sin él.
- **Resta** lo que se mide en un momento: «hay dos millones más de ocupados que en 2021».
- Con las migraciones ofrece las dos cifras, llegadas y saldo (llegadas menos salidas), y avisa de que las llegadas
  no descuentan a quienes se fueron e incluyen a los españoles que vuelven. Las llegadas de 2020 y antes salen de otra estadística del INE.
- Si falta el año en curso y eso puede cambiar el resultado, enseña la cuenta, pero no juzga.
- **Usaba los datos de hoy, no los de la fecha de la frase** (ya se puede poner la fecha). «Medio millón de empleos en el último año» puede ser
  cierto cuando se dijo y no ahora, o al revés.

### Meses y trimestres

- **Suma** los meses: «37 millones de turistas hasta mayo» suma de enero a mayo.
- **Resta** dos trimestres: «la EPA crea 73.600 empleos» compara con el trimestre anterior. Si dice «interanual», con el
  mismo trimestre del año antes.
- **Calcula la subida** si el INE solo publica la cantidad: «las ventas de viviendas caen un 22 % en octubre».
- **Acumulado:** «los turistas crecen un 4,9 % hasta octubre» compara esos meses con los mismos del año anterior. Solo con lo
  que se suma; con los precios no lo juzga.
- **Una cantidad y su cambio:** «41.626 hipotecas, un 19,6 % menos» se separa por código en dos frases, sin el LLM.
- **Revisiones:** el INE corrige los datos después de publicarlos. La prensa dio un 15,8 % de subida de los embargos y hoy es un
  15,49 %. Si la diferencia no pasa de 0,5 puntos, no la llama falsa: avisa y no juzga. El margen es una decisión.
- Si falta el año, lo pregunta.
- La población se cuenta el primer día de cada trimestre: lo que crece en el tercero se ve en el dato del cuarto.

### Lo que publican otros organismos

Si la frase trata de desahucios, afiliación, pensiones, paro registrado, delitos o vivienda construida, entre otros,
el chat no busca en el INE: dice quién publica el dato y enlaza su web. Es una lista corta hecha a mano
(`organismos.py`); no lee esos datos.

### Frases con varias cifras

«La compra ha subido un 43 %, el diésel un 52 % y la luz un 13 %» se separa en tres afirmaciones y se elige cuál
comprobar.

- Las separa el LLM, porque hay que repetir el sujeto, y las vigila el código: cada cifra aparece una vez, con su
  unidad y su verbo, sin palabras nuevas ni perdidas. Si algo no cuadra, el chat lo dice y no juzga.
- «El 1 % concentra el 26 % de la riqueza» o «del 15 al 10 %» no se separan: por partes no significan lo mismo.
- Si una frase dice «ha subido un 43 %» sin fecha, o «desde que gobierna», el chat pregunta desde qué año.
- De 9 frases reales con varias cifras, 8 de políticos y el titular (ya usadas, no es una medida), separa 4. En una de ellas, la segunda
  parte se queda sin sujeto.

## Servidor MCP

[MCP](https://modelcontextprotocol.io) permite que otro asistente (Claude, por ejemplo) use el verificador
sin copiar su código. Usa el mismo agente y los mismos datos que la página.

| Herramienta | Qué hace |
|---|---|
| `comprobar_frase` | Dice qué va a comparar, o da las series entre las que hay que elegir |
| `confirmar_serie` | Da el veredicto con su fuente, una vez confirmada la serie |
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
- **Quien debe confirmar la serie es la persona.** En la página lo garantiza el código; aquí solo se le pide al
  asistente, que podría elegir por su cuenta.
- **Con un asistente en la nube ya no es todo local:** ve la frase y las respuestas.
- `buscar_series` no está medido y a veces mete series que no vienen a cuento ("precio de la vivienda"
  devuelve también tramos de ingresos). Por eso avisa al asistente de que lo compruebe.
- Probado con el cliente oficial de MCP para Python y, con dos frases, desde Claude Code: dio el veredicto de
  una y en la otra preguntó qué serie usar. Son dos pruebas, no una medida.
  La confirmación obligatoria solo se ha probado con el cliente de Python.

## Docker

| Contenedor | Qué hace |
|---|---|
| `base` | PostgreSQL con pgvector. No abre ningún puerto, y por eso no lleva contraseña |
| `preparar` | Crea los vectores si faltan y termina |
| `web` | La página, visible solo desde tu ordenador |

La CI lo arranca con un Ollama de mentira: comprueba que las piezas se hablan, no que acierte.

## Otros comandos

```bash
python -m comprobador E03 E21        # la cuenta de dos titulares
python scripts/actualizar_datos.py   # compara con Eurostat y el INE en vivo
python -m comprobador --evaluar predicciones.jsonl
```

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
- Si no se pone la fecha de la frase, juzga con los datos de hoy. Con fecha (desde 2011) usa lo publicado hasta ese día, pero
  con las correcciones posteriores.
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
