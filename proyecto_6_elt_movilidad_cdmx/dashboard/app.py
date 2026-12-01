# Página TEMPORAL: solo comprueba la conexión a BigQuery. Se reemplaza en el Paso 8.
import os

import streamlit as st
from google.cloud import bigquery

st.set_page_config(page_title="Movilidad CDMX", layout="wide")
st.title("Monitoreo de movilidad CDMX")

project = os.environ.get("GCP_PROJECT_ID")
location = os.environ.get("BQ_LOCATION")

try:
    client = bigquery.Client(project=project, location=location)
    rows = list(client.query("SELECT 1 AS ok").result())
    st.success(f"Conexión a BigQuery correcta (proyecto: {project}, ubicación: {location}).")
except Exception as exc:
    st.error(f"No se pudo conectar a BigQuery: {exc}")
