from datetime import datetime
from decimal import Decimal
from typing import Any, cast

import stripe
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from online_cinema.auth.email import EmailService
from online_cinema.core.config import Settings
from online_cinema.models.movie import PurchasedMovie
from online_cinema.models.order import Order, OrderItem, OrderStatus
from online_cinema.models.payment import (
    Payment,
    PaymentItem,
    PaymentStatus,
)
from online_cinema.payments.schemas import (
    CheckoutResponse,
    PaymentItemResponse,
    PaymentResponse,
)


class PaymentError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class PaymentService:
    def __init__(
        self,
        session: Session,
        email_service: EmailService,
        settings: Settings,
    ) -> None:
        self.session = session
        self.email_service = email_service
        self.settings = settings

    def create_checkout(
        self,
        user_id: int,
        order_id: int,
    ) -> CheckoutResponse:
        order = self._get_order(user_id, order_id)
        if order.status != OrderStatus.PENDING:
            raise PaymentError(409, "Only pending orders can be paid")
        unavailable = [
            item.movie_id for item in order.items if not item.movie.is_available
        ]
        if unavailable:
            raise PaymentError(409, "One or more movies are unavailable")

        current_total = sum(
            (item.movie.price for item in order.items),
            start=Decimal("0"),
        )
        if order.total_amount != current_total:
            order.total_amount = current_total
            self.session.commit()

        stripe.api_key = self.settings.stripe_secret_key
        try:
            session = stripe.checkout.Session.create(
                mode="payment",
                line_items=[
                    {
                        "price_data": {
                            "currency": "usd",
                            "unit_amount": int(item.movie.price * 100),
                            "product_data": {
                                "name": item.movie.name,
                            },
                        },
                        "quantity": 1,
                    }
                    for item in order.items
                ],
                success_url=(
                    f"{self.settings.frontend_url}/payment/success"
                    "?session_id={CHECKOUT_SESSION_ID}"
                ),
                cancel_url=f"{self.settings.frontend_url}/payment/cancel",
                metadata={
                    "order_id": str(order.id),
                    "user_id": str(order.user_id),
                },
            )
        except stripe.StripeError as error:
            raise PaymentError(
                502,
                "Payment provider is unavailable",
            ) from error

        return CheckoutResponse(
            checkout_url=cast(str, session.url),
            session_id=session.id,
        )

    def confirm_checkout(
        self,
        user_id: int,
        session_id: str,
    ) -> PaymentResponse:
        """Confirm a completed Stripe Checkout session."""

        stripe.api_key = self.settings.stripe_secret_key
        try:
            session = cast(
                dict[str, Any],
                stripe.checkout.Session.retrieve(session_id),
            )
        except stripe.StripeError as error:
            raise PaymentError(
                502,
                "Payment provider is unavailable",
            ) from error

        if session.get("status") != "complete":
            raise PaymentError(409, "Checkout session is not completed")
        if session.get("payment_status") != "paid":
            raise PaymentError(409, "Payment has not been completed")

        order_id, session_user_id = self._metadata(session)
        if session_user_id != user_id:
            raise PaymentError(403, "Checkout session belongs to another user")
        self._get_order(user_id, order_id)
        return self._complete_payment(session)

    def handle_webhook(
        self,
        payload: bytes,
        signature: str,
    ) -> PaymentResponse | None:
        stripe.api_key = self.settings.stripe_secret_key
        try:
            event = cast(
                dict[str, Any],
                stripe.Webhook.construct_event(  # type: ignore[no-untyped-call]
                    payload,
                    signature,
                    self.settings.stripe_webhook_secret,
                ),
            )
        except (stripe.SignatureVerificationError, ValueError) as error:
            raise PaymentError(400, "Invalid Stripe webhook") from error

        event_type = event.get("type")
        data = event.get("data")
        if not isinstance(data, dict):
            return None
        session = data.get("object")
        if not isinstance(session, dict):
            return None

        if event_type in {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
        }:
            return self._complete_payment(session)
        if event_type == "checkout.session.expired":
            return self._cancel_payment(session)
        if event_type == "checkout.session.async_payment_failed":
            return self._cancel_payment(
                session,
                recommendation="Try a different payment method",
            )
        return None

    def list_payments(self, user_id: int) -> list[PaymentResponse]:
        payments = self.session.scalars(
            select(Payment)
            .where(Payment.user_id == user_id)
            .options(selectinload(Payment.items))
            .order_by(Payment.created_at.desc())
        )
        return [self._to_response(payment) for payment in payments]

    def list_all(
        self,
        user_id: int | None,
        status: PaymentStatus | None,
        from_date: datetime | None,
        to_date: datetime | None,
    ) -> list[PaymentResponse]:
        criteria = []
        if user_id is not None:
            criteria.append(Payment.user_id == user_id)
        if status is not None:
            criteria.append(Payment.status == status)
        if from_date is not None:
            criteria.append(Payment.created_at >= from_date)
        if to_date is not None:
            criteria.append(Payment.created_at <= to_date)
        payments = self.session.scalars(
            select(Payment)
            .where(*criteria)
            .options(selectinload(Payment.items))
            .order_by(Payment.created_at.desc())
        )
        return [self._to_response(payment) for payment in payments]

    def refund(self, payment_id: int) -> PaymentResponse:
        payment = self.session.scalar(
            select(Payment)
            .where(Payment.id == payment_id)
            .options(selectinload(Payment.items))
        )
        if payment is None:
            raise PaymentError(404, "Payment does not exist")
        if payment.status != PaymentStatus.SUCCESSFUL:
            raise PaymentError(409, "Only successful payments can be refunded")
        if payment.external_payment_id is None:
            raise PaymentError(409, "Payment has no external reference")

        stripe.api_key = self.settings.stripe_secret_key
        try:
            stripe.Refund.create(payment_intent=payment.external_payment_id)
        except stripe.StripeError as error:
            raise PaymentError(
                502,
                "Payment provider is unavailable",
            ) from error

        payment.status = PaymentStatus.REFUNDED
        self.session.commit()
        self.session.refresh(payment)
        return self._to_response(payment)

    def _complete_payment(
        self,
        session: dict[str, Any],
    ) -> PaymentResponse:
        external_id = cast(
            str,
            session.get("payment_intent") or session.get("id"),
        )
        existing = self.session.scalar(
            select(Payment).where(Payment.external_payment_id == external_id)
        )
        if existing is not None:
            return self._to_response(existing)

        order_id, user_id = self._metadata(session)
        order = self._get_order(user_id, order_id)
        if order.status != OrderStatus.PENDING:
            raise PaymentError(409, "Order is not pending")

        payment = Payment(
            user_id=user_id,
            order_id=order.id,
            status=PaymentStatus.SUCCESSFUL,
            amount=order.total_amount or Decimal("0"),
            external_payment_id=external_id,
        )
        self.session.add(payment)
        self.session.flush()
        for order_item in order.items:
            self.session.add(
                PaymentItem(
                    payment_id=payment.id,
                    order_item_id=order_item.id,
                    price_at_payment=order_item.movie.price,
                )
            )
            purchased = self.session.scalar(
                select(PurchasedMovie).where(
                    PurchasedMovie.user_id == user_id,
                    PurchasedMovie.movie_id == order_item.movie_id,
                )
            )
            if purchased is None:
                self.session.add(
                    PurchasedMovie(
                        user_id=user_id,
                        movie_id=order_item.movie_id,
                    )
                )

        order.status = OrderStatus.PAID
        self.session.commit()
        self.session.refresh(payment)
        self.email_service.send(
            self._get_user_email(user_id),
            "Payment confirmed",
            f"Your payment for order #{order.id} was successful.",
        )
        return self._to_response(self._get_payment(payment.id))

    def _cancel_payment(
        self,
        session: dict[str, Any],
        recommendation: str | None = None,
    ) -> PaymentResponse:
        external_id = cast(str, session.get("id"))
        existing = self.session.scalar(
            select(Payment).where(Payment.external_payment_id == external_id)
        )
        if existing is not None:
            return self._to_response(existing)

        order_id, user_id = self._metadata(session)
        order = self._get_order(user_id, order_id)
        payment = Payment(
            user_id=user_id,
            order_id=order.id,
            status=PaymentStatus.CANCELED,
            amount=order.total_amount or Decimal("0"),
            external_payment_id=external_id,
        )
        self.session.add(payment)
        self.session.flush()
        for order_item in order.items:
            self.session.add(
                PaymentItem(
                    payment_id=payment.id,
                    order_item_id=order_item.id,
                    price_at_payment=order_item.movie.price,
                )
            )
        self.session.commit()
        self.session.refresh(payment)
        response = self._to_response(self._get_payment(payment.id))
        return response.model_copy(update={"recommendation": recommendation})

    def _metadata(self, session: dict[str, Any]) -> tuple[int, int]:
        metadata = session.get("metadata")
        if not isinstance(metadata, dict):
            raise PaymentError(400, "Invalid Stripe metadata")
        try:
            return int(metadata["order_id"]), int(metadata["user_id"])
        except (KeyError, TypeError, ValueError) as error:
            raise PaymentError(400, "Invalid Stripe metadata") from error

    def _get_order(self, user_id: int, order_id: int) -> Order:
        order = self.session.scalar(
            select(Order)
            .where(
                Order.id == order_id,
                Order.user_id == user_id,
            )
            .options(selectinload(Order.items).selectinload(OrderItem.movie))
        )
        if order is None:
            raise PaymentError(404, "Order does not exist")
        return order

    def _get_payment(self, payment_id: int) -> Payment:
        payment = self.session.scalar(
            select(Payment)
            .where(Payment.id == payment_id)
            .options(selectinload(Payment.items))
        )
        if payment is None:
            raise PaymentError(404, "Payment does not exist")
        return payment

    def _get_user_email(self, user_id: int) -> str:
        from online_cinema.models.auth import User

        user = self.session.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise PaymentError(404, "User does not exist")
        return user.email

    def _to_response(self, payment: Payment) -> PaymentResponse:
        return PaymentResponse(
            id=payment.id,
            user_id=payment.user_id,
            order_id=payment.order_id,
            created_at=payment.created_at,
            status=payment.status,
            amount=payment.amount,
            external_payment_id=payment.external_payment_id,
            items=[
                PaymentItemResponse(
                    id=item.id,
                    order_item_id=item.order_item_id,
                    price_at_payment=item.price_at_payment,
                )
                for item in sorted(payment.items, key=lambda item: item.id)
            ],
        )
