#!/usr/bin/env python3
"""Inspección de fuentes de movilidad CDMX (solo lectura).

- Consulta el catálogo CKAN (package_show) de los conjuntos de afluencia.
- Muestrea el inicio y el final de los recursos CSV sin guardarlos en disco.
- Descubre los feeds de Ecobici desde gbfs.json y muestra su estructura real.

Imprime el informe en stdout y los avisos en stderr. No escribe archivos
ni carga nada a BigQuery.

Uso:
    docker compose exec -T airflow python /opt/airflow/scripts/inspect_sources.py
"""
from __future__ import annotations

import io
import json
import logging
import os
import sys
from collections import Counter
from datetime import datetime, timezone

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

CKAN_BASE_URL = os.environ.get("CKAN_BASE_URL", "https://datos.cdmx.gob.mx").rstrip("/")
GBFS_DISCOVERY_URL = os.environ.get(
    "GBFS_DISCOVERY_URL", "https://gbfs.mex.lyftbikes.com/gbfs/gbfs.json"
)

PACKAGE_IDS = [
    "afluencia-diaria-del-metro-cdmx",
    "afluencia-diaria-de-metrobus-cdmx",
    "afluencia-diaria-de-la-red-de-transporte-de-pasajeros",
    "afluencia-diaria-servicio-de-transportes-electricos",
]
GBFS_FEEDS = [
    "system_information",
    "station_information",
    "station_status",
    "system_alerts",
    "free_bike_status",
]

TIMEOUT = (10, 60)  # (conexión, lectura) en segundos
SAMPLE_BYTES = 256 * 1024
SAMPLE_ROWS = 3
DATE_HINTS = ("fecha", "date", "anio", "año", "mes")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("inspect_sources")
FAILURES: list[str] = []


# ----------------------------------------------------------------- utilidades
def build_session() -> requests.Session:
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "cdmx-mobility-inspector/1.0"})
    return session


