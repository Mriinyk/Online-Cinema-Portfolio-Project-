import uvicorn
from fastapi import FastAPI

from online_cinema.core.config import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description="API for the Online Cinema platform",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        """Report whether the application is running."""

        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    """Run the application through the Poetry CLI."""

    uvicorn.run(
        "online_cinema.main:app",
        host="127.0.0.1",
        port=8000,
        reload=get_settings().debug,
    )


