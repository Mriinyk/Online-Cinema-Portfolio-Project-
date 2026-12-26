from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from online_cinema.core.config import Settings, get_settings

basic_auth = HTTPBasic(auto_error=False)


def require_docs_user(
    credentials: Annotated[
        HTTPBasicCredentials | None,
        Depends(basic_auth),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Require valid HTTP Basic credentials for API documentation."""

    if (
        credentials is None
        or credentials.username != settings.docs_username
        or credentials.password != settings.docs_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid documentation credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


def register_docs_routes(app: FastAPI) -> None:
    """Register protected Swagger, ReDoc, and OpenAPI routes."""

    @app.get("/docs", include_in_schema=False)
    def docs(
        _authorized: Annotated[None, Depends(require_docs_user)],
    ) -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title=f"{app.title} - Swagger UI",
        )

    @app.get("/redoc", include_in_schema=False)
    def redoc(
        _authorized: Annotated[None, Depends(require_docs_user)],
    ) -> HTMLResponse:
        return get_redoc_html(
            openapi_url="/openapi.json",
            title=f"{app.title} - ReDoc",
        )

    @app.get("/openapi.json", include_in_schema=False)
    def openapi(
        _authorized: Annotated[None, Depends(require_docs_user)],
    ) -> JSONResponse:
        return JSONResponse(app.openapi())
