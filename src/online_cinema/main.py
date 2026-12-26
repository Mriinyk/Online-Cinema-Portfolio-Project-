import uvicorn
from fastapi import FastAPI

from online_cinema.auth.router import (
    admin_router,
    auth_error_handler,
    auth_router,
)
from online_cinema.auth.service import AuthError
from online_cinema.cart.router import (
    cart_error_handler,
    cart_router,
    moderator_cart_router,
)
from online_cinema.cart.service import CartError
from online_cinema.core.config import get_settings
from online_cinema.core.docs import register_docs_routes
from online_cinema.movies.router import (
    catalog_router,
    moderator_router,
    movie_error_handler,
    movie_router,
)
from online_cinema.movies.service import MovieError
from online_cinema.orders.router import (
    moderator_order_router,
    order_error_handler,
    order_router,
)
from online_cinema.orders.service import OrderError
from online_cinema.payments.router import (
    moderator_payment_router,
    payment_error_handler,
    payment_router,
)
from online_cinema.payments.service import PaymentError


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description="API for the Online Cinema platform",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_exception_handler(AuthError, auth_error_handler)
    app.add_exception_handler(MovieError, movie_error_handler)
    app.add_exception_handler(CartError, cart_error_handler)
    app.add_exception_handler(OrderError, order_error_handler)
    app.add_exception_handler(PaymentError, payment_error_handler)
    app.include_router(auth_router)
    app.include_router(admin_router)
    app.include_router(catalog_router)
    app.include_router(movie_router)
    app.include_router(moderator_router)
    app.include_router(cart_router)
    app.include_router(moderator_cart_router)
    app.include_router(order_router)
    app.include_router(moderator_order_router)
    app.include_router(payment_router)
    app.include_router(moderator_payment_router)
    register_docs_routes(app)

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
