FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd -r -u 10001 riepiloghi && mkdir -p /app/data && chown riepiloghi /app/data
USER riepiloghi
ENV RIEPILOGHI_DATA=/app/data
VOLUME /app/data
EXPOSE 8000
# Un solo processo: il blocco dei tentativi di accesso è in memoria.
CMD ["uvicorn", "app.main:app_predefinita", "--factory", "--host", "0.0.0.0", "--port", "8000"]
