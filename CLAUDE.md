# Comprobador de titulares: contexto para Claude Code

## Objetivo

Proyecto de portfolio para GitHub (usuario `japp2003`), pensado para defenderlo en entrevistas de
puestos de IA. Recibe un titular económico, lo contrasta con Eurostat y devuelve **correcto, falso,
engañoso o no comprobable**, con la cuenta y la fuente.

Debe enseñar lo que piden las ofertas: RAG, agentes, LangGraph, MCP, evaluación, SQL, Docker y
Azure. Cada tecnología tiene que hacer falta de verdad: el autor debe poder justificarla.

## Cómo trabajar con el autor

- Habla siempre en castellano, con respuestas cortas; mejor listas y tablas que prosa.
- Tiene nivel alto en estadística, R y programación.
- Corrígele y dile claramente cuándo una idea no convence.
- Dedica unas 8-10 horas a la semana: avanza en pasos pequeños que queden funcionando.
- Explica las decisiones de diseño: tendrá que defenderlas él.

## Estado

**Versión 1.0.0 cerrada el 2026-12-26**, con sus límites en el README. Publicada en GitHub ese día, con permiso del autor.
Hecho: datos, verificación numérica, 30 titulares etiquetados, evaluador y tests.
Primer chat local con Ollama (`qwen3.5:4b`), **sin medir todavía** con los 30 titulares.
Los filtros de `extraer.py` se ajustaron con otros titulares, pero Claude ya había leído los 30 (sin
etiquetas): su resultado será algo optimista. Haz la medida limpia con titulares reales nuevos.
RAG y agente LangGraph hechos y medidos: busca tablas y cifras del INE, propone hasta 3 series, el usuario
elige y juzga. Última medida limpia: la buena está entre las propuestas en 8 de 12, y si el INE no tiene la
respuesta se calla en 12 de 14 (sin el filtro: 10 de 12 y 5 de 14). Punto débil: series muy parecidas.
Servidor MCP hecho y probado con el cliente de Python y, con dos frases, desde Claude Code. El chat no detecta lo engañoso.

