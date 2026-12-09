FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=100

COPY dashboard/requirements-dashboard.txt /app/requirements-dashboard.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements-dashboard.txt

COPY dashboard/ /app/

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
