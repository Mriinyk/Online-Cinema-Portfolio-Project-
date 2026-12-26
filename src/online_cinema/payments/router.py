from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from online_cinema.auth.dependencies import get_current_user, require_roles
from online_cinema.auth.email import EmailService, get_email_service
from online_cinema.core.config import Settings, get_settings
from online_cinema.database import get_db
from online_cinema.models.auth import User, UserGroupEnum
from online_cinema.models.payment import PaymentStatus
from online_cinema.payments.schemas import (
    CheckoutResponse,
    PaymentResponse,
)
from online_cinema.payments.service import PaymentError, PaymentService

payment_router = APIRouter(prefix="/payments", tags=["payments"])
moderator_payment_router = APIRouter(
    prefix="/moderator/payments",
    tags=["moderator"],
)


def get_payment_service(
    session: Annotated[Session, Depends(get_db)],
    email_service: Annotated[EmailService, Depends(get_email_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PaymentService:
    """Build a payment service for a request."""

    return PaymentService(session, email_service, settings)


def payment_error_handler(
    _request: Request,
    error: Exception,
) -> JSONResponse:
    """Convert payment service errors to API responses."""

    if isinstance(error, PaymentError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@payment_router.post(
    "/checkout/{order_id}",
    response_model=CheckoutResponse,
    summary="Create a Stripe Checkout session",
)
def create_checkout(
    order_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
) -> CheckoutResponse:
    """Create a Stripe Checkout session for a pending order."""

    return payment_service.create_checkout(current_user.id, order_id)


@payment_router.post(
    "/webhook",
    response_model=PaymentResponse | None,
    include_in_schema=False,
)
async def webhook(
    request: Request,
    stripe_signature: Annotated[
        str,
        Header(alias="stripe-signature"),
    ],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
) -> PaymentResponse | None:
    """Validate and process a Stripe webhook."""

    return payment_service.handle_webhook(
        await request.body(),
        stripe_signature,
    )


@payment_router.get(
    "/confirm/{session_id}",
    response_model=PaymentResponse,
    summary="Confirm a Stripe Checkout session",
)
def confirm_checkout(
    session_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
) -> PaymentResponse:
    """Confirm a completed Checkout session for the current user."""

    return payment_service.confirm_checkout(
        current_user.id,
        session_id,
    )


@payment_router.get(
    "",
    response_model=list[PaymentResponse],
    summary="List the current user's payments",
)
def list_payments(
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
) -> list[PaymentResponse]:
    """List payment history for the authenticated user."""

    return payment_service.list_payments(current_user.id)


@moderator_payment_router.get(
    "",
    response_model=list[PaymentResponse],
    summary="List all payments",
)
def list_all(
    _admin: Annotated[
        User,
        Depends(require_roles(UserGroupEnum.ADMIN)),
    ],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
    user_id: Annotated[int | None, Query(gt=0)] = None,
    status: PaymentStatus | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> list[PaymentResponse]:
    """List payments with optional user, status, and date filters."""

    return payment_service.list_all(
        user_id=user_id,
        status=status,
        from_date=from_date,
        to_date=to_date,
    )


@moderator_payment_router.post(
    "/{payment_id}/refund",
    response_model=PaymentResponse,
    summary="Refund a successful payment",
)
def refund(
    payment_id: int,
    _admin: Annotated[
        User,
        Depends(require_roles(UserGroupEnum.ADMIN)),
    ],
    payment_service: Annotated[
        PaymentService,
        Depends(get_payment_service),
    ],
) -> PaymentResponse:
    """Refund a successful payment through Stripe."""

    return payment_service.refund(payment_id)
