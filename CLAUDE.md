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
| `src/comprobador/arranque.py` | Datos y agente que comparten la página y el servidor MCP |
| `src/comprobador/eurostat.py` | Instantánea local y descarga de la API |
| `src/comprobador/ine.py`, `datos/ine.json` | Economía, población y migraciones de España, desde 2002 |
| `src/comprobador/buscar.py`, `datos/catalogo_ine.jsonl` | Catálogo de 3.815 tablas y búsqueda por palabras (BM25), que es la referencia |
| `src/comprobador/rag.py`, `scripts/base_datos.sh` | Búsqueda por significado: LangChain, bge-m3 y pgvector |
| `src/comprobador/conceptos.py`, `datos/conceptos_ine.jsonl.gz` | 25.252 cifras nacionales generales, con sus versiones; las rehace `scripts/crear_conceptos.py` |
| `src/comprobador/vocabulario.py` | Palabras que admite una frase de demografía para que la juzguen las reglas fijas |
| `src/comprobador/agente.py` | Grafo de LangGraph: reintenta la búsqueda y da a elegir entre hasta 3 series |
| `src/comprobador/series.py` | Elige la serie con el LLM, lee el dato del INE y hace la cuenta |
| `datos/series.jsonl`, `scripts/evaluar_series.py` | 172 frases con cifra y su valor oficial; mide el agente |
| `datos/busqueda.jsonl` | 45 frases con su tabla: 22 de ajuste y 23 reservadas para la medida final |
| `scripts/crear_catalogo.py`, `evaluar_busqueda.py` | Rehace el catálogo; mide el buscador |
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

## Pendiente antes de seguir

- [ ] Falta `.github/workflows/ci.yml`: no se pudo copiar a esta carpeta. Propón al autor uno que
      ejecute `ruff check .` y `pytest -q` en cada push, y créalo si lo aprueba.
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
- El README solo cuenta lo que funciona. No inventes métricas ni ocultes limitaciones.
- Enseña los cambios y pide confirmación antes de publicar en GitHub o crear recursos de pago.
