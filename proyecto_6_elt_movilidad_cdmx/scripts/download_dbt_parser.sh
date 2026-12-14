
#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

WHEELS_DIR="$ROOT_DIR/docker/airflow/wheels"

FILE="dbt_core_experimental_parser-2.0.15-py3-none-manylinux_2_28_x86_64.whl"

URL="https://github.com/dbt-labs/dbt/releases/download/v2.0.15/$FILE"

SHA256="7a97a11b2c927e69daa7e563f3d60bf2336555c76e7f8fa95c9306ab8a1dae19"

EXPECTED_SIZE=56325267

WHEEL_PATH="$WHEELS_DIR/$FILE"

mkdir -p "$WHEELS_DIR"

# Si el archivo ya existe y es válido, no descargarlo nuevamente.
if [[ -f "$WHEEL_PATH" ]]; then
    CURRENT_SHA=$(sha256sum "$WHEEL_PATH" | awk '{print $1}')
    CURRENT_SIZE=$(wc -c < "$WHEEL_PATH")

    if [[ "$CURRENT_SHA" == "$SHA256" ]]; then
        echo "Wheel existente y verificado correctamente."
        exit 0
    fi

    # Si tiene tamaño completo pero checksum incorrecto,
    # eliminarlo para empezar una descarga nueva.
    if [[ "$CURRENT_SIZE" -ge "$EXPECTED_SIZE" ]]; then
        echo "Archivo incompleto o incorrecto. Reiniciando descarga."
        rm -f "$WHEEL_PATH"
    fi
fi

echo "Descargando parser de dbt..."

# Permite reanudar descargas parciales.
curl -fL \
    --show-error \
    --connect-timeout 30 \
    --retry 8 \
    --retry-all-errors \
    --retry-delay 5 \
    -C - \
    -o "$WHEEL_PATH" \
    "$URL"

echo "Verificando integridad SHA-256..."

printf '%s  %s\n' "$SHA256" "$WHEEL_PATH" | sha256sum -c -

if [[ "$(wc -c < "$WHEEL_PATH")" -ne "$EXPECTED_SIZE" ]]; then
    echo "ERROR: El tamaño del archivo no coincide."
    exit 1
fi

echo "Descarga completada y verificada."
