from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import stripe
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.tokens import create_access_token
from online_cinema.core.config import Settings
from online_cinema.models.auth import User, UserGroup, UserGroupEnum
from online_cinema.models.movie import (
    Certification,
    Genre,
    Movie,
    PurchasedMovie,
)
from online_cinema.models.order import Order, OrderStatus
from online_cinema.models.payment import Payment, PaymentStatus
from online_cinema.payments.service import PaymentService


def _create_user(
    db_session: Session,
    email: str,
    group_name: UserGroupEnum,
) -> tuple[User, str]:
    group = db_session.scalar(select(UserGroup).where(UserGroup.name == group_name))
    if group is None:
        group = UserGroup(name=group_name)
        db_session.add(group)
        db_session.flush()
    user = User(
        email=email,
        hashed_password="hash",
        is_active=True,
        group_id=group.id,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    token = create_access_token(str(user.id), "test-secret", 15)
    return user, token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_movie(
    db_session: Session,
    name: str,
) -> Movie:
    certification = Certification(name=f"{name} certification")
    genre = Genre(name=f"{name} genre")
    db_session.add_all([certification, genre])
    db_session.flush()
    movie = Movie(
        name=name,
        year=2024,
        time=120,
        imdb=8.5,
        votes=100,
        description=f"{name} description",
        price="12.99",
        certification_id=certification.id,
        genres=[genre],
    )
    db_session.add(movie)
    db_session.commit()
    db_session.refresh(movie)
    return movie


def _create_order(
    client: TestClient,
    db_session: Session,
    email: str,
    movie_name: str,
) -> tuple[User, str, Movie, int]:
    user, token = _create_user(
        db_session,
        email,
        UserGroupEnum.USER,
    )
    movie = _create_movie(db_session, movie_name)
    cart = client.post(
        f"/cart/items/{movie.id}",
        headers=_headers(token),
    )
    assert cart.status_code == 200
    order = client.post("/orders", headers=_headers(token))
    assert order.status_code == 201
    return user, token, movie, order.json()["order"]["id"]


def test_checkout_webhook_history_and_refund(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, movie, order_id = _create_order(
        client,
        db_session,
        "payment@example.com",
        "Payment Movie",
    )
    admin, admin_token = _create_user(
        db_session,
        "payment-admin@example.com",
        UserGroupEnum.ADMIN,
    )
    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert order is not None
    movie_record = db_session.scalar(select(Movie).where(Movie.id == movie.id))
    assert movie_record is not None
    movie_record.price = Decimal("15.00")
    db_session.commit()

    session_create = Mock(
        return_value=SimpleNamespace(
            id="cs_test",
            url="https://checkout.test/session",
        )
    )
    monkeypatch.setattr(stripe.checkout.Session, "create", session_create)

    checkout = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert checkout.status_code == 200
    assert checkout.json()["session_id"] == "cs_test"
    session_create.assert_called_once()
    assert (
        session_create.call_args.kwargs["line_items"][0]["price_data"]["unit_amount"]
        == 1299
    )
    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert order is not None
    assert order.total_amount == Decimal("12.99")

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test",
                "payment_intent": "pi_test",
                "amount_total": 1299,
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": str(user.id),
                },
            },
        },
    }
    construct_event = Mock(return_value=event)
    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        construct_event,
    )
    webhook = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert webhook.status_code == 200
    assert webhook.json()["status"] == "successful"
    payment_id = webhook.json()["id"]

    idempotent = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert idempotent.status_code == 200
    assert idempotent.json()["id"] == payment_id

    retrieve = Mock(
        return_value={
            "id": "cs_test",
            "status": "complete",
            "payment_status": "paid",
            "payment_intent": "pi_test",
            "amount_total": 1299,
            "metadata": {
                "order_id": str(order_id),
                "user_id": str(user.id),
            },
        }
    )
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", retrieve)
    confirm = client.get(
        "/payments/confirm/cs_test",
        headers=_headers(token),
    )
    assert confirm.status_code == 200
    assert confirm.json()["id"] == payment_id
    retrieve.assert_called_once_with("cs_test")

    history = client.get(
        "/payments",
        headers=_headers(token),
    )
    assert history.status_code == 200
    assert history.json()[0]["external_payment_id"] == "pi_test"
    assert history.json()[0]["amount"] == "12.99"
    assert history.json()[0]["items"][0]["price_at_payment"] == "12.99"

    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert order is not None
    assert order.status == OrderStatus.PAID
    assert (
        db_session.scalar(
            select(PurchasedMovie).where(
                PurchasedMovie.user_id == user.id,
                PurchasedMovie.movie_id == movie.id,
            )
        )
        is not None
    )

    admin_view = client.get(
        "/moderator/payments",
        headers=_headers(admin_token),
        params={
            "user_id": user.id,
            "status": "successful",
        },
    )
    assert admin_view.status_code == 200
    assert len(admin_view.json()) == 1

    regular_view = client.get(
        "/moderator/payments",
        headers=_headers(token),
    )
    assert regular_view.status_code == 403

    refund_create = Mock(return_value={"id": "re_test"})
    monkeypatch.setattr(stripe.Refund, "create", refund_create)
    refund = client.post(
        f"/moderator/payments/{payment_id}/refund",
        headers=_headers(admin_token),
    )
    assert refund.status_code == 200
    assert refund.json()["status"] == "refunded"
    refund_create.assert_called_once_with(payment_intent="pi_test")
    db_session.expire_all()
    refunded_order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert refunded_order is not None
    assert refunded_order.status == OrderStatus.CANCELED
    assert (
        db_session.scalar(
            select(PurchasedMovie).where(
                PurchasedMovie.user_id == user.id,
                PurchasedMovie.movie_id == movie.id,
            )
        )
        is None
    )

    refund_again = client.post(
        f"/moderator/payments/{payment_id}/refund",
        headers=_headers(admin_token),
    )
    assert refund_again.status_code == 409

    paid_checkout = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert paid_checkout.status_code == 409

    assert admin.id


