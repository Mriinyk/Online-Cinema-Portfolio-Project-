from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from online_cinema.models.payment import PaymentStatus


class CheckoutResponse(BaseModel):
    checkout_url: str
    session_id: str


class PaymentItemResponse(BaseModel):
    id: int
    order_item_id: int
    price_at_payment: Decimal


class PaymentResponse(BaseModel):
    id: int
    user_id: int
    order_id: int
    created_at: datetime
    status: PaymentStatus
    amount: Decimal
    external_payment_id: str | None
    items: list[PaymentItemResponse]
    recommendation: str | None = None
