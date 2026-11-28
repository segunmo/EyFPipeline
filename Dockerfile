# Imagen única del pipeline: producción (python -m pipeline.produccion <mes>) y fábrica
# (python -m fabrica <etapa>) usan la misma, así el código de features es el mismo en los dos
# (ADR 0012, 0015). Se construye con Cloud Build en linux/amd64: `make imagen`.
FROM python:3.14.2-slim

# LightGBM necesita OpenMP en tiempo de ejecución.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# El código va después de las dependencias: cambiar código no reinstala nada.
COPY comun/ comun/
COPY pipeline/ pipeline/
COPY fabrica/ fabrica/
COPY referencia/ referencia/

# Sin root: el job no necesita privilegios.
RUN useradd --create-home pipeline
USER pipeline
ENV PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib

ENTRYPOINT ["python", "-m"]
CMD ["pipeline.produccion", "--help"]