def test_expired_checkout_and_invalid_webhook(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, movie, order_id = _create_order(
        client,
        db_session,
        "expired-payment@example.com",
        "Expired Payment",
    )
    db_session.expire_all()
    movie_record = db_session.scalar(select(Movie).where(Movie.id == movie.id))
    assert movie_record is not None
    movie_record.is_available = False
    db_session.commit()

    unavailable = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert unavailable.status_code == 409

    movie_record.is_available = True
    db_session.commit()
    expired_event = {
        "type": "checkout.session.expired",
        "data": {
            "object": {
                "id": "cs_expired",
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": str(user.id),
                },
            },
        },
    }
    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        Mock(return_value=expired_event),
    )
    expired = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert expired.status_code == 200
    assert expired.json()["status"] == "canceled"

    failed_event = {
        "type": "checkout.session.async_payment_failed",
        "data": {
            "object": {
                "id": "cs_failed",
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": str(user.id),
                },
            },
        },
    }
    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        Mock(return_value=failed_event),
    )
    failed = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "canceled"
    assert failed.json()["recommendation"] == "Try a different payment method"

    def invalid_event(*_args: object) -> None:
        raise stripe.SignatureVerificationError("invalid", "sig")

    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        invalid_event,
    )
    invalid = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert invalid.status_code == 400

    missing = client.post(
        "/payments/checkout/999",
        headers=_headers(token),
    )
    assert missing.status_code == 404

    db_session.expire_all()
    payment = db_session.scalar(
        select(Payment).where(Payment.external_payment_id == "cs_expired")
    )
    assert payment is not None
    assert payment.status == PaymentStatus.CANCELED


def test_payment_error_paths(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, _, order_id = _create_order(
        client,
        db_session,
        "payment-errors@example.com",
        "Payment Errors",
    )

    def stripe_error(*_args: object, **_kwargs: object) -> None:
        raise stripe.StripeError("provider unavailable")

    monkeypatch.setattr(stripe.checkout.Session, "create", stripe_error)
    checkout_error = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert checkout_error.status_code == 502

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        Mock(return_value={"status": "open"}),
    )
    incomplete = client.get(
        "/payments/confirm/cs_open",
        headers=_headers(token),
    )
    assert incomplete.status_code == 409

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        Mock(
            return_value={
                "status": "complete",
                "payment_status": "unpaid",
            }
        ),
    )
    unpaid = client.get(
        "/payments/confirm/cs_unpaid",
        headers=_headers(token),
    )
    assert unpaid.status_code == 409

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        Mock(
            return_value={
                "status": "complete",
                "payment_status": "paid",
                "metadata": {},
            }
        ),
    )
    invalid_metadata = client.get(
        "/payments/confirm/cs_invalid",
        headers=_headers(token),
    )
    assert invalid_metadata.status_code == 400

    mismatch_event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_mismatch",
                "payment_intent": "pi_mismatch",
                "amount_total": 1000,
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": str(user.id),
                },
            },
        },
    }
    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        Mock(return_value=mismatch_event),
    )
    mismatch = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert mismatch.status_code == 409

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        Mock(
            return_value={
                "status": "complete",
                "payment_status": "paid",
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": "999",
                },
            }
        ),
    )
    wrong_user = client.get(
        "/payments/confirm/cs_wrong_user",
        headers=_headers(token),
    )
    assert wrong_user.status_code == 403

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        stripe_error,
    )
    provider_error = client.get(
        "/payments/confirm/cs_error",
        headers=_headers(token),
    )
    assert provider_error.status_code == 502

    unknown_refund = client.post(
        "/moderator/payments/999/refund",
        headers=_headers(token),
    )
    assert unknown_refund.status_code == 403

    admin, admin_token = _create_user(
        db_session,
        "payment-error-admin@example.com",
        UserGroupEnum.ADMIN,
    )
    unknown_refund_admin = client.post(
        "/moderator/payments/999/refund",
        headers=_headers(admin_token),
    )
    assert unknown_refund_admin.status_code == 404

    missing_external = Payment(
        user_id=user.id,
        order_id=order_id,
        status=PaymentStatus.SUCCESSFUL,
        amount=Decimal("12.99"),
        external_payment_id=None,
    )
    db_session.add(missing_external)
    db_session.commit()
    db_session.refresh(missing_external)
    missing_external_response = client.post(
        f"/moderator/payments/{missing_external.id}/refund",
        headers=_headers(admin_token),
    )
    assert missing_external_response.status_code == 409

    provider_payment = Payment(
        user_id=user.id,
        order_id=order_id,
        status=PaymentStatus.SUCCESSFUL,
        amount=Decimal("12.99"),
        external_payment_id="pi_provider_error",
    )
    db_session.add(provider_payment)
    db_session.commit()
    db_session.refresh(provider_payment)
    monkeypatch.setattr(stripe.Refund, "create", stripe_error)
    provider_refund = client.post(
        f"/moderator/payments/{provider_payment.id}/refund",
        headers=_headers(admin_token),
    )
    assert provider_refund.status_code == 502

    assert user.id and admin.id


