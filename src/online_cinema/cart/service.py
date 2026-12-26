from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from online_cinema.cart.schemas import CartItemResponse, CartResponse
from online_cinema.models.auth import User
from online_cinema.models.cart import Cart, CartItem
from online_cinema.models.movie import Movie, PurchasedMovie


class CartError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class CartService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_cart(self, user_id: int) -> CartResponse:
        cart = self._get_or_create_cart(user_id)
        return self._to_response(cart)

    def add_item(self, user_id: int, movie_id: int) -> CartResponse:
        movie = self.session.scalar(
            select(Movie)
            .where(Movie.id == movie_id)
            .options(selectinload(Movie.genres))
        )
        if movie is None:
            raise CartError(404, "Movie does not exist")
        if not movie.is_available:
            raise CartError(409, "Movie is unavailable")
        purchased = self.session.scalar(
            select(PurchasedMovie).where(
                PurchasedMovie.user_id == user_id,
                PurchasedMovie.movie_id == movie_id,
            )
        )
        if purchased is not None:
            raise CartError(409, "Movie has already been purchased")

        cart = self._get_or_create_cart(user_id)
        existing = self.session.scalar(
            select(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.movie_id == movie_id,
            )
        )
        if existing is not None:
            raise CartError(409, "Movie is already in the cart")

        self.session.add(CartItem(cart_id=cart.id, movie_id=movie_id))
        self.session.commit()
        cart = self._get_cart(cart.id)
        return self._to_response(cart)

    def remove_item(self, user_id: int, movie_id: int) -> CartResponse:
        cart = self._find_cart(user_id)
        if cart is None:
            raise CartError(404, "Cart does not exist")
        item = self.session.scalar(
            select(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.movie_id == movie_id,
            )
        )
        if item is None:
            raise CartError(404, "Cart item does not exist")
        self.session.delete(item)
        self.session.commit()
        cart = self._get_cart(cart.id)
        return self._to_response(cart)

    def clear_cart(self, user_id: int) -> None:
        cart = self._get_or_create_cart(user_id)
        cart.items.clear()
        self.session.commit()

    def get_user_cart(self, user_id: int) -> CartResponse:
        user = self.session.scalar(select(User).where(User.id == user_id))
        if user is None:
            raise CartError(404, "User does not exist")
        cart = self._find_cart(user_id)
        if cart is None:
            return CartResponse(items=[], total=Decimal("0"))
        return self._to_response(cart)

    def _get_or_create_cart(self, user_id: int) -> Cart:
        cart = self._find_cart(user_id)
        if cart is not None:
            return cart
        cart = Cart(user_id=user_id)
        self.session.add(cart)
        self.session.commit()
        self.session.refresh(cart)
        return self._get_cart(cart.id)

    def _find_cart(self, user_id: int) -> Cart | None:
        return self.session.scalar(
            select(Cart)
            .execution_options(populate_existing=True)
            .where(Cart.user_id == user_id)
            .options(
                selectinload(Cart.items)
                .selectinload(CartItem.movie)
                .selectinload(Movie.genres)
            )
        )

    def _get_cart(self, cart_id: int) -> Cart:
        cart = self.session.scalar(
            select(Cart)
            .execution_options(populate_existing=True)
            .where(Cart.id == cart_id)
            .options(
                selectinload(Cart.items)
                .selectinload(CartItem.movie)
                .selectinload(Movie.genres)
            )
        )
        if cart is None:
            raise CartError(404, "Cart does not exist")
        return cart

    def _to_response(self, cart: Cart) -> CartResponse:
        items = [
            CartItemResponse(
                id=item.id,
                movie_id=item.movie_id,
                title=item.movie.name,
                price=item.movie.price,
                year=item.movie.year,
                genres=[genre.name for genre in item.movie.genres],
                added_at=item.added_at,
            )
            for item in sorted(cart.items, key=lambda item: item.added_at)
        ]
        total = sum(
            (item.price for item in items),
            start=Decimal("0"),
        )
        return CartResponse(items=items, total=total)
