# Systivora OS

Private internal platform for Systivora Systems. Django modular monolith; backend first.

## Run with Docker (Windows PowerShell)
Start Docker Desktop, then:

    cd backend
    copy .env.example .env
    # edit .env: set DJANGO_SECRET_KEY (long random text) and POSTGRES_PASSWORD
    docker compose up --build -d
    docker compose ps
    docker compose exec api python manage.py createsuperuser

- Health: http://localhost:8000/api/v1/health/ and /api/v1/health/ready/
- Admin: http://localhost:8000/admin/
- API schema (staff only): http://localhost:8000/api/v1/schema/

## Checks
    docker compose exec api pytest -p no:cacheprovider
    docker compose exec api ruff check --no-cache .
    docker compose exec api ruff format --check --no-cache .
    docker compose logs worker beat   # heartbeat runs every 60 seconds

## Stop
    docker compose down
