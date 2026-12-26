# Comprobador de titulares

[![CI](https://github.com/japp2003/comprobador-titulares/actions/workflows/ci.yml/badge.svg)](https://github.com/japp2003/comprobador-titulares/actions/workflows/ci.yml)

Contrasta frases de políticos y titulares sobre España con datos del INE y Eurostat, y da un
veredicto: **correcto, falso o no comprobable**, con la cuenta y el enlace al dato oficial.

## Versión 1

Un chat local y gratuito. Un modelo abierto lee la frase, un agente busca la serie oficial y el código hace la cuenta.
**No es un juez automático:** antes de cada veredicto enseña qué va a comparar y la persona lo confirma.

| Con 119 frases de plenos del Congreso, usadas una sola vez | Resultado |
|---|---|
| Frases con dato del INE que resuelve bien | 29 de 62 (47 %; IC 95 %: 35 % a 59 %) |
| Frases sin dato del INE en las que se calla | 46 de 57 |
| Serie, cuenta o veredicto equivocado | 21 de 119 (18 %; IC 95 %: 12 % a 25 %) |

Esa medida es anterior a la confirmación obligatoria, que se añadió por ella: 3 de los 7 veredictos que dio sin preguntar
estaban mal. **La confirmación no hace que acierte más:** deja ver qué se compara, y quien confirme una lectura equivocada
recibirá un veredicto equivocado. No se ha medido cuánta gente se daría cuenta.

**Lo que no hace:**

- Detectar lo engañoso: puede llamar «correcto» a algo literalmente cierto que confunde.
- Comprobar datos de otros organismos (Interior, SEPE, Banco de España). Dice dónde buscar algunos.
- Comunidades autónomas y comparaciones entre grupos.
- Distinguir siempre a los extranjeros por nacionalidad de los nacidos fuera, ni calcular el porcentaje de mujeres.
- Entender una frase en pasado y sin fecha: «el paro se disparó hasta el 26 %» se compara con el último dato. Se ve al confirmar.
- Separar bien todas las frases con dos o tres cifras.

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

### Con Docker

Lo más corto para verlo entero: la página, el agente y la base de datos. Hace falta [Ollama](https://ollama.com) abierto.

```bash
ollama pull qwen3.5:4b && ollama pull bge-m3    # 5 GB, solo la primera vez
docker compose up --build                       # http://127.0.0.1:8000
```

La primera vez tarda unos minutos en crear los vectores; después se guardan. `docker compose down` lo para, y con `-v` los borra.

| Contenedor | Qué hace |
|---|---|
| `base` | PostgreSQL con pgvector. No abre ningún puerto |
| `preparar` | Crea los vectores si faltan y termina |
| `web` | La página, visible solo desde tu ordenador |

- **Ollama va fuera:** en un Mac, los contenedores no pueden usar la GPU.
- **En Linux,** Ollama tiene que escuchar fuera de su propia dirección local: `OLLAMA_HOST=0.0.0.0 ollama serve`. Así queda
  abierto también a tu red: usa el cortafuegos. Para otra dirección, `COMPROBADOR_OLLAMA=http://… docker compose up`.
- La CI lo arranca con un Ollama de mentira: comprueba que las piezas se hablan, no que acierte.

### Chat sin Docker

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

## Hoja de ruta

- [x] Datos, verificación, 30 titulares y evaluador
- [x] Chat local con extracción mediante un LLM (salida estructurada)
- [x] Medir con frases reales: diez medidas
- [x] Confirmar siempre antes de juzgar
- [ ] Medir los 30 titulares etiquetados
- [x] CI: `ruff` y los tests en cada subida
- [x] INE como segunda fuente: meses y trimestres de España
- [x] RAG con PostgreSQL y pgvector sobre el catálogo de tablas del INE
- [ ] Notas metodológicas para detectar lo engañoso
- [x] Servidor MCP con el verificador, la búsqueda y los datos del INE
- [x] Agente con LangGraph que une las piezas
- [x] Docker: página, agente y base de datos con un comando
- [ ] Trazas con Langfuse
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

### Décima medida: 119 frases de catorce plenos

119 frases nuevas (`datos/frases_reales_10.jsonl`) de catorce Diarios de Sesiones, de mayo de 2024 a junio de 2026, elegidos por su
número y no por su contenido: 47 del PP, 23 de Vox, 18 de Sumar, 17 del PSOE, 5 de Podemos, 3 de ERC y 6 de otros. Cada una se juzga
con los datos publicados el día en que se dijo. Una sola pasada, con el código y las referencias fijados antes.

| Resultado | Con dato del INE (62) | Las demás (57) |
|---|---|---|
| Bien | 29 | 1 |
| A medias: la serie es buena, pero el veredicto es discutible | 6 | 1 |
| Se calla, no juzga o pide algo que no lleva a la respuesta | 15 | 46 |
| Serie, cuenta o veredicto equivocado | 12 | 9 |

- **Resuelve del todo 29 de 62** (47 %; IC 95 %: 35 % a 59 %). En la novena fueron 20 de 41 (49 %): **no ha mejorado**.
- **Se equivoca en 21 de 119** (18 %; IC 95 %: 12 % a 25 %). En casi todas la persona aún puede pulsar «Ninguna».
- **No se cumple el objetivo de no equivocarse nunca sin preguntar.** Dio 7 veredictos directos: 2 bien, 2 discutibles y 3 mal:
  - «La inflación ha subido un 22 % desde 2018»: compara la tasa de inflación de los dos años en vez de lo que han subido los precios.
  - «El paro se disparó hasta el 26 %»: habla de 2013 y lo compara con el dato de hoy.
  - «El año pasado llegaron 63.000 inmigrantes»: el orador hablaba de llegadas irregulares y lo compara con todas.
  - Exigir que se conozcan todas las palabras no los evita: las conoce, pero las interpreta mal.
- **Los dos discutibles:** la natalidad bajó un 24,7 % y la frase dice 24 %; el paro era del 9,93 % en la EPA y del 9,8 % en Eurostat.
- **Otros fallos:** «seis millones y medio de extranjeros» solo ofrece los nacidos fuera; las mujeres son «el 100 %» de la población;
  la cesta de la compra de Canarias va al índice general; y a veces ofrece una serie que acaba un año antes que otra igual.
- **Lo que hace bien:** alimentos, huevos y leche desde 2018, vivienda, salario medio, pobreza o exclusión y llegadas de inmigrantes.

**Límites:** las frases las eligió, recortó y revisó Claude; 55 son citas literales. Algunas pierden el contexto al recortarlas, como la
del 26 %. Varias se repiten en distintos plenos, así que no son del todo independientes. «Bien» supone que la persona pulsa la serie
correcta. Dos frases de pobreza se anotaron como «sin dato del INE» y sí lo tenía; se dejan donde estaban. Después de medir solo se ha
cambiado una cosa: ningún veredicto sale sin confirmar. Los 7 directos piden ahora confirmación, también los 3 malos.

```bash
python scripts/evaluar_reales.py frases_reales_10 --con-fecha
```

### Novena medida: frases de cuatro plenos del Congreso

54 frases nuevas (`datos/frases_reales_9.jsonl`) sacadas de cuatro Diarios de Sesiones, de febrero de 2025 a junio de 2026: 17 del
PSOE, 15 de Vox, 11 del PP, 7 de Podemos, 2 de ERC, 1 de Sumar y 1 de EH Bildu. Cada una se juzga con los datos publicados el día
en que se dijo. 41 se pueden mirar con un dato del INE; las otras 13, no. Una sola pasada, con el código y las referencias fijados
antes.

| Resultado | Con dato del INE (41) | Las demás (13) |
|---|---|---|
| Bien | 20 | — |
| A medias: la serie es buena, pero el veredicto es discutible | 4 | — |
| Se calla, no juzga o pide algo que no lleva a la respuesta | 12 | 11 |
| Serie, cuenta o veredicto equivocado | 5 | 2 |

- **Resuelve del todo 20 de 41** (49 %; IC 95 %: 34 % a 64 %). En la octava fueron 9 de 28 (32 %). Va en la buena dirección, pero
  **la diferencia puede ser azar** (p = 0,17), y además son frases de otro tipo.
- **Lo que hace bien:** precios y vivienda desde un año (alimentos, huevos, patatas, compra de vivienda), población, paro juvenil,
  empresas creadas, salario medio, y pobreza o exclusión.
- **Dos «falso» equivocados sin preguntar antes**, que son los fallos más graves:
  - «La tasa de paro se ha reducido al entorno del 10 %»: era un 10,83 %. No entiende «al entorno de» como aproximación.
  - «La inflación acumulada desde 2015 es un 20 %»: la compara con la inflación de un año (2,9 %) y no con la acumulada (entre un
    23,6 % y un 26,7 %). La frase tampoco se cumple, pero la cuenta es otra.
- **Otros tres fallos:** la tasa de pobreza desde 2018 solo se ofrece como pobreza *o exclusión*; los trabajadores extranjeros se
  comparan con toda la población extranjera; y las empresas de menos de diez trabajadores, con un porcentaje de trabajadores.
- **Los dos fallos sin dato del INE:** para el paro de los africanos ofrece el de los extranjeros, y para la temporalidad de las
  comunidades autónomas, la general. Falta el grupo y debería callarse.
- **A medias:** el paro de los extranjeros (15 %) y la temporalidad privada (12,4 %) salen falsos con el último trimestre, pero
  cuadraban con el anterior. «Tres millones y medio de empleos» sale falso con 3,42 millones. El 19,3 % de «población extranjera»
  es el de nacidos en el extranjero; con nacionalidad extranjera es un 14,34 %, y el chat no lo explica.

**Límites:** las frases las eligió y revisó Claude; 23 son citas literales y el resto está recortado para que se entienda solo.
Muchas son del mismo discurso, así que no son del todo independientes y el intervalo real es más ancho. «Bien» supone que la
persona pulsa la serie correcta y que dice 2018 cuando la frase es «desde que gobiernan».

**Corregido después de medir** (comprobado con las frases ya usadas, así que **no es una medida nueva**):

| Fallo | Ahora |
|---|---|
| «Al entorno del 10 %» se leía como exacto | Una cifra que la frase da como aproximada admite un 10 % de diferencia: de 9 a 11 |
| La inflación «acumulada» se comparaba con la anual | Calcula el cambio desde ese año. Si no se dice desde cuándo, pregunta |
| Una palabra que cambia lo que se mide podía pasar inadvertida | En paro, precios, PIB y vivienda solo juzga sin preguntar si reconoce todas las palabras. Si sobra una, da a elegir y dice cuál no entiende |
| Paro de los africanos, temporalidad de las autonomías y empresas pequeñas se comparaban con otra cosa | Se calla |
| Tasa de pobreza y trabajadores extranjeros | Ofrece la serie de cada uno |

La lista de palabras se amplió mirando frases ya usadas. Con frases nuevas preguntará más de la cuenta, y una palabra conocida
usada con otro sentido puede seguir engañándolo.

```bash
python scripts/evaluar_reales.py frases_reales_9 --con-fecha
```

### Octava medida: los arreglos, con frases nuevas de políticos

35 frases nuevas de 2022 a 2026 (`datos/frases_reales_8.jsonl`): 13 del PSOE, 8 del PP, 6 de Vox, 4 de Sumar, 2 de ERC y 2 de
Unidas por Extremadura. Cada una se juzga con los datos publicados el día en que se dijo. 28 se pueden mirar con un dato del INE;
las otras 7 son de otro organismo. Una sola pasada, con el código y las referencias fijados antes.

| Resultado | Con dato del INE (28) | Las demás (7) |
|---|---|---|
| Bien | 9 | — |
| A medias: una parte bien y otra no | 1 | — |
| Se calla, no juzga o pide algo que no lleva a la respuesta | 12 | 6 |
| Serie, cuenta o veredicto equivocado | 6 | 1 |

- **Resuelve del todo 9 de 28** (IC 95 %: 18 % a 51 %). En la séptima fueron 9 de 23: **no hay señal de mejora**. Los arreglos
  resolvían aquellas frases, pero estas fallan por otras cosas.
- **De los arreglos, dos se ponen a prueba y funcionan:** la temporalidad (12,4 %) ofrece la serie buena, y las familias con todos
  en paro ya no se juzgan con otra cifra. Los demás casi no salen en estas frases.
- **Ningún veredicto equivocado sin preguntar antes.** Los tres que da directamente (paro, inflación y nacimientos) están bien.
- **El fallo más peligroso:** «el 45 % de los inquilinos es pobre» sale «correcto» con la serie de quien paga *menos* que el precio
  de mercado (44,9 %). Con la de quien paga el precio de mercado es un 33,1 %. La cifra coincide por casualidad.
- **Grupos que se pierden:** el empleo público y el privado se comparan con el empleo total, y las mujeres ocupadas, con las
  activas.
- **Otros fallos:** 13,1 millones en riesgo de pobreza *o exclusión* se compara con el riesgo de pobreza solo, y la mediana salarial
  mensual, con el salario de un grupo de sueldos altos.
- **Se calla teniendo el dato:** las cuatro frases sobre una comunidad autónoma, las dos de turismo por trimestre y el PIB de 2025
  dicho en enero de 2026, porque el programa espera al dato anual de Eurostat.

**Límites:** las frases las eligió y revisó Claude; 8 son citas literales y el resto, lo que cuenta la prensa, el partido o el
verificador. «Bien» supone que la persona pulsa la serie correcta entre las propuestas. La fecha de dos frases es aproximada (Y25 y
Y30). En siete la referencia no es una cifra leída en la serie del INE (Y04, Y20 a Y23, Y34 y Y35): viene de la prensa, del
partido o está redondeada.

Corregido **después de medir**, sin medir con frases nuevas. Al repetir esas mismas frases:

| Frase | Antes | Ahora |
|---|---|---|
| Más de 10 millones de mujeres ocupadas | solo las activas | las ocupadas: 10,39 millones |
| El empleo privado cae en 16.300 | empleo total | el del sector privado: −16.300 |
| El empleo público crece un 5,78 % en un año | empleo total | el del sector público: 5,78 % |
| Casi 200.000 puestos en la industria desde 2018 | empleo total, no juzga | la industria: +323.500, no se cumple |
| Mediana salarial de 1.599 € al mes | un grupo de sueldos altos | la mediana anual, en 14 pagas (1.598,79 €) y en 12 (1.865,26 €) |
| Turistas y gasto turístico del primer trimestre | se calla | 17,5 millones y +6,33 % |
| El 45 % de los inquilinos es pobre | correcto por casualidad | da a elegir: pobreza (33,1 %) o pobreza o exclusión (42,8 %; 44,9 % con la definición anterior) |
| 13,1 millones en pobreza o exclusión; el 50 % de los extracomunitarios no trabaja | lo compara con otra cifra | se calla |
| El 90 % de los contratos registrados eran temporales | otra serie | dice que lo publica el SEPE |

Con esas mismas 28 frases salen bien 16, una depende de la serie que se elija, 11 se quedan sin juzgar y ninguna sale con una serie
equivocada. **No es una medida:** los arreglos se hicieron mirando estas frases, y con otras saldrá peor. Las de las medidas
anteriores se han repetido y no hay veredictos equivocados nuevos.

Sigue sin resolverse: las cuatro frases de comunidades autónomas (el catálogo solo tiene series nacionales), los jóvenes ocupados
(el INE los reparte en varias series), «suma 89.900 ocupados» como subida, y las personas en pobreza o exclusión (el INE da el
porcentaje). El PIB de 2025 dicho en enero ya se mira, pero no se juzga: era un 2,8 % y hoy, revisado, es un 2,6 %.

```bash
python scripts/evaluar_reales.py frases_reales_8 --con-fecha
```

### Séptima medida: frases de políticos, con su fecha

La que más importa, porque es para lo que está pensado. 31 frases nuevas de 2023 a 2026 (`datos/frases_reales_7.jsonl`): 12 del
PSOE, 10 del PP, 5 de Vox y 4 de Sumar. Cada una se juzga con los datos publicados el día en que se dijo. 23 se pueden mirar
con un dato del INE; las otras 8 son de otro organismo o comparan países o series. Una sola pasada, con el código y las
referencias fijados antes.

| Resultado | Con dato del INE (23) | Las demás (8) |
|---|---|---|
| Bien | 9 | — |
| A medias: una parte bien y otra no | 2 | — |
| Se calla o pide algo que no lleva a la respuesta | 8 | 7 |
| Serie, cuenta o veredicto equivocado | 4 | 1 |

- **Resuelve del todo 9 de 23** (IC 95 %: 22 % a 59 %). En la sexta fueron 3 de 21, pero son otras frases y pocas: no prueba que
  haya mejorado tanto.
- **La fecha hace falta:** con los datos de hoy, cinco de esas nueve saldrían falsas sin serlo. Por ejemplo, «la inflación está
  en el 2 %», dicha en julio de 2023 (1,9 % entonces, 4 % ahora).
- **Un «falso» sin preguntar:** «más de un millón de familias con todos sus miembros en paro» se juzgó con la tasa de paro.
- **Otros fallos:** la temporalidad (dos frases) no encuentra su serie y propone el tiempo parcial o la tasa de paro; los
  indefinidos salen con otra serie; «el último trimestre» se lee como el cuarto; y el alquiler se juzga con el IPC al separar la frase.
- **Un fallo de juzgar con fecha:** elige series del INE que empezaron en 2026 y, si la frase es anterior, se calla en vez de usar
  la versión antigua.

**Límites:** las frases las eligió y revisó Claude; 14 son citas literales y el resto, lo que cuenta la prensa, el partido o el
verificador. «Bien» supone que la persona pulsa la serie correcta entre las propuestas. En tres frases la referencia se apuntó sin
la cifra exacta del INE (hogares en paro, emigraciones y parados jóvenes).

Corregido **después de medir**, sin medir con frases nuevas. Al repetir esas mismas frases:

| Frase | Antes | Ahora |
|---|---|---|
| Familias con todos en paro | falso, con la tasa de paro | no la juzga: el INE da ese dato repartido en varias series |
| Temporalidad (dos frases) | tiempo parcial o tasa de paro | ofrece la de todos los asalariados y la del sector privado |
| Asalariados indefinidos | otras series | la buena, la primera |
| «En el último trimestre» | el cuarto | el último publicado ese día |
| 22,5 millones de ocupados, en febrero de 2026 | se calla | usa la serie antigua |
| Alquiler, al separar la frase | lo juzga con el IPC | dice que el INE solo mide los contratos en vigor |

En la temporalidad del 16 % aún sale primero el tiempo parcial, y con la serie buena da «falso» por una décima: el INE da hoy
un 16,6 % y entonces era un 16,5 %. Siguen sin resolverse «uno de cada cuatro» y «por debajo del 10 % por primera vez en 17 años».

```bash
python scripts/evaluar_reales.py frases_reales_7 --con-fecha
```

### Sexta medida: frases de políticos

35 frases nuevas (`datos/frases_reales_6.jsonl`): 13 del PSOE, 12 del
PP, 6 de Vox, 3 de Sumar y 1 de Frente Amplio. 21 se pueden mirar con un dato del INE; las otras 14 son de otro organismo o comparan
países o series. Una sola pasada, con el código y las referencias fijados antes. Las eligió y revisó Claude; 18 son citas
literales y el resto, lo que cuenta el periodista o el verificador.

| Resultado | Con dato del INE (21) | Las demás (14) |
|---|---|---|
| Bien | 3 | — |
| A medias: una parte bien y otra no | 2 | — |
| Se calla o pide algo que no lleva a la respuesta | 10 | 13 |
| Serie, cuenta o veredicto equivocado | 6 | 1 |

- **Resuelve del todo 3 de 21** (IC 95 %: 5 % a 35 %). Con titulares de prensa fueron 6 de 19: los políticos no dicen la fecha,
  juntan cifras y hablan de grupos («jóvenes», «inmigrantes legales»).
- Ningún «falso» sin preguntar antes.
- **Fallos:** el filtro del modelo quitaba «Electricidad» en una frase sobre la electricidad; «11 puntos» de paro juvenil se leía
  como 11 personas; y un cambio sin fecha se comparaba con el total.

Corregido **después de medir**, sin medir con frases nuevas. Al repetir esas mismas
frases, los empleos «en los últimos 12 meses» y los activos salen bien; el paro juvenil y los empleos «desde la reforma laboral»
avisan de que depende del trimestre que se tome; y la electricidad y el paro de inmigrantes ofrecen ya su serie. Siguen sin
resolverse las frases con tres cifras y «del 26 % al 20 %» sin años.

```bash
python scripts/evaluar_reales.py frases_reales_6              # con los datos de hoy
python scripts/evaluar_reales.py frases_reales_6 --con-fecha  # con los de cuando se dijo
```

#### Con los datos del día en que se dijo

En la página se puede poner cuándo se dijo la frase. Entonces solo se usa lo que el INE ya había publicado ese día, según
[su propio calendario](https://servicios.ine.es/wstempus/js/ES/PUBLICACIONES_OPERACION/EPA) (`fechas.py`). Al repetir las 21
frases con su fecha cambian cinco resultados:

| Frase | Con los datos de hoy | Con los de entonces |
|---|---|---|
| Los precios, «en torno a un 23 %» desde 2018 | falso (27,2 %) | correcto (23,2 %) |
| La cesta de la compra, un 40 % desde 2018 | no la juzga | correcto |
| El paro juvenil, 11 puntos menos desde 2018 | no la juzga | correcto (11,8) |
| 2,5 millones de empleos desde la reforma laboral | no la juzga | falso (1,8) |
| La tasa de paro, un 40 % menos desde 2018 | no la juzga | falso (28 %) |

**No es una medida nueva:** son frases ya usadas, y la serie la sigue eligiendo la persona. Las cifras corregidas después
salen corregidas, porque la API del INE no guarda las anteriores. En los datos anuales de Eurostat, el día es aproximado.

### Quinta medida: más titulares con meses y trimestres

23 titulares nuevos de 2026 (`datos/frases_reales_5.jsonl`): 19 con datos del INE y 4 de otros organismos. Una sola pasada,
con el código y las referencias fijados antes. Los eligió y revisó Claude. Son de prensa y de temas que el chat ya
conocía (hipotecas, compraventas, turismo, empleo): **es el caso fácil, no el de las frases de políticos**.

| Resultado | Con dato del INE (19) | De otro organismo (4) |
|---|---|---|
| Bien | 6 | — |
| A medias: una parte bien y otra no | 3 | — |
| Se calla | 5 | 4 |
| Serie, cuenta o veredicto equivocado | 5 | 0 |

- **Resuelve del todo 6 de 19** (IC 95 %: 15 % a 54 %). En la cuarta fueron 5 de 24; con tan pocos casos, esa diferencia no
  demuestra una mejora.
- Ningún «falso» sin preguntar antes.
- **El peor fallo:** «subió un 1,6 % en junio tras cinco meses a la baja» salía «falso», con la serie buena, porque el código
  tomaba el signo de «a la baja».
- Otros fallos: leer «por primera vez en casi 5 años» como un plazo, mirar albergues en vez de hoteles y no ofrecer el
  total de ejecuciones hipotecarias.

Corregido **después de medir**, sin medir con titulares nuevos: los fallos de esta lista. Al repetir los
5 equivocados, 2 salen bien, 1 avisa de que puede ser una revisión y 2 se callan.

```bash
python scripts/evaluar_reales.py frases_reales_5
```

### Cuarta medida: titulares con meses y trimestres

24 titulares de prensa de 2026 con datos mensuales o trimestrales del INE (`datos/frases_reales_4.jsonl`). Se midió
una sola vez, con el código y las referencias fijados antes. Los eligió y revisó Claude. Son solo de prensa y de los
temas recién añadidos, así que **no se comparan con las medidas anteriores ni dicen nada de las frases de políticos**.

| Resultado | Titulares |
|---|---|
| Bien: la primera opción es la buena y la cuenta coincide | 5 |
| A medias: una de sus dos cifras | 1 |
| Se calla | 11 |
| Serie, cuenta o veredicto equivocado | 7 |

- **Resuelve del todo 5 de 24** (IC 95 %: 9 % a 40 %). Son hipotecas, compraventas, turistas y noches de hotel.
- **Dos «falso» equivocados sin preguntar:** comparó los precios de los hoteles con la inflación, y los embargos de
  vivienda con el precio de la vivienda.
- Otros cinco fallos salieron al elegir la serie o la cuenta. Dos veces ofreció el «coeficiente de variación», que
  es el error de la encuesta y no una subida, o lo que varía de un mes al siguiente.
- Se calla con dos cifras del mismo dato («41.626 hipotecas, un 19,6 % menos»), con el comercio minorista y con las
  ejecuciones hipotecarias. Varios titulares tampoco dicen de qué mes hablan.

Corregido **después de medir**, sin medir con titulares nuevos: las dos reglas que daban esos «falso», las series
del error de la encuesta, las variaciones mensuales si la frase no las pide, y «aún tiene 2,5 millones de parados», que
dice cuántos hay y no cuánto
bajan. Al repetir los fallos, dos pasan a salir bien y las del comercio minorista se callan. Con los hoteles sigue ofreciendo
datos de albergues, y con los embargos, un dato anual que no sirve para juzgar.

```bash
python scripts/evaluar_reales.py frases_reales_4
```

### Tercera medida con frases reales

36 frases nuevas de 2025 y 2026 (`datos/frases_reales_3.jsonl`): 17 titulares de prensa con datos del INE, 16 frases de
políticos y 3 virales. Se midió una sola vez, con el código y las referencias fijados antes, y ya con sumas,
diferencias y la lista de organismos. Las eligió y revisó Claude.

| Dónde está la respuesta | Frases | Bien | Pregunta el año | Se calla | Serie o veredicto equivocado |
|---|---|---|---|---|---|
| Un solo dato del INE | 15 | 2 | 4 | 7 | 2 |
| El INE, con una cuenta | 9 | 1, y otra a medias | 0 | 2 | 5 |
| Otro organismo | 12 | 10 se calla | 0 | — | 2 |

- **Resuelve del todo 3 de las 24 que puede contestar el INE** (IC 95 %: 4 % a 31 %) y se calla en 10 de las 12 que no
  (55 % a 95 %). Sigue siendo más prudente que útil.
- **Un «falso» equivocado sin preguntar:** «la inflación se modera hasta el 4,1 %» era el adelanto del INE; el dato
  definitivo es 4,0 %.
- **Otros seis fallos, al elegir una serie:** comparaba dos grupos («el paro extranjero supera en un 64 % al nacional») con
  una sola tasa, y llamaba falsa la subida de los huevos porque la serie acababa en 2025.
- «En noviembre», sin año, se pregunta a propósito: puede ser de otro año.
- Los titulares de prensa son más fáciles que las frases de políticos, así que esta tabla no se compara
  directamente con la anterior.

Corregido **después de medir**, y por tanto sin medir con frases nuevas:

- Una décima de diferencia en el IPC de un mes ya no es «falso»: puede ser el adelanto. Tampoco una cifra pequeña que
  puede hablar solo de ese mes.
- No juzga comparaciones entre dos grupos, ni desmiente una subida de precios con una serie que no llega a hoy.
- Huevos, leche, patatas, legumbres, pan, café, gasolina y gas tienen su serie mensual en la lista hecha a mano.
- Un precio que se cumplía hace uno o dos meses no es «falso»: depende de cuándo se dijo la frase.
- Si la API del INE falla un momento, repite la petición. Antes descartaba esa serie sin decirlo y ofrecía solo las
  parecidas. Tampoco ofrece ya datos de una región que la frase no nombra.
- «Récord de turistas, con 96,8 millones» se busca, y avisa de que no comprueba el récord.

```bash
python scripts/evaluar_reales.py frases_reales_3
```

### Segunda medida con frases reales

33 frases nuevas de diez partidos, sacadas de 19 páginas de Newtral de 2025 y 2026 (`datos/frases_reales_2.jsonl`).
Se midió una sola vez, con el código y las referencias fijados antes, y después de añadir los cambios entre dos
fechas y la separación de frases. La revisión de las series propuestas es manual y la hizo Claude.

| Dónde está la respuesta | Frases | Qué hace el chat |
|---|---|---|
| Un solo dato del INE | 5 | **Ninguna bien:** en 4 usa una serie o una cifra que no es; en 1 se calla |
| El INE, comparando fechas o sumando años | 8 | 1 bien (la vivienda, +70 %); en 7 se calla |
| Otro organismo | 20 | Se calla en 17; en 3 propone series que no son |

- **Resuelve 1 de las 13 que puede contestar el INE** (IC 95 %: 1 % a 33 %) y se calla en 17 de las 20 que no (64 % a
  95 %). Las mejoras funcionan con frases sencillas, pero casi no se notan en las reales.
- **No lee los números escritos con palabras.** En «tres millones de parados y un millón de vacantes» solo ve el
  millón, y lo compara con los parados. Ese número aparece en letra en 7 de las 33 frases.
- **Pierde el grupo del que se habla:** con «un 15 % de españoles en paro» usa la tasa de toda la población sin
  preguntar, y con «inmigrantes legales» propone también la total.
- **Los dos fallos anteriores se corrigieron después de medir**, así que la tabla no los refleja: ahora se leen los
  números en letra (`letras.py`) y, si la frase habla de españoles o de extranjeros, el chat busca la serie de ese
  grupo y pregunta. De las cuatro partes de esas dos frases, tres llegan ya a la cifra buena; en «puestos que no se
  cubren» no encuentra las vacantes. Falta medirlo con frases nuevas.
- Newtral elige frases dudosas: no representan todo lo que dicen los políticos.

```bash
python scripts/evaluar_reales.py frases_reales_2
```

### Frases reales de políticos

41 frases de la campaña del 29N de 2026 (PSOE, PP, Vox, Frente Amplio, Sumar y Junts) y su verificación en
Maldita, Newtral o Politicheck: las que llevaban una cifra de economía, vivienda, población o migración en las
páginas consultadas, sin repetir. Una sola pasada, sin tocar el código. Están en `datos/frases_reales.jsonl`,
junto a un titular de prensa sobre el alquiler (R00) que no entra en la cuenta.

| Dónde está la respuesta | Frases | Qué hace el chat |
|---|---|---|
| Un solo dato del INE | 3 | En 2 propone la serie buena; en 1 se calla |
| El INE o Eurostat, comparando fechas o países | 8 | Se calla en las 8 |
| Otro organismo | 30 | Se calla en 26, propone series que no son en 3 y **da un "falso" equivocado en 1** |

- **Casi no sirve todavía para frases reales.** No es que falle mucho: es que se calla. Muchas llevan varias
  cifras o comparan con 2018, y la mayoría depende de la Seguridad Social, ministerios u otras fuentes.
- El "falso" equivocado: comparó el porcentaje de viviendas ocupadas con la subida del precio de la vivienda.
- Con el salario medio, la primera opción era una serie que acaba en 2022 y la buena, de 2024, la segunda. El
  botón no decía de qué año es el dato.

Los dos últimos fallos ya están corregidos, después de esta medida, así que la tabla es la de antes:

- Las reglas fijas de vivienda y PIB solo juzgan frases que hablen de una subida o una bajada, y las de precios
  apartan los de un producto concreto. Lo demás va al buscador.
- Si la frase habla de ahora, no se usa una serie cuyo último dato tenga más de tres años. El botón enseña el
  año del dato, no la cifra.
- Con 116 frases antiguas los resultados no cambian. La mejora con frases reales nuevas está sin medir.

```bash
python scripts/evaluar_reales.py frases_reales
```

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

## Licencia

El código, [MIT](LICENSE). Los datos son del INE y de Eurostat, con sus propias condiciones de uso.
