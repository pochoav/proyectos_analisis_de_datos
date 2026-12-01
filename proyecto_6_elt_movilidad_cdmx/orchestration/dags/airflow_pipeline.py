import subprocess
from datetime import datetime, timedelta, timezone

from airflow.sdk import dag, task

DBT_ARGS = [
    "--project-dir", "/opt/airflow/dbt_project",
    "--profiles-dir", "/opt/airflow/.dbt",
]


def run_command(cmd: list[str]) -> None:
    """Ejecuta un comando y falla la tarea si el código de salida != 0."""
    print(f"Ejecutando: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, check=True)


@dag(
    dag_id="cdmx_mobility_elt_pipeline",
    description="ELT movilidad CDMX: extracción -> dbt run -> dbt test",
    schedule=None,
    catchup=False,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    max_active_runs=1,
    tags=["cdmx-mobility", "elt", "bigquery", "dbt"],
)
def cdmx_mobility_elt_pipeline():
    @task(retries=3, retry_delay=timedelta(minutes=2))
    def extract_to_warehouse():
        run_command(["python", "/opt/airflow/scripts/extract_to_warehouse.py"])

    @task(retries=0)
    def dbt_run():
        run_command(["dbt", "run", *DBT_ARGS])

    @task(retries=0)
    def dbt_test():
        run_command(["dbt", "test", *DBT_ARGS])

    extract_to_warehouse() >> dbt_run() >> dbt_test()


cdmx_mobility_elt_pipeline()
