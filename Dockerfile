FROM python:3.12-slim AS base

# Impede criação de .pyc e habilita output sem buffer
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app_code

# Instalar dependências de sistema para asyncpg e pgvector
RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc libpq-dev && \
    rm -rf /var/lib/apt/lists/*

# Copiar apenas o pyproject.toml primeiro para cache de dependências
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

# Copiar o restante do código
COPY . .

# Porta padrão do FastAPI
EXPOSE 8000

# CMD padrão — sobrescrito no docker-compose para worker
CMD ["uvicorn", "app.entrypoint.main:app", "--host", "0.0.0.0", "--port", "8000"]
