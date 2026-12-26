from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class CartItemResponse(BaseModel):
    id: int
    movie_id: int
    title: str
    price: Decimal
    year: int
    genres: list[str]
    added_at: datetime


class CartResponse(BaseModel):
    items: list[CartItemResponse]
    total: Decimal
