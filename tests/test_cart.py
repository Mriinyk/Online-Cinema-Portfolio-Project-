from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.tokens import create_access_token
from online_cinema.models.auth import User, UserGroup, UserGroupEnum
from online_cinema.models.movie import (
    Certification,
    Genre,
    Movie,
    PurchasedMovie,
)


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
    is_available: bool = True,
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
        is_available=is_available,
        certification_id=certification.id,
        genres=[genre],
    )
    db_session.add(movie)
    db_session.commit()
    db_session.refresh(movie)
    return movie


def test_cart_lifecycle(
    client: TestClient,
    db_session: Session,
) -> None:
    user, token = _create_user(
        db_session,
        "cart@example.com",
        UserGroupEnum.USER,
    )
    movie = _create_movie(db_session, "Cart Movie")
    headers = _headers(token)

    remove_without_cart = client.delete(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert remove_without_cart.status_code == 404

    empty = client.get("/cart", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["items"] == []

    add = client.post(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert add.status_code == 200
    assert add.json()["items"][0]["title"] == "Cart Movie"
    assert add.json()["total"] == "12.99"

    duplicate = client.post(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert duplicate.status_code == 409

    remove = client.delete(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert remove.status_code == 200
    assert remove.json()["items"] == []

    missing_remove = client.delete(
        f"/cart/items/{movie.id}",
        headers=headers,
    )
    assert missing_remove.status_code == 404

    client.post(f"/cart/items/{movie.id}", headers=headers)
    clear = client.delete("/cart", headers=headers)
    assert clear.status_code == 200
    assert clear.json()["message"] == "Cart cleared"

    cleared = client.get("/cart", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["items"] == []

    missing_movie = client.post(
        "/cart/items/999",
        headers=headers,
    )
    assert missing_movie.status_code == 404

    unavailable = _create_movie(
        db_session,
        "Unavailable Movie",
        is_available=False,
    )
    unavailable_response = client.post(
        f"/cart/items/{unavailable.id}",
        headers=headers,
    )
    assert unavailable_response.status_code == 409

    assert user.id


def test_purchased_movie_and_admin_cart_view(
    client: TestClient,
    db_session: Session,
) -> None:
    user, user_token = _create_user(
        db_session,
        "cart-user@example.com",
        UserGroupEnum.USER,
    )
    admin, admin_token = _create_user(
        db_session,
        "cart-admin@example.com",
        UserGroupEnum.ADMIN,
    )
    cart_movie = _create_movie(db_session, "Available Movie")
    purchased_movie = _create_movie(db_session, "Purchased Movie")
    db_session.add(
        PurchasedMovie(
            user_id=user.id,
            movie_id=purchased_movie.id,
        )
    )
    db_session.commit()

    add = client.post(
        f"/cart/items/{cart_movie.id}",
        headers=_headers(user_token),
    )
    assert add.status_code == 200

    purchased = client.post(
        f"/cart/items/{purchased_movie.id}",
        headers=_headers(user_token),
    )
    assert purchased.status_code == 409

    admin_view = client.get(
        f"/moderator/carts/{user.id}",
        headers=_headers(admin_token),
    )
    assert admin_view.status_code == 200
    assert admin_view.json()["items"][0]["title"] == "Available Movie"

    regular_view = client.get(
        f"/moderator/carts/{user.id}",
        headers=_headers(user_token),
    )
    assert regular_view.status_code == 403

    unknown_user = client.get(
        "/moderator/carts/999",
        headers=_headers(admin_token),
    )
    assert unknown_user.status_code == 404

    no_cart_user, no_cart_token = _create_user(
        db_session,
        "no-cart@example.com",
        UserGroupEnum.USER,
    )
    no_cart_view = client.get(
        f"/moderator/carts/{no_cart_user.id}",
        headers=_headers(admin_token),
    )
    assert no_cart_view.status_code == 200
    assert no_cart_view.json()["items"] == []

    no_cart = client.get(
        "/cart",
        headers=_headers(no_cart_token),
    )
    assert no_cart.status_code == 200
    assert no_cart.json()["items"] == []

    assert admin.id
