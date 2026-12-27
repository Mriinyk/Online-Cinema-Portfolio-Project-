from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from online_cinema.auth.dependencies import get_current_user, require_roles
from online_cinema.core.config import Settings, get_settings
from online_cinema.database import get_db
from online_cinema.models.auth import User, UserGroupEnum
from online_cinema.models.order import OrderStatus
from online_cinema.orders.schemas import (
    OrderCreateResponse,
    OrderResponse,
)
from online_cinema.orders.service import OrderError, OrderService

order_router = APIRouter(prefix="/orders", tags=["orders"])
moderator_order_router = APIRouter(
    prefix="/moderator/orders",
    tags=["moderator"],
)


def get_order_service(
    session: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrderService:
    """Build an order service for a request."""

    return OrderService(session, settings)


def order_error_handler(_request: Request, error: Exception) -> JSONResponse:
    """Convert order service errors to API responses."""

    if isinstance(error, OrderError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@order_router.post(
    "",
    response_model=OrderCreateResponse,
    status_code=201,
    summary="Create an order from the cart",
)
def create_order(
    current_user: Annotated[User, Depends(get_current_user)],
    order_service: Annotated[OrderService, Depends(get_order_service)],
    region: Annotated[str | None, Query(max_length=100)] = None,
) -> OrderCreateResponse:
    """Create a pending order using current movie prices."""

    return order_service.create_order(current_user.id, region)


@order_router.get(
    "",
    response_model=list[OrderResponse],
    summary="List the current user's orders",
)
def list_orders(
    current_user: Annotated[User, Depends(get_current_user)],
    order_service: Annotated[OrderService, Depends(get_order_service)],
) -> list[OrderResponse]:
    """List the authenticated user's order history."""

    return order_service.list_orders(current_user.id)


@order_router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get an order",
)
def get_order(
    order_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    order_service: Annotated[OrderService, Depends(get_order_service)],
) -> OrderResponse:
    """Get one order owned by the authenticated user."""

    return order_service.get_order(current_user.id, order_id)


@order_router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel a pending order",
)
def cancel_order(
    order_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    order_service: Annotated[OrderService, Depends(get_order_service)],
) -> OrderResponse:
    """Cancel a pending order. Paid orders cannot be canceled here."""

    return order_service.cancel_order(current_user.id, order_id)


@moderator_order_router.get(
    "",
    response_model=list[OrderResponse],
    summary="List all orders",
)
def list_all_orders(
    _admin: Annotated[
        User,
        Depends(require_roles(UserGroupEnum.ADMIN)),
    ],
    order_service: Annotated[
        OrderService,
        Depends(get_order_service),
    ],
    user_id: Annotated[int | None, Query(gt=0)] = None,
    status: OrderStatus | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> list[OrderResponse]:
    """List all orders with optional user, status, and date filters."""

    return order_service.list_all_orders(
        user_id=user_id,
        status=status,
        from_date=from_date,
        to_date=to_date,
    )
