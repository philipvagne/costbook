FROM python:3.15-slim

WORKDIR /app

# Install dependencies first: Docker reuses this step when only our own code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

# Do not run as root inside the container.
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

# Bring the database schema up to date, then start the API.
# "python -m alembic" (not plain "alembic") puts the current folder, /app, on Python's import
# path, so alembic/env.py can do "from app import models". The plain "alembic" command only
# adds its own install folder, which is why it failed with "No module named 'app'".
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
