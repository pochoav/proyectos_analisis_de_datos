
FROM apache/airflow:3.4.0-python3.12

ARG AIRFLOW_VERSION=3.4.0
ARG PYTHON_VERSION=3.12

# --------------------------------------------------
# Instalación de dbt en un entorno virtual aislado
# --------------------------------------------------

USER root

# Copiar dependencias y wheel local previamente verificado.
COPY docker/airflow/requirements-dbt.txt /tmp/requirements-dbt.txt

COPY docker/airflow/wheels/dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl /tmp/dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl

# Crear entorno virtual, validar el wheel e instalar dbt.
RUN set -eux; \
    printf '%s  %s\n' \
        '7a97a11b2c927e69daa7e563f3d60bf2336555c76e7f8fa95c9306ab8a1dae19' \
        '/tmp/dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl' | sha256sum -c -; \
    python -m venv /opt/dbt-venv; \
    /opt/dbt-venv/bin/pip install --no-cache-dir --upgrade pip; \
    /opt/dbt-venv/bin/pip install --no-cache-dir /tmp/dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl; \
    /opt/dbt-venv/bin/pip install --no-cache-dir -r /tmp/requirements-dbt.txt; \
    ln -sf /opt/dbt-venv/bin/dbt /usr/local/bin/dbt; \
    chmod -R a+rX /opt/dbt-venv; \
    rm -f /tmp/dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl

# --------------------------------------------------
# Instalación de Airflow y dependencias de extracción
# --------------------------------------------------

USER airflow

COPY docker/airflow/requirements-airflow.txt /tmp/requirements-airflow.txt

RUN pip install --no-cache-dir \
    "apache-airflow==${AIRFLOW_VERSION}" \
    --constraint \
    "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt" \
    -r /tmp/requirements-airflow.txt

# --------------------------------------------------
# Validaciones durante la construcción
# --------------------------------------------------

RUN dbt --version \
    && /opt/dbt-venv/bin/python -m pip check \
    && python -c "import pandas, pyarrow, db_dtypes, requests; from google.cloud import bigquery; print('imports OK')"

