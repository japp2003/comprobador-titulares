# VerificaLaCifra

[![CI](https://github.com/japp2003/comprobador-titulares/actions/workflows/ci.yml/badge.svg)](https://github.com/japp2003/comprobador-titulares/actions/workflows/ci.yml)

Un político da una cifra sobre España. Este chat busca el dato oficial del INE o de Eurostat, hace la cuenta y responde
**correcto, falso o no comprobable**, con el enlace a la fuente. Funciona en local y sin pagar ninguna API.

![Dos frases en el chat: una comprobada y otra en la que pide elegir la serie](docs/chat.jpg)

## Cómo funciona

1. **Un modelo abierto lee la frase.** No juzga ni ve los datos.
2. **Un agente busca la serie oficial** entre 3.815 tablas y 25.252 cifras del INE. Si nada sirve, busca otra vez.
3. **La persona confirma qué se va a comparar.** No se le enseña el dato, para no influirle.
4. **El código lee el dato, hace la cuenta y escribe la respuesta** con plantillas, para que el modelo no invente cifras.

| Pieza | Para qué |
|---|---|
| Ollama (`qwen3.5:4b`) | Leer la frase y elegir la serie |
| RAG: LangChain, `bge-m3` y pgvector | Encontrar series que no comparten palabras con la frase |
| LangGraph | Volver a buscar y pararse a esperar la confirmación |
| MCP | Usar el verificador desde otro asistente, como Claude |
| FastAPI, Docker y GitHub Actions | La página, arrancarla con un comando y probarla en cada subida |

El detalle y las decisiones están en [Cómo funciona](docs/como_funciona.md).

## Resultados

Con 119 frases nuevas de catorce plenos del Congreso, usadas una sola vez:

| | Resultado |
|---|---|
| Frases con dato del INE que resuelve bien | 29 de 62 (47 %; IC 95 %: 35 % a 59 %) |
| Frases sin dato del INE en las que se calla | 46 de 57 |
| Serie, cuenta o veredicto equivocado | 21 de 119 (18 %; IC 95 %: 12 % a 25 %) |

- **«Bien» supone que la persona elige la serie correcta** cuando está entre las propuestas.
- **La confirmación obligatoria se añadió después**, porque 3 de los 7 veredictos que dio sin preguntar estaban mal. No hace que
  acierte más: deja ver qué se compara. No se ha medido cuánta gente detectaría una lectura equivocada.
- Las frases las eligió y revisó un LLM (Claude), no una persona independiente.

Todas las medidas, con sus fallos, están en [Medidas](docs/medidas.md).

## Probarlo

Con Docker y [Ollama](https://ollama.com) abierto:

```bash
ollama pull qwen3.5:4b && ollama pull bge-m3    # 5 GB, solo la primera vez
docker compose up --build                       # http://127.0.0.1:8000
```

La primera vez tarda unos minutos en crear los vectores; después se guardan. `docker compose down` lo para, y con `-v` los borra.
Ollama va fuera de Docker porque en un Mac los contenedores no pueden usar la GPU. La CI lo arranca con un Ollama de mentira: con el
modelo real, dentro de Docker, todavía no se ha probado.

<details>
<summary>En Linux, sin Docker o solo los tests</summary>

**En Linux**, Ollama tiene que aceptar conexiones de los contenedores: `OLLAMA_HOST=0.0.0.0 ollama serve`. Así queda abierto también a
tu red: usa el cortafuegos. Para otra dirección, `COMPROBADOR_OLLAMA=http://… docker compose up`.

**Sin Docker**, en un Mac con [Postgres.app](https://postgresapp.com):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,rag,mcp]"
sh scripts/base_datos.sh arrancar && python -m comprobador.rag
python -m comprobador.web
```

**Solo los tests**, con el mismo `pip install`. No necesitan Ollama, base de datos ni internet:

```bash
pytest -q && ruff check .
```

</details>

## Lo que no hace

- **Detectar lo engañoso:** puede llamar «correcto» a algo literalmente cierto que confunde.
- **Comprobar datos de otros organismos** (Interior, SEPE, Banco de España). Dice dónde buscar algunos.
- **Comunidades autónomas** ni comparaciones entre grupos.
- **Distinguir siempre** a los extranjeros por nacionalidad de los nacidos fuera, ni calcular el porcentaje de mujeres.
- **Entender una frase en pasado y sin fecha:** «el paro se disparó hasta el 26 %» se compara con el último dato. Se ve al confirmar.
- **Separar bien** todas las frases con dos o tres cifras.

Los márgenes de error y otras decisiones discutibles están en [Limitaciones](docs/como_funciona.md#limitaciones).

## Siguiente

- Medir los 30 titulares etiquetados, con una persona que los revise.
- Notas metodológicas para detectar lo engañoso.
- Trazas con Langfuse y despliegue en Azure.

## Licencia

El código, [MIT](LICENSE). Los datos son del INE y de Eurostat, con sus propias condiciones de uso.
