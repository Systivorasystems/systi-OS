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

## B1: identity and authorisation
- Session login: GET `/api/v1/auth/csrf/`, then POST `/api/v1/auth/login/` with the `X-CSRFToken` header.
- Also `/auth/logout/`, `/auth/me/`, `/auth/password-reset/` and `/auth/password-reset/confirm/`.
- Administration: `/api/v1/admin/users/`, `/roles/`, `/audit-logs/`.
- Seven roles are seeded with no permissions. A superuser assigns them in `/admin/`.
- In development, password reset emails appear in `docker compose logs api`.
- Production settings read `EMAIL_URL`, `DEFAULT_FROM_EMAIL` and `FRONTEND_URL`.

## B2: service catalog and company setup
- `/api/v1/company/`, `/services/`, `/capabilities/`, `/technologies/`, `/delivery-templates/`,
  `/packages/`, `/price-rules/`.
- All ten services are seeded as "discovery required" with no prices.
- To add a price: set the service's pricing model (fixed, range or hourly), then add a price rule.
