FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY dashboard/requirements-dashboard.txt /app/requirements-dashboard.txt
RUN pip install --no-cache-dir -r requirements-dashboard.txt

COPY dashboard/ /app/

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