def section(title: str) -> None:
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def safe(label: str, func, *args, **kwargs):
    """Ejecuta func; si falla, registra el error y continúa con lo demás."""
    try:
        return func(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        msg = f"{label}: {type(exc).__name__}: {exc}"
        log.error(msg)
        FAILURES.append(msg)
        print(f"  !! ERROR ({msg})")
        return None


def get_json(session: requests.Session, url: str, params: dict | None = None) -> dict:
    response = session.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def short(value, limit: int = 300) -> str:
    text = "" if value is None else str(value).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "..."


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def human_ts(value) -> str:
    if isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(value, tz=timezone.utc)
        age = (datetime.now(timezone.utc) - moment).total_seconds() / 60
        return f"{value} -> {moment.isoformat()} (hace {age:.1f} min)"
    return str(value)


# ----------------------------------------------------------------------- CKAN
def ckan_action(session: requests.Session, action: str, **params) -> dict:
    data = get_json(session, f"{CKAN_BASE_URL}/api/3/action/{action}", params=params)
    if not data.get("success"):
        raise RuntimeError(f"CKAN {action} devolvió success=false: {data.get('error')}")
    return data["result"]


def decode_text(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def detect_delimiter(header_line: str) -> str:
    counts = {d: header_line.count(d) for d in (",", ";", "|", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def fetch_head(session: requests.Session, url: str) -> tuple[bytes, dict, bool]:
    headers = {"Accept-Encoding": "identity"}
    with session.get(url, headers=headers, stream=True, timeout=TIMEOUT) as response:
        response.raise_for_status()
        meta = {
            key: response.headers.get(key)
            for key in ("Content-Type", "Content-Length", "Last-Modified", "Accept-Ranges")
        }
        buffer = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            buffer.extend(chunk)
            if len(buffer) >= SAMPLE_BYTES:
                break
    return bytes(buffer), meta, len(buffer) >= SAMPLE_BYTES


def fetch_tail(session: requests.Session, url: str) -> bytes | None:
    headers = {"Range": f"bytes=-{SAMPLE_BYTES}", "Accept-Encoding": "identity"}
    response = session.get(url, headers=headers, stream=True, timeout=TIMEOUT)
    try:
        if response.status_code == 416:
            return None
        response.raise_for_status()
        if response.status_code != 206:
            return None
        return response.content
    finally:
        response.close()


def date_columns(columns) -> list:
    return [c for c in columns if any(hint in str(c).lower() for hint in DATE_HINTS)]


def describe_tail(session, url, columns, delimiter, encoding) -> None:
    raw = fetch_tail(session, url)
    if raw is None:
        print("  Final del archivo: el servidor no admite Range; no se muestrea el final.")
        return
    raw = raw[raw.find(b"\n") + 1 :]  # descarta la primera línea (probablemente cortada)
    text = raw.decode(encoding, errors="replace")
    tail = pd.read_csv(
        io.StringIO(text),
        sep=delimiter,
        header=None,
        names=list(columns),
        index_col=False,
        on_bad_lines="skip",
    )
    print(f"  Final del archivo ({len(tail)} filas en la muestra), últimas {SAMPLE_ROWS}:")
    for record in tail.tail(SAMPLE_ROWS).to_dict("records"):
        print("    " + dumps(record))
    for col in date_columns(columns):
        if len(tail):
            print(f"  Última fila, columna {col!r}: {tail[col].iloc[-1]!r}")


def describe_csv(session: requests.Session, url: str) -> None:
    raw, meta, truncated = fetch_head(session, url)
    for key, value in meta.items():
        print(f"  HTTP {key}: {value}")
    if truncated:
        cut = raw.rfind(b"\n")
        if cut > 0:
            raw = raw[: cut + 1]
    text, encoding = decode_text(raw)
    lines = text.splitlines()
    if not lines:
        print("  Archivo vacío.")
        return
    header_line = lines[0]
    delimiter = detect_delimiter(header_line)
    df = pd.read_csv(io.StringIO(text), sep=delimiter, nrows=5000, on_bad_lines="skip")
    print(f"  Encabezado crudo: {header_line!r}")
    print(
        f"  Codificación: {encoding} | separador: {delimiter!r} | "
        f"filas en la muestra: {len(df)} | columnas: {df.shape[1]}"
    )
    print("  Columnas (nombre | tipo inferido en la muestra | nulos | ejemplo):")
    for col in df.columns:
        has_value = df[col].notna().any()
        example = df[col].dropna().iloc[0] if has_value else None
        print(f"    {col!r:<40} {str(df[col].dtype):<10} {int(df[col].isna().sum()):>5}  {example!r}")
    print(f"  Inicio del archivo, primeras {SAMPLE_ROWS} filas:")
    for record in df.head(SAMPLE_ROWS).to_dict("records"):
        print("    " + dumps(record))
    for col in date_columns(df.columns):
        print(f"  Primera fila, columna {col!r}: {df[col].iloc[0]!r}")
    complete = (not truncated) and len(df) < 5000
    if complete:
        print(f"  Archivo leído completo ({len(df)} filas). Últimas {SAMPLE_ROWS} filas:")
        for record in df.tail(SAMPLE_ROWS).to_dict("records"):
            print("    " + dumps(record))
        for col in date_columns(df.columns):
            print(f"  Última fila, columna {col!r}: {df[col].iloc[-1]!r}")
    else:
        safe("muestreo del final del CSV", describe_tail, session, url, df.columns, delimiter, encoding)


def describe_datastore(session: requests.Session, resource_id: str) -> None:
    result = ckan_action(session, "datastore_search", resource_id=resource_id, limit=SAMPLE_ROWS)
    fields = ", ".join(f"{f.get('id')}:{f.get('type')}" for f in result.get("fields", []))
    print(f"  DataStore total de registros: {result.get('total')}")
    print(f"  DataStore campos (id:tipo): {fields}")
    for record in result.get("records", []):
        print("    " + dumps(record))


def inspect_package(session: requests.Session, package_id: str) -> None:
    section(f"CKAN · {package_id}")
    pkg = ckan_action(session, "package_show", id=package_id)
    print(f"Título: {pkg.get('title')}")
    print(f"Organización: {(pkg.get('organization') or {}).get('title')}")
    print(f"Creado: {pkg.get('metadata_created')} | Modificado: {pkg.get('metadata_modified')}")
    print(f"Descripción: {short(pkg.get('notes'))}")
    extras = pkg.get("extras") or []
    if extras:
        print("Extras: " + dumps(extras)[:600])
    resources = pkg.get("resources", [])
    print(f"Recursos: {len(resources)}")
    for index, res in enumerate(resources, start=1):
        print(f"\n--- Recurso {index}/{len(resources)}")
        for key in ("id", "name", "format", "mimetype", "size", "created", "last_modified", "datastore_active", "url"):
            print(f"  {key}: {res.get(key)}")
        print(f"  description: {short(res.get('description'))}")
        if res.get("datastore_active"):
            safe(f"{package_id} · datastore {res.get('id')}", describe_datastore, session, res["id"])
        url = res.get("url") or ""
        fmt = (res.get("format") or "").strip().upper()
        if fmt == "CSV" or url.lower().split("?")[0].endswith(".csv"):
            safe(f"{package_id} · CSV {res.get('name')}", describe_csv, session, url)
        else:
            print("  (recurso no CSV: no se muestrea)")


# ----------------------------------------------------------------------- GBFS
def feeds_by_language(discovery: dict) -> dict[str, list[dict]]:
    data = discovery.get("data", {})
    if isinstance(data.get("feeds"), list):  # GBFS 3.x: sin idioma
        return {"(sin idioma)": data["feeds"]}
    return {
        lang: value["feeds"]
        for lang, value in data.items()
        if isinstance(value, dict) and isinstance(value.get("feeds"), list)
    }


def inspect_feed(session: requests.Session, name: str, url: str, ids: dict) -> None:
    print(f"\n--- Feed {name}\n  URL: {url}")
    payload = get_json(session, url)
    for key, value in payload.items():
        if key == "data":
            continue
        shown = human_ts(value) if key == "last_updated" else dumps(value)
        print(f"  {key}: {shown}")
    data = payload.get("data", {})
    if not isinstance(data, dict):
        print(f"  data: tipo inesperado {type(data).__name__}")
        return
    print(f"  Claves de data: {list(data.keys())}")
    for key, value in data.items():
        if not isinstance(value, list):
            print(f"  data.{key}: {dumps(value)[:600]}")
            continue
        print(f"  data.{key}: lista con {len(value)} elementos")
        records = [item for item in value if isinstance(item, dict)]
        if not records:
            continue
        counts = Counter(field for item in records for field in item)
        print("    Campos del primer elemento (nombre | tipo | ejemplo):")
        for field, example in records[0].items():
            print(f"      {field:<32} {type(example).__name__:<8} {example!r}")
        optional = {f: n for f, n in counts.items() if n < len(records)}
        if optional:
            print(f"    Campos no presentes en todos los elementos (campo: veces): {optional}")
        print("    Muestra: " + dumps(records[:2]))
        if "station_id" in records[0]:
            ids[name] = {str(item.get("station_id")) for item in records}


def inspect_gbfs(session: requests.Session) -> None:
    section("ECOBICI · GBFS")
    print(f"Descubrimiento: {GBFS_DISCOVERY_URL}")
    discovery = get_json(session, GBFS_DISCOVERY_URL)
    for key in ("version", "last_updated", "ttl"):
        if key in discovery:
            print(f"  {key}: {human_ts(discovery[key]) if key == 'last_updated' else discovery[key]}")
    languages = feeds_by_language(discovery)
    if not languages:
        raise RuntimeError("gbfs.json no contiene feeds con la estructura esperada")
    print(f"Idiomas/secciones en gbfs.json: {list(languages)}")
    for lang, feeds in languages.items():
        print(f"  [{lang}] " + ", ".join(f"{f.get('name')}" for f in feeds))
    chosen = "es" if "es" in languages else "en" if "en" in languages else next(iter(languages))
    urls_by_lang = {lang: {f.get("name"): f.get("url") for f in feeds} for lang, feeds in languages.items()}
    identical = len({dumps(sorted(v.items())) for v in urls_by_lang.values()}) == 1
    print(f"¿Las URLs son idénticas en todos los idiomas? {identical}")
    print(f"Sección utilizada para la inspección: {chosen}")
    ids: dict[str, set] = {}
    for name in GBFS_FEEDS:
        url = urls_by_lang[chosen].get(name)
        if not url:
            print(f"\n--- Feed {name}: NO DISPONIBLE en gbfs.json")
            continue
        safe(f"GBFS · {name}", inspect_feed, session, name, url, ids)
    info = ids.get("station_information")
    status = ids.get("station_status")
    if info is not None and status is not None:
        print("\n--- Relación station_information / station_status")
        print(f"  Estaciones en station_information: {len(info)}")
        print(f"  Estaciones en station_status: {len(status)}")
        print(f"  En ambos: {len(info & status)}")
        print(f"  Solo en status (sin catálogo): {len(status - info)}")
        print(f"  Solo en information (sin estado): {len(info - status)}")


# ----------------------------------------------------------------------- main
def main() -> int:
    session = build_session()
    print("INFORME DE INSPECCIÓN DE FUENTES · PROYECTO 6")
    print(f"Generado (UTC): {datetime.now(timezone.utc).isoformat()}")
    print(f"CKAN: {CKAN_BASE_URL}")
    print(f"GBFS: {GBFS_DISCOVERY_URL}")
    for package_id in PACKAGE_IDS:
        safe(f"CKAN {package_id}", inspect_package, session, package_id)
    safe("GBFS", inspect_gbfs, session)
    section("RESUMEN")
    if FAILURES:
        print(f"Errores durante la inspección: {len(FAILURES)}")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print("Inspección completada sin errores.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
