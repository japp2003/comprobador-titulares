FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src

# Primero las librerías: así, cambiar el código no obliga a instalarlas otra vez.
COPY pyproject.toml .
RUN python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; \
print('\n'.join(p['dependencies'] + p['optional-dependencies']['rag']))" > librerias.txt \
    && pip install --no-cache-dir -r librerias.txt

COPY src src
COPY datos datos
RUN useradd --create-home comprobador
USER comprobador

EXPOSE 8000
CMD ["python", "-m", "comprobador.web"]