def test_cancel_expires_checkout_and_recheckout_expires_previous(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, _, order_id = _create_order(
        client,
        db_session,
        "checkout-lifecycle@example.com",
        "Checkout Lifecycle",
    )
    session_create = Mock(
        side_effect=[
            SimpleNamespace(
                id="cs_old",
                url="https://checkout.test/old",
            ),
            SimpleNamespace(
                id="cs_new",
                url="https://checkout.test/new",
            ),
        ]
    )
    session_expire = Mock()
    monkeypatch.setattr(stripe.checkout.Session, "create", session_create)
    monkeypatch.setattr(stripe.checkout.Session, "expire", session_expire)

    first = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    second = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["session_id"] == "cs_new"
    session_expire.assert_called_once_with("cs_old")

    cancel = client.post(
        f"/orders/{order_id}/cancel",
        headers=_headers(token),
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "canceled"
    assert session_expire.call_args_list[-1].args == ("cs_new",)

    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert order is not None
    assert order.stripe_checkout_session_id is None
    assert user.id


def test_late_payment_after_cancel_is_refunded(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token, movie, order_id = _create_order(
        client,
        db_session,
        "late-payment@example.com",
        "Late Payment",
    )
    monkeypatch.setattr(
        stripe.checkout.Session,
        "create",
        Mock(
            return_value=SimpleNamespace(
                id="cs_late",
                url="https://checkout.test/late",
            )
        ),
    )
    monkeypatch.setattr(
        stripe.checkout.Session,
        "expire",
        Mock(),
    )
    checkout = client.post(
        f"/payments/checkout/{order_id}",
        headers=_headers(token),
    )
    assert checkout.status_code == 200
    cancel = client.post(
        f"/orders/{order_id}/cancel",
        headers=_headers(token),
    )
    assert cancel.status_code == 200

    refund_create = Mock(return_value={"id": "re_late"})
    monkeypatch.setattr(stripe.Refund, "create", refund_create)
    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_late",
                "payment_intent": "pi_late",
                "amount_total": 1299,
                "metadata": {
                    "order_id": str(order_id),
                    "user_id": str(user.id),
                },
            },
        },
    }
    monkeypatch.setattr(
        stripe.Webhook,
        "construct_event",
        Mock(return_value=event),
    )
    webhook = client.post(
        "/payments/webhook",
        content=b"{}",
        headers={"stripe-signature": "sig"},
    )
    assert webhook.status_code == 200
    assert webhook.json()["status"] == "refunded"
    refund_create.assert_called_once_with(payment_intent="pi_late")

    db_session.expire_all()
    assert (
        db_session.scalar(
            select(PurchasedMovie).where(
                PurchasedMovie.user_id == user.id,
                PurchasedMovie.movie_id == movie.id,
            )
        )
        is None
    )


def test_duplicate_external_payment_returns_existing(
    client: TestClient,
    db_session: Session,
) -> None:
    user, _, _, order_id = _create_order(
        client,
        db_session,
        "duplicate-payment@example.com",
        "Duplicate Payment",
    )
    order = db_session.scalar(select(Order).where(Order.id == order_id))
    assert order is not None
    existing = Payment(
        user_id=user.id,
        order_id=order.id,
        status=PaymentStatus.SUCCESSFUL,
        amount=Decimal("12.99"),
        external_payment_id="pi_duplicate",
    )
    db_session.add(existing)
    db_session.commit()

    service = PaymentService(
        db_session,
        Mock(),
        Settings(secret_key="test-secret"),
    )
    result = service._record_payment(
        order,
        "pi_duplicate",
        PaymentStatus.SUCCESSFUL,
        Decimal("12.99"),
        mark_paid=True,
    )

    assert result.id == existing.id
