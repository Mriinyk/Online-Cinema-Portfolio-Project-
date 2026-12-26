from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.tokens import create_access_token
from online_cinema.models.auth import User, UserGroup, UserGroupEnum
from online_cinema.models.cart import Cart, CartItem
from online_cinema.models.movie import (
    Certification,
    Genre,
    Movie,
    PurchasedMovie,
)
from online_cinema.models.order import Order, OrderStatus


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
    price: str = "12.99",
    region: str | None = None,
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
        price=price,
        region=region,
        certification_id=certification.id,
        genres=[genre],
    )
    db_session.add(movie)
    db_session.commit()
    db_session.refresh(movie)
    return movie


def _add_to_cart(
    client: TestClient,
    token: str,
    movie_id: int,
) -> None:
    response = client.post(
        f"/cart/items/{movie_id}",
        headers=_headers(token),
    )
    assert response.status_code == 200


def test_order_lifecycle(
    client: TestClient,
    db_session: Session,
) -> None:
    user, token = _create_user(
        db_session,
        "order@example.com",
        UserGroupEnum.USER,
    )
    movie = _create_movie(db_session, "Order Movie")
    headers = _headers(token)

    _add_to_cart(client, token, movie.id)
    create = client.post("/orders", headers=headers)
    assert create.status_code == 201
    order_id = create.json()["order"]["id"]
    assert create.json()["order"]["status"] == "pending"
    assert create.json()["order"]["total_amount"] == "12.99"
    assert create.json()["excluded_movie_ids"] == []

    _add_to_cart(client, token, movie.id)
    duplicate = client.post("/orders", headers=headers)
    assert duplicate.status_code == 409
    remove = client.delete(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert remove.status_code == 200

    cancel = client.post(
        f"/orders/{order_id}/cancel",
        headers=headers,
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "canceled"

    _add_to_cart(client, token, movie.id)
    paid_order = client.post("/orders", headers=headers)
    assert paid_order.status_code == 201
    paid_order_id = paid_order.json()["order"]["id"]
    db_session.expire_all()
    order = db_session.scalar(select(Order).where(Order.id == paid_order_id))
    assert order is not None
    order.status = OrderStatus.PAID
    db_session.commit()

    paid_cancel = client.post(
        f"/orders/{paid_order_id}/cancel",
        headers=headers,
    )
    assert paid_cancel.status_code == 409

    history = client.get("/orders", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 2

    detail = client.get(f"/orders/{order_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["status"] == "canceled"

    unknown = client.get("/orders/999", headers=headers)
    assert unknown.status_code == 404

    empty = client.post("/orders", headers=headers)
    assert empty.status_code == 409

    assert user.id


def test_order_excludes_purchased_movies(
    client: TestClient,
    db_session: Session,
) -> None:
    user, token = _create_user(
        db_session,
        "order-purchased@example.com",
        UserGroupEnum.USER,
    )
    available = _create_movie(db_session, "Available", "10.00")
    purchased = _create_movie(db_session, "Purchased", "20.00")
    db_session.add(
        PurchasedMovie(
            user_id=user.id,
            movie_id=purchased.id,
        )
    )
    db_session.commit()

    _add_to_cart(client, token, available.id)
    cart = db_session.scalar(select(Cart).where(Cart.user_id == user.id))
    assert cart is not None
    db_session.add(
        CartItem(
            cart_id=cart.id,
            movie_id=purchased.id,
        )
    )
    db_session.commit()
    create = client.post(
        "/orders",
        headers=_headers(token),
    )
    assert create.status_code == 201
    assert create.json()["excluded_movie_ids"] == [purchased.id]
    assert len(create.json()["order"]["items"]) == 1
    assert create.json()["order"]["items"][0]["movie_id"] == available.id
    assert create.json()["order"]["total_amount"] == "10.00"


def test_admin_order_filters(
    client: TestClient,
    db_session: Session,
) -> None:
    user, user_token = _create_user(
        db_session,
        "order-admin-user@example.com",
        UserGroupEnum.USER,
    )
    admin, admin_token = _create_user(
        db_session,
        "order-admin@example.com",
        UserGroupEnum.ADMIN,
    )
    movie = _create_movie(db_session, "Filtered Order")
    _add_to_cart(client, user_token, movie.id)
    create = client.post(
        "/orders",
        headers=_headers(user_token),
    )
    assert create.status_code == 201

    now = datetime.now(UTC)
    admin_view = client.get(
        "/moderator/orders",
        headers=_headers(admin_token),
        params={
            "user_id": user.id,
            "status": "pending",
            "from_date": (now - timedelta(days=1)).isoformat(),
            "to_date": (now + timedelta(days=1)).isoformat(),
        },
    )
    assert admin_view.status_code == 200
    assert len(admin_view.json()) == 1

    regular_view = client.get(
        "/moderator/orders",
        headers=_headers(user_token),
    )
    assert regular_view.status_code == 403

    unknown_user = client.get(
        "/moderator/orders",
        headers=_headers(admin_token),
        params={"user_id": 999},
    )
    assert unknown_user.status_code == 200
    assert unknown_user.json() == []

    assert admin.id


def test_order_excludes_region_locked_movies(
    client: TestClient,
    db_session: Session,
) -> None:
    user, token = _create_user(
        db_session,
        "region-order@example.com",
        UserGroupEnum.USER,
    )
    available = _create_movie(
        db_session,
        "US Movie",
        "10.00",
        region="US",
    )
    locked = _create_movie(
        db_session,
        "EU Movie",
        "20.00",
        region="EU",
    )
    _add_to_cart(client, token, available.id)
    _add_to_cart(client, token, locked.id)

    create = client.post(
        "/orders",
        headers=_headers(token),
        params={"region": "US"},
    )
    assert create.status_code == 201
    assert create.json()["excluded_movie_ids"] == [locked.id]
    assert create.json()["order"]["items"][0]["movie_id"] == available.id

    assert user.id
