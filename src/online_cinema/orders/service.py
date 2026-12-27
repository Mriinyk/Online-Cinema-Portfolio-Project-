from datetime import datetime
from decimal import Decimal

import stripe
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from online_cinema.core.config import Settings
from online_cinema.models.cart import Cart, CartItem
from online_cinema.models.movie import PurchasedMovie
from online_cinema.models.order import Order, OrderItem, OrderStatus
from online_cinema.orders.schemas import (
    OrderCreateResponse,
    OrderItemResponse,
    OrderResponse,
)


class OrderError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class OrderService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def create_order(
        self,
        user_id: int,
        region: str | None,
    ) -> OrderCreateResponse:
        cart = self.session.scalar(
            select(Cart)
            .where(Cart.user_id == user_id)
            .options(selectinload(Cart.items).selectinload(CartItem.movie))
        )
        if cart is None or not cart.items:
            raise OrderError(409, "Cart is empty")

        available_items = []
        excluded_movie_ids = []
        for item in cart.items:
            purchased = self.session.scalar(
                select(PurchasedMovie).where(
                    PurchasedMovie.user_id == user_id,
                    PurchasedMovie.movie_id == item.movie_id,
                )
            )
            is_region_locked = (
                region is not None
                and item.movie.region is not None
                and item.movie.region != region
            )
            if purchased is None and item.movie.is_available and not is_region_locked:
                available_items.append(item)
            else:
                excluded_movie_ids.append(item.movie_id)

        if not available_items:
            raise OrderError(409, "No available movies in the cart")

        movie_ids = [item.movie_id for item in available_items]
        pending_movie_ids = set(
            self.session.scalars(
                select(OrderItem.movie_id)
                .join(Order)
                .where(
                    Order.user_id == user_id,
                    Order.status == OrderStatus.PENDING,
                    OrderItem.movie_id.in_(movie_ids),
                )
            ).all()
        )
        if pending_movie_ids:
            raise OrderError(
                409,
                "One or more movies already have a pending order",
            )

        order = Order(
            user_id=user_id,
            status=OrderStatus.PENDING,
            total_amount=sum(
                (item.movie.price for item in available_items),
                start=Decimal("0"),
            ),
        )
        self.session.add(order)
        self.session.flush()
        for item in available_items:
            self.session.add(
                OrderItem(
                    order_id=order.id,
                    movie_id=item.movie_id,
                    price_at_order=item.movie.price,
                )
            )

        cart.items.clear()
        self.session.commit()
        order = self._get_order(user_id, order.id)
        return OrderCreateResponse(
            order=self._to_response(order),
            excluded_movie_ids=excluded_movie_ids,
        )

    def list_orders(self, user_id: int) -> list[OrderResponse]:
        orders = self.session.scalars(
            select(Order)
            .where(Order.user_id == user_id)
            .options(selectinload(Order.items).selectinload(OrderItem.movie))
            .order_by(Order.created_at.desc())
        )
        return [self._to_response(order) for order in orders]

    def get_order(self, user_id: int, order_id: int) -> OrderResponse:
        return self._to_response(self._get_order(user_id, order_id))

    def cancel_order(self, user_id: int, order_id: int) -> OrderResponse:
        order = self._get_order(user_id, order_id)
        if order.status != OrderStatus.PENDING:
            raise OrderError(
                409,
                "Only pending orders can be canceled",
            )
        if order.stripe_checkout_session_id is not None:
            self._expire_checkout_session(order.stripe_checkout_session_id)
        order.status = OrderStatus.CANCELED
        order.stripe_checkout_session_id = None
        self.session.commit()
        self.session.refresh(order)
        return self._to_response(order)

    def _expire_checkout_session(self, session_id: str) -> None:
        stripe.api_key = self.settings.stripe_secret_key
        try:
            stripe.checkout.Session.expire(session_id)
        except stripe.InvalidRequestError:
            return
        except stripe.StripeError as error:
            raise OrderError(
                502,
                "Payment provider is unavailable",
            ) from error

    def list_all_orders(
        self,
        user_id: int | None,
        status: OrderStatus | None,
        from_date: datetime | None,
        to_date: datetime | None,
    ) -> list[OrderResponse]:
        criteria = []
        if user_id is not None:
            criteria.append(Order.user_id == user_id)
        if status is not None:
            criteria.append(Order.status == status)
        if from_date is not None:
            criteria.append(Order.created_at >= from_date)
        if to_date is not None:
            criteria.append(Order.created_at <= to_date)

        orders = self.session.scalars(
            select(Order)
            .where(*criteria)
            .options(selectinload(Order.items).selectinload(OrderItem.movie))
            .order_by(Order.created_at.desc())
        )
        return [self._to_response(order) for order in orders]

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
            raise OrderError(404, "Order does not exist")
        return order

    def _to_response(self, order: Order) -> OrderResponse:
        return OrderResponse(
            id=order.id,
            user_id=order.user_id,
            created_at=order.created_at,
            status=order.status,
            total_amount=order.total_amount,
            items=[
                OrderItemResponse(
                    id=item.id,
                    movie_id=item.movie_id,
                    title=item.movie.name,
                    price_at_order=item.price_at_order,
                )
                for item in sorted(order.items, key=lambda item: item.id)
            ],
        )
