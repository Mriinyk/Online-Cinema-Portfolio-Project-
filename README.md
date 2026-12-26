# Online Cinema Portfolio Project

FastAPI-based online cinema platform following the provided domain
specification. The project uses Poetry for dependency and virtual-environment
management.

## Requirements

- Python 3.12
- Poetry 2.x
- PostgreSQL 16+
- Redis 7+

## Setup

```powershell
poetry env use C:\Users\<user>\AppData\Local\Programs\Python\Python312\python.exe
poetry install
Copy-Item .env.example .env
```

Update `.env` with local secrets and connection URLs before running the app.

## Run

```powershell
poetry run online-cinema
```

The application is available at `http://127.0.0.1:8000`. Interactive API
documentation is available at `/docs`, with ReDoc at `/redoc`.

## Quality checks

```powershell
poetry run pytest
poetry run ruff check .
poetry run mypy
```

## Dependency export

`requirements.txt` is generated from the Poetry lock file:

```powershell
poetry export --without-hashes --format requirements.txt --output requirements.txt
```