| Ruta | Qué hace |
|---|---|
| `src/comprobador/modelos.py` | Esquema `Afirmacion`; la rellena el código a partir de `Ficha` |
| `src/comprobador/extraer.py` | El LLM rellena `Ficha`; el código borra lo que no esté en el texto |
| `src/comprobador/chat.py` | Pregunta lo que falta, juzga y cita |
| `src/comprobador/nombres.py` | Glosario a mano que aclara los nombres de las series del INE |
| `src/comprobador/redactar.py` | Escribe la respuesta en frases normales, con plantillas y sin LLM |
| `src/comprobador/web.py`, `chat.html` | FastAPI y página: `python -m comprobador.web` |
| `src/comprobador/servidor_mcp.py` | 4 herramientas MCP por stdio: `python -m comprobador.servidor_mcp`. Sin `print()` |
| `.mcp.json` | Conecta el servidor a Claude Code. Usa `.venv/bin/python` |
| `src/comprobador/fechas.py` | Deja solo los datos publicados el día en que se dijo la frase |
| `tests/test_confirmar.py` | Exige que ningún veredicto salga sin confirmar |
| `Dockerfile`, `compose.yaml` | Todo con `docker compose up --build` y Ollama abierto |
| `src/comprobador/arranque.py` | Datos y agente que comparten la página y el servidor MCP |
| `src/comprobador/eurostat.py` | Instantánea local y descarga de la API |
| `src/comprobador/ine.py`, `datos/ine.json` | Economía, población y migraciones de España, desde 2002 |
| `src/comprobador/buscar.py`, `datos/catalogo_ine.jsonl` | Catálogo de 3.815 tablas y búsqueda por palabras (BM25), que es la referencia |
| `src/comprobador/rag.py`, `scripts/base_datos.sh` | Búsqueda por significado: LangChain, bge-m3 y pgvector |
| `src/comprobador/conceptos.py`, `datos/conceptos_ine.jsonl.gz` | 25.252 cifras nacionales generales, con sus versiones; las rehace `scripts/crear_conceptos.py` |
| `src/comprobador/vocabulario.py` | Palabras que admite una frase, de demografía o de economía, para que la juzguen las reglas fijas |
| `src/comprobador/agente.py` | Grafo de LangGraph: reintenta la búsqueda y da a elegir entre hasta 3 series |
| `src/comprobador/series.py` | Elige la serie con el LLM, lee el dato del INE y hace la cuenta |
| `datos/series.jsonl`, `scripts/evaluar_series.py` | 172 frases con cifra y su valor oficial; mide el agente |
| `datos/frases_reales.jsonl`, `frases_reales_2.jsonl`, `scripts/evaluar_reales.py` | 41 frases del 29N y un titular; 33 de Newtral. Con su verificación enlazada; ya usadas |
| `datos/frases_reales_3.jsonl` | 36 frases: 17 titulares, 16 de políticos y 3 virales. Ya usadas (2026-12-23) |
| `datos/frases_reales_4.jsonl` | 24 titulares con meses o trimestres. Ya usados (2026-12-24) |
| `datos/frases_reales_5.jsonl` | 23 titulares, 19 del INE y 4 de otros organismos. Ya usados (2026-12-26) |
| `datos/frases_reales_6.jsonl` | 35 frases de políticos: 21 con dato del INE y 14 sin él. Ya usadas (2026-12-26) |
| `datos/frases_reales_7.jsonl` | 31 frases de políticos con su fecha: 23 con dato del INE y 8 sin él. Ya usadas (2026-12-26) |
| `datos/frases_reales_8.jsonl` | 35 frases de políticos con su fecha: 28 con dato del INE y 7 sin él. Ya usadas (2026-12-26) |
| `datos/frases_reales_9.jsonl` | 54 frases de cuatro plenos del Congreso con su fecha: 41 con dato del INE y 13 sin él. Ya usadas (2026-12-26) |
| `datos/frases_reales_10.jsonl` | 119 frases de catorce plenos con su fecha: 62 con dato del INE y 57 sin él. Ya usadas (2026-12-26) |
| `datos/busqueda.jsonl` | 45 frases con su tabla: 22 de ajuste y 23 reservadas para la medida final |
| `scripts/crear_catalogo.py`, `evaluar_busqueda.py` | Rehace el catálogo; mide el buscador |
| `src/comprobador/principales.py` | Las series más citadas, a mano: fechas, meses y trimestres |
| `src/comprobador/organismos.py` | Lista a mano de lo que no publica el INE y quién lo publica |
| `src/comprobador/letras.py` | "Tres millones y medio" -> "3,5 millones", por código |
| `src/comprobador/partir.py` | El LLM separa las frases con varias cifras; el código comprueba que no cambien |
| `src/comprobador/verificar.py` | Comprueba la afirmación y enseña la cuenta |
| `src/comprobador/evaluar.py` | Acierto, IC de Wilson, F1 y confusión |
| `datos/eurostat.json` | 11 series anuales congeladas, 2019-2025 |
| `datos/titulares.jsonl` | 30 casos: 9 correctos, 9 falsos, 6 engañosos, 6 no comprobables |
| `scripts/actualizar_datos.py` | Compara con Eurostat y el INE; `--guardar eurostat` o `ine` |

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,rag,mcp]"
sh scripts/base_datos.sh arrancar && python -m comprobador.rag   # vectores, unos 3 minutos
python scripts/evaluar_busqueda.py
pytest -q && ruff check .
python -m comprobador E03 E21
```

## Decisiones tomadas

1. **La cuenta la hace código, nunca el LLM.** El LLM entiende el titular y explica el resultado.
2. **Los datos de evaluación están congelados.** Una revisión de Eurostat puede cambiar etiquetas.
3. **Los engañosos son literalmente ciertos** según `se_cumple`; los falsos, no. Un test lo exige.
4. **Solo juzga paro, inflación, PIB, vivienda, población y migraciones** por ahora. Esas series
   son fijas. Para lo demás, el RAG busca la serie; si no está claro, solo propone tablas.
5. **El INE es la segunda fuente**, para meses y trimestres. El autor anuló el 2026-12-23 la
   regla de no usarlo. Ojo: el paro español de Eurostat sale de la EPA del INE, así
   que no son fuentes independientes.
6. **Sin Kubernetes ni fine-tuning:** aquí no hacen falta.
7. **Sin gastar dinero de momento:** LLM abierto en el Mac del autor (M1, 16 GB), no API de pago.
8. **El entorno y la base de datos van fuera del Escritorio** (`~/.venvs`, `~/.comprobador`): iCloud
   lo sincroniza y retira archivos cuando falta disco. `.venv` es un enlace.
9. **El vector de cada tabla mezcla su título (0,7) y la descripción de su operación (0,3).** Elegido
   con las 22 frases de ajuste. Reescribir la frase con el LLM no mejoró claramente y tarda unos 4 s.
10. **El LLM elige la serie sin ver la cifra ni los datos**, para que no escoja la que le cuadra.
11. **La interfaz es un chat.** Si falta país, periodo o medida, pregunta antes de juzgar. Enlaza el
   dato oficial, no una noticia.
12. **El agente no juzga con una serie elegida por él sin que el usuario la confirme** (2026-12-23): en la
   medida limpia, 7 de 17 usaban otra serie. No enseña el dato al preguntar. Si la cifra no cuadra en
   magnitud, no busca otra serie: sería pescar. Un revisor con el mismo modelo se probó y no servía.
13. **Propone hasta tres series, no una.** El modelo pequeño confunde series parecidas; el usuario, no tanto.
   Dos preguntas al LLM (una por lista) no mejoraban: 30 de 39 frente a 31.
14. **Las reglas fijas de demografía usan una lista cerrada de palabras.** Si la frase dice algo más, va al
   buscador: es mejor preguntar de más que juzgar con otra cifra.
15. **Una serie solo se propone si el modelo da al menos 0,3 de probabilidad a que mida lo mismo** (`UMBRAL`).
   Fijado con 94 frases usadas. Pedirle qué organismo publica el dato no servía: respondía al azar.
16. **El LLM no escribe nombres de series ni respuestas:** cambiaba lo que miden. Glosario y plantillas.
17. **MCP por stdio y con el agente dentro**, no solo la lectura de datos: así las reglas son las mismas. La
   elección de la persona aquí solo se pide en la descripción; el código no puede exigirla.

18. **Vivienda y PIB son variaciones:** la regla fija exige una palabra de cambio (`CAMBIO`). Sin año en la frase, se
   descarta la serie con el último dato de hace más de tres (`ANTIGUEDAD`): mejor callar que un falso viejo.

19. **"Desde 2018" da un intervalo, no un número** (`leer_cambio`): precios desde cada mes de 2018; empleo, mismo trimestre y
   año completo; lo que se suma, años completos. Es verdadero si la cifra cae dentro. Tasas, no: es ambiguo.
20. **El catálogo guarda las 8 versiones más nuevas de cada cifra y las 4 más viejas:** el INE abrió series de la EPA
   que empiezan en 2026 y sin las viejas no se llega a 2018.

21. **Las frases con varias cifras las separa el LLM y las vigila el código** (`fiables`). Se enseñan las partes y el usuario
   elige: así ve si la separación es fiel. Si no pasa el control, no se juzga.
22. **"Ha subido un 43 %" sin fecha se pregunta:** antes se comparaba con el último año y salía falso.
23. **El paro de españoles o extranjeros no se juzga con la tasa total:** se pregunta (`POR_ORIGEN`). Con extranjeros se
   quitan antes de elegir las series que no los nombran; con españoles se deja la total, porque puede querer decir todos.

24. **Lo que se suma se suma y lo que se mide en un momento se resta** (`Dicho.cuenta`): llegadas, por años completos;
   ocupados, la diferencia. Con migraciones se ofrecen llegadas y saldo. Si falta el año en curso, no juzga (`incompleto`).
25. **Lo que publica otro organismo lo decide una lista, no el LLM** (`organismos.py`): confunde desahucio con ejecución
   hipotecaria. Lo que va detrás de «tras» o «pese a» es contexto y no cuenta.
26. **Una décima en el IPC de un mes no es «falso»** (`MARGEN_ADELANTO`): el INE publica un adelanto y luego lo corrige.
27. **Comparar dos grupos no se juzga** («ellas ganan un 16 % menos»): un solo dato no lo mide.
28. **Sin fecha, juzga con los datos de hoy.** En precios, si se cumplía hace uno o dos meses, no juzga (`hace_poco`). Con la
   fecha de la frase, ver la 41.
29. **Sin lugar en la frase, solo series nacionales** (`es_de_otro_lugar`), y las peticiones al INE se repiten una vez.

30. **Meses y trimestres** (`Dicho.periodo`, `Dicho.tramo`): los meses se suman y los trimestres se restan. Sin año, pregunta.
   Si no hay serie de la variación, la calcula con la cantidad (`como_cambio`). Si solo hay serie anual, busca su gemela mensual.
31. **Si el buscador no encuentra serie, el resultado es «no comprobable»**, nunca el veredicto de la regla fija.
32. **El coeficiente de variación no se ofrece nunca** (es el error de la encuesta); la variación mensual, solo si la frase la dice.

33. **Una cantidad y su cambio se separan por código** (`mismo_dato`): quita una cifra cada vez y no añade palabras.
34. **Medio punto de diferencia en un mes o trimestre puede ser una revisión del INE** (`MARGEN_REVISADO`): no se juzga. En
   precios no se aplica: el IPC tiene su propio margen.
35. **El signo lo da el verbo más cercano antes de la cifra** (`_signo`), sin contar lo que va detrás de «tras» o «pese a».
36. **Las series de `principales.py` se ofrecen siempre**, aunque el modelo las puntúe bajo: tiraba «Electricidad» en una frase
   sobre la electricidad. No suben de puesto y decide la persona.
37. **Semana Santa o «en un mes» no se juzgan:** el INE no publica ese plazo.

38. **«Bajó 11 puntos» es la diferencia de una tasa.** «La tasa bajó un 40 %» solo se juzga si la tasa era menor de 40: si no,
   podrían ser puntos (`_ambiguo`).
39. **Si solo se cumple partiendo de otro trimestre, no es falso** (`dudoso`): «desde 2022» puede ser desde el cierre de 2021.
40. **El alquiler no se juzga con el IPC:** mide los contratos en vigor y los políticos hablan de los pisos que se anuncian.
41. **La fecha de la frase la pone la persona, no el LLM** (`fechas.py`). `INEEnFecha` quita lo publicado después, según el
   calendario del INE, y las cuentas no cambian. Las cifras corregidas luego salen corregidas. Eurostat: día aproximado a mano.

42. **Los hogares con todos en paro no se juzgan:** el INE los reparte en varias series y la tasa de paro es otra cosa.
43. **«En el último trimestre» es el último publicado** (`con_trimestre`), no el cuarto. «El último trimestre del año», sí.
44. **De la temporalidad se ofrecen dos series**, todos los asalariados y sector privado: los políticos citan las dos (`SUELTAS`).
45. **Si a una serie le falta el dato, se prueban sus versiones** (`con_versiones`): el INE abrió en 2026 series que ya existían. Solo
   si falta el dato, nunca porque no cuadre.

46. **Si la frase nombra un grupo, la serie tiene que nombrarlo** (`es_de_otro_grupo`): público, privado, sector, sexo, edad, exclusión,
   inquilinos, mediana. Lo decide el código. Prefiere callarse a comparar con el total. «No trabaja» no es la tasa de empleo ni la de paro.
47. **El empleo privado es el del INE con autónomos** (EPA413946): se llama «asalariado», pero es el total menos el público.
48. **Un salario «al mes» se compara con el anual en 14 y en 12 pagas** (`_al_mes`): basta con que cuadre una y se enseñan las dos.
49. **«Inquilinos pobres» ofrece pobreza y AROPE, con sus dos definiciones.** El PIB español del año vale desde el avance del INE de enero.

50. **Sin preguntar solo se juzga si se reconoce toda la frase** (`_sin_reconocer`, `vocabulario.py`), también en economía. Si sobra una palabra,
   va al buscador, se ofrece además la serie general (`general`) y se dice qué palabra no se entiende. Mejor preguntar de más.
51. **Una cifra aproximada admite un 10 %** (`TOLERANCIA_APROXIMADA`): «ronda el 10 %» vale de 9 a 11.
52. **«Acumulada» es un cambio entre dos fechas**; sin fecha, se pregunta. El PIB es el real y el total si la frase no dice otra cosa.

53. **Ningún veredicto sale sin confirmar** (2026-12-26, aprobado por el autor): también los de las series fijas (nodo `entender`,
   `Respuesta.lectura`). Se dice qué se compara y de cuándo, nunca el dato ni si se cumple. Con «No, es otra cosa» busca otra serie si la
   frase dice el año; si no, se calla. No mejora el acierto: hace visible el error. Si se añade una serie fija, ponle texto en `redactar.MIDE`.

54. **Docker: tres contenedores y Ollama fuera** (`compose.yaml`, 2026-12-26). En un Mac los contenedores no usan la GPU. La base no abre
   puertos y por eso va sin contraseña; la página solo se ve desde el ordenador. `preparar` crea los vectores solo si faltan
   (`rag.completa`). En el Mac del autor no hay Docker: se prueba en la CI (pasa desde el 2026-12-26) con `tests/ollama_falso.py` y `tests/humo.sh`.

## Pendiente antes de seguir

- [ ] Décima medida (2026-12-26), 119 frases de plenos con su fecha: de las 62 con dato del INE, 29 bien, 6 a medias, 15 calladas y 12
      mal; en las otras 57, 46 calladas y 9 mal. Igual que la novena (47 % frente a 49 %): se ha estancado. De 7 veredictos directos, 3 mal:
      ahora se confirman antes (decisión 53), pero la lectura sigue siendo mala: «la inflación ha subido un 22 % desde 2018» compara tasas; «el paro se disparó hasta el 26 %», en pasado y sin
      fecha, usa el dato de hoy; «llegaron 63.000 inmigrantes» eran irregulares. Falta también: nacionalidad extranjera, porcentaje de
      mujeres, alimentos por comunidad, sumar respuestas de fin de mes y series que acaban antes que otra igual.

- [ ] Novena medida (2026-12-26), 54 frases de plenos con su fecha: de las 41 con dato del INE, 20 bien, 4 a medias, 12 calladas y 5 mal; en
      las otras 13 se calla en 11. Mejor que la octava (9 de 28), pero puede ser azar (p = 0,17). Arreglos hechos después, sin medir
      con frases nuevas (decisiones 50-52). Falta: avisar cuando la cifra cuadraba con el trimestre anterior; la tasa de paro de 2018,
      que no está en la copia local; «cuatro años», «quince años» y «la cesta de la compra está un 36 % más cara». La décima ya
      las midió.

- [ ] Octava medida (2026-12-26), 35 frases de políticos con su fecha: de las 28 con dato del INE, 9 bien, 1 a medias, 12 calladas y 6
      mal; en las otras 7 se calla en 6. Sin mejora clara sobre la séptima (9 de 23). Arreglos hechos después, sin medir con frases
      nuevas (decisiones 46-49). Falta: comunidades autónomas, jóvenes ocupados y «suma 89.900 ocupados» como subida. Fallos que tuvo: «el 45 % de los
      inquilinos es pobre» sale correcto por casualidad con «alquiler inferior al precio de mercado»; empleo público, empleo privado y
      mujeres ocupadas pierden el grupo; «pobreza o exclusión» (AROPE) va a pobreza; mediana salarial mensual. Se calla con
      comunidades autónomas, turismo por trimestre y el PIB anual antes de que lo publique Eurostat.

- [ ] Séptima medida (2026-12-26), 31 frases de políticos con su fecha: de las 23 con dato del INE, 9 bien, 2 a medias, 8 calladas y 4
      mal; en las otras 8 se calla en 7. Con los datos de hoy, 5 de las 9 saldrían falsas. Arreglos hechos después, sin medir con frases nuevas (decisiones
      42-45). Falta: «uno de cada cuatro»; «por debajo del 10 % por primera vez en 17 años» pregunta de qué año a qué año; dos cifras
      del mismo dato («24.000 € hace ocho años, hoy 30.000 €»); y la temporalidad del 16 %, falsa por una décima que corrigió el INE.

- [ ] Sexta medida (2026-12-26), 35 frases de políticos: de las 21 con dato del INE, 3 bien, 2 a medias, 10 calladas y 6 mal; en las
      otras 14 se calla en 13. Arreglos hechos después, sin medir con frases nuevas. Falta: separar tres cifras en una frase,
      «del 26 % al 20 %» sin años. Juzgar con la fecha está hecho y medido en la séptima.

- [ ] Quinta medida (2026-12-26), 19 titulares del INE: 6 bien, 3 a medias, 5 callados y 5 mal; en los 4 de otros organismos se
      calla. Arreglos hechos después, sin medir con frases nuevas. Falta: al separar una frase, el LLM pierde el
      sujeto («el tipo supera el 3 %») y se busca otra cosa.

- [ ] Cuarta medida (2026-12-24), 24 titulares con meses o trimestres: 5 bien, 1 a medias, 11 callados y 7 mal. Arreglos
      hechos después, sin medir con frases nuevas. Los tres fallos que quedaban (dos cifras del mismo
      dato, comercio minorista y ejecuciones hipotecarias) están hechos el 2026-12-26.
- [ ] iCloud retiró del disco archivos del proyecto el 2026-12-24 y todo se paró. El autor debe sacar la carpeta del Escritorio.

- [ ] Tercera medida (2026-12-23): resuelve 3 de las 24 que tiene el INE y se calla en 10 de 12 de las demás. Arreglos hechos
      después, sin medir con frases nuevas. Los cambios entre trimestres y las sumas de meses
      están hechos. Falta: variación anual de viviendas turísticas y comparar grupos.

- [ ] Segunda medida con frases reales (`frases_reales_2.jsonl`, 33, ya usadas, 2026-12-23): resuelve 1 de las 13 que
      tiene el INE y se calla en 17 de 20 de las demás. Después se corrigieron los números en letra y el grupo del que
      se habla (sin medir con frases nuevas). Falta: sumas y diferencias entre años ("han entrado ocho millones").

- [ ] Frases reales (2026-12-23): de 41, solo 3 se resuelven con un dato del INE; 8 piden comparar fechas o
      países y 30 son de otro organismo. Fallos: R15 (regla fija de vivienda juzga otra cosa), series
      acabadas (salario de 2022) y frases con varias cifras. Los dos primeros, corregidos después de medir.

- [x] CI en `.github/workflows/ci.yml`: pasa en GitHub (2026-12-26). Repositorio: github.com/japp2003/comprobador-titulares. Se sube con
      GitHub Desktop. Los commits usan el correo oculto de GitHub (`git config user.email` de este repositorio): no lo cambies.
- [x] `python scripts/actualizar_datos.py` contra la API real, 2026-12-23: 77 valores, 0 cambios.
      Enseña los cambios al autor antes de usar `--guardar`.
- [ ] Etiquetado ciego. El autor rellena `datos/etiquetado_ciego.csv` (ids barajados: cruza por el
      texto del titular). **No le enseñes veredictos.** Después, kappa de Cohen y revisión juntos.
      `datos/etiquetado_claude.csv` es otra pasada de Claude: no cuenta como anotador humano.

## Hoja de ruta

1. **Chat sencillo con Eurostat.** Extracción con un modelo abierto en el Mac: titular →
   `Afirmacion`, o ninguna si no es comprobable. Mide por separado la extracción y el veredicto.
   Con el PIB, una diferencia pequeña se avisa como posible revisión (`MARGEN_REVISION`), no como
   falsa. Mejora posible: guardar los datos tal como se publicaron.
   Banco de España, BCE u OCDE solo si cubren algo que falte.
2. **Enfoque: frases de políticos sobre España** (decisión del autor, 2026-12-23): economía,
   demografía, migración y vivienda. España por defecto. Por bloques, cada uno con fuente oficial.
   Hecho: población y migraciones con la API del INE, España por defecto y "el último año".
   Pendiente: parados, salarios, alquiler, hipotecas.
3. **RAG con LangChain** (hecho), PostgreSQL y pgvector sobre el catálogo de series oficiales: encuentra qué
   serie corresponde a cada frase, en vez de reglas a mano. Añade notas metodológicas para detectar lo
   engañoso. Mide la recuperación y compárala con las reglas; si no mejora, dilo en el README.
4. **Agente con LangGraph** (hecho): extraer → buscar serie → consultar → verificar → veredicto con cita.
   **Servidor MCP** propio (hecho).
   Después: transcripción de un debate → tabla de frases comprobadas. Frases de todos los partidos y
   mismas reglas para todos. Interior (entradas irregulares) publica PDF y bloquea la lectura
   automática: descarga a mano.
5. **FastAPI, Langfuse y Docker.**
6. **Azure**, al final y con límite de gasto.

Ampliar los titulares a 150-200, con casos reales, antes de comparar versiones: con 30, un 80 % de
acierto tiene un IC 95 % de 63 % a 90 %.

## Reglas

- Todas las frases de `busqueda.jsonl` y `series.jsonl` (también `conceptos`, `final` y `huecos`) ya se usaron (2026-12-23). Para comparar otra
  versión del buscador hacen falta frases nuevas. Sus tablas válidas las puso Claude, y faltan algunas.
- No metas en los prompts titulares del conjunto de evaluación ni sus motivos: sería hacer trampa.
- No cambies una etiqueta para que pase un test; enséñale el caso al autor.
- Claves en `.env` (ya ignorado por git), nunca en el código ni en el README.
- El README solo cuenta lo que funciona. No inventes métricas ni ocultes limitaciones. Es corto a propósito (2026-12-26): el detalle va en
  `docs/como_funciona.md`, y las medidas, enteras y con sus fallos, en `docs/medidas.md`.
- Enseña los cambios y pide confirmación antes de publicar en GitHub o crear recursos de pago.
