from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from online_cinema.models.order import OrderStatus


class OrderItemResponse(BaseModel):
    id: int
    movie_id: int
    title: str
    price_at_order: Decimal


class OrderResponse(BaseModel):
    id: int
    user_id: int
    created_at: datetime
    status: OrderStatus
    total_amount: Decimal | None
    items: list[OrderItemResponse]


class OrderCreateResponse(BaseModel):
    order: OrderResponse
    excluded_movie_ids: list[int]
