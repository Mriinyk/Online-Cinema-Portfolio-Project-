from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from online_cinema.auth.dependencies import get_current_user, require_roles
from online_cinema.auth.schemas import MessageResponse
from online_cinema.cart.schemas import CartResponse
from online_cinema.cart.service import CartError, CartService
from online_cinema.database import get_db
from online_cinema.models.auth import User, UserGroupEnum

cart_router = APIRouter(prefix="/cart", tags=["shopping cart"])
moderator_cart_router = APIRouter(
    prefix="/moderator/carts",
    tags=["moderator"],
)


def get_cart_service(
    session: Annotated[Session, Depends(get_db)],
) -> CartService:
    """Build a shopping cart service for a request."""

    return CartService(session)


def cart_error_handler(_request: Request, error: Exception) -> JSONResponse:
    """Convert shopping cart errors to API responses."""

    if isinstance(error, CartError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@cart_router.get(
    "",
    response_model=CartResponse,
    summary="View the current user's cart",
)
def get_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    cart_service: Annotated[CartService, Depends(get_cart_service)],
) -> CartResponse:
    """Return the authenticated user's cart."""

    return cart_service.get_cart(current_user.id)


@cart_router.post(
    "/items/{movie_id}",
    response_model=CartResponse,
    summary="Add a movie to the cart",
)
def add_item(
    movie_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    cart_service: Annotated[CartService, Depends(get_cart_service)],
) -> CartResponse:
    """Add an available, unpurchased movie to the cart."""

    return cart_service.add_item(current_user.id, movie_id)


@cart_router.delete(
    "/items/{movie_id}",
    response_model=CartResponse,
    summary="Remove a movie from the cart",
)
def remove_item(
    movie_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    cart_service: Annotated[CartService, Depends(get_cart_service)],
) -> CartResponse:
    """Remove one movie from the authenticated user's cart."""

    return cart_service.remove_item(current_user.id, movie_id)


@cart_router.delete(
    "",
    response_model=MessageResponse,
    summary="Clear the cart",
)
def clear_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    cart_service: Annotated[CartService, Depends(get_cart_service)],
) -> MessageResponse:
    """Remove all items from the authenticated user's cart."""

    cart_service.clear_cart(current_user.id)
    return MessageResponse(message="Cart cleared")


@moderator_cart_router.get(
    "/{user_id}",
    response_model=CartResponse,
    summary="View a user's cart",
)
def get_user_cart(
    user_id: int,
    _admin: Annotated[
        User,
        Depends(require_roles(UserGroupEnum.ADMIN)),
    ],
    cart_service: Annotated[CartService, Depends(get_cart_service)],
) -> CartResponse:
    """View a user's cart. Requires the ADMIN group."""

    return cart_service.get_user_cart(user_id)
