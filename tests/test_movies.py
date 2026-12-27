from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from online_cinema.auth.tokens import create_access_token
from online_cinema.models.auth import User, UserGroup, UserGroupEnum
from online_cinema.models.cart import Cart, CartItem
from online_cinema.models.movie import (
    Certification,
    Director,
    Genre,
    Movie,
    Notification,
    PurchasedMovie,
    Star,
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


def _create_catalog(
    client: TestClient,
    moderator_token: str,
) -> tuple[int, int, int, int]:
    headers = _headers(moderator_token)
    certification = client.post(
        "/moderator/certifications",
        headers=headers,
        json={"name": "PG-13"},
    )
    genre = client.post(
        "/moderator/genres",
        headers=headers,
        json={"name": "Action"},
    )
    star = client.post(
        "/moderator/stars",
        headers=headers,
        json={"name": "Actor One"},
    )
    director = client.post(
        "/moderator/directors",
        headers=headers,
        json={"name": "Director One"},
    )
    assert certification.status_code == 201
    assert genre.status_code == 201
    assert star.status_code == 201
    assert director.status_code == 201
    return (
        certification.json()["id"],
        genre.json()["id"],
        star.json()["id"],
        director.json()["id"],
    )


def _create_movie(
    client: TestClient,
    moderator_token: str,
    certification_id: int,
    genre_id: int,
    star_id: int,
    director_id: int,
    name: str = "Test Movie",
) -> dict[str, object]:
    response = client.post(
        "/moderator/movies",
        headers=_headers(moderator_token),
        json={
            "name": name,
            "year": 2024,
            "time": 120,
            "imdb": 8.5,
            "votes": 1000,
            "meta_score": 80,
            "gross": 5000000,
            "description": "A test movie description",
            "price": "12.99",
            "certification_id": certification_id,
            "genre_ids": [genre_id],
            "star_ids": [star_id],
            "director_ids": [director_id],
        },
    )
    assert response.status_code == 201
    return response.json()


def test_movie_catalog_and_moderator_crud(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    assert moderator.id
    certification_id, genre_id, star_id, director_id = _create_catalog(
        client,
        moderator_token,
    )
    movie = _create_movie(
        client,
        moderator_token,
        certification_id,
        genre_id,
        star_id,
        director_id,
    )

    catalog = client.get(
        "/movies",
        params={
            "search": "test movie",
            "year": 2024,
            "imdb_min": 8,
            "genre_id": genre_id,
            "star_id": star_id,
            "director_id": director_id,
            "certification_id": certification_id,
            "sort_by": "imdb",
            "sort_order": "desc",
        },
    )
    assert catalog.status_code == 200
    assert catalog.json()["total"] == 1
    assert catalog.json()["items"][0]["id"] == movie["id"]

    detail = client.get(f"/movies/{movie['id']}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Test Movie"

    genres = client.get("/genres")
    assert genres.status_code == 200
    assert genres.json()[0]["movie_count"] == 1

    update = client.patch(
        f"/moderator/movies/{movie['id']}",
        headers=_headers(moderator_token),
        json={
            "name": "Updated Movie",
            "certification_id": certification_id,
            "genre_ids": [genre_id],
            "star_ids": [star_id],
            "director_ids": [director_id],
        },
    )
    assert update.status_code == 200
    assert update.json()["name"] == "Updated Movie"

    _create_movie(
        client,
        moderator_token,
        certification_id,
        genre_id,
        star_id,
        director_id,
        name="Second Movie",
    )
    duplicate_update = client.patch(
        f"/moderator/movies/{movie['id']}",
        headers=_headers(moderator_token),
        json={"name": "Second Movie"},
    )
    assert duplicate_update.status_code == 409

    stars = client.get("/stars")
    directors = client.get("/directors")
    certifications = client.get("/certifications")
    assert stars.status_code == 200
    assert directors.status_code == 200
    assert certifications.status_code == 200

    genre_update = client.patch(
        f"/moderator/genres/{genre_id}",
        headers=_headers(moderator_token),
        json={"name": "Action Updated"},
    )
    assert genre_update.status_code == 200
    genre_delete = client.delete(
        f"/moderator/genres/{genre_id}",
        headers=_headers(moderator_token),
    )
    assert genre_delete.status_code == 200

    certification = client.post(
        "/moderator/certifications",
        headers=_headers(moderator_token),
        json={"name": "R"},
    )
    assert certification.status_code == 201
    certification_id = certification.json()["id"]
    certification_update = client.patch(
        f"/moderator/certifications/{certification_id}",
        headers=_headers(moderator_token),
        json={"name": "R+"},
    )
    assert certification_update.status_code == 200
    certification_delete = client.delete(
        f"/moderator/certifications/{certification_id}",
        headers=_headers(moderator_token),
    )
    assert certification_delete.status_code == 200

    delete = client.delete(
        f"/moderator/movies/{movie['id']}",
        headers=_headers(moderator_token),
    )
    assert delete.status_code == 200


def test_movie_user_interactions_and_notifications(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    user, user_token = _create_user(
        db_session,
        "user@example.com",
        UserGroupEnum.USER,
    )
    reply_user, reply_token = _create_user(
        db_session,
        "reply@example.com",
        UserGroupEnum.USER,
    )
    assert moderator.id and user.id and reply_user.id
    catalog_ids = _create_catalog(client, moderator_token)
    movie = _create_movie(
        client,
        moderator_token,
        *catalog_ids,
    )
    movie_id = int(movie["id"])
    user_headers = _headers(user_token)
    reply_headers = _headers(reply_token)

    favorite = client.post(
        f"/movies/{movie_id}/favorite",
        headers=user_headers,
    )
    assert favorite.status_code == 200
    favorite_again = client.post(
        f"/movies/{movie_id}/favorite",
        headers=user_headers,
    )
    assert favorite_again.status_code == 200
    favorites = client.get(
        "/movies/favorites",
        headers=user_headers,
        params={
            "search": "Test Movie",
            "year": 2024,
            "imdb_min": 8,
            "imdb_max": 9,
            "genre_id": catalog_ids[1],
            "star_id": catalog_ids[2],
            "director_id": catalog_ids[3],
            "certification_id": catalog_ids[0],
            "sort_by": "imdb",
            "sort_order": "desc",
            "page": 1,
            "per_page": 1,
        },
    )
    assert favorites.status_code == 200
    assert favorites.json()["total"] == 1
    assert favorites.json()["items"][0]["id"] == movie_id

    filtered_out = client.get(
        "/movies/favorites",
        headers=user_headers,
        params={"search": "not a favorite"},
    )
    assert filtered_out.status_code == 200
    assert filtered_out.json()["total"] == 0

    rating = client.post(
        f"/movies/{movie_id}/rating",
        headers=user_headers,
        json={"rating": 9},
    )
    assert rating.status_code == 200
    rating_again = client.post(
        f"/movies/{movie_id}/rating",
        headers=user_headers,
        json={"rating": 8},
    )
    assert rating_again.status_code == 200
    reaction = client.post(
        f"/movies/{movie_id}/reaction",
        headers=user_headers,
        json={"reaction": "like"},
    )
    assert reaction.status_code == 200
    reaction_again = client.post(
        f"/movies/{movie_id}/reaction",
        headers=user_headers,
        json={"reaction": "dislike"},
    )
    assert reaction_again.status_code == 200

    comment = client.post(
        f"/movies/{movie_id}/comments",
        headers=user_headers,
        json={"text": "Great movie"},
    )
    assert comment.status_code == 201
    comment_id = comment.json()["id"]

    invalid_parent = client.post(
        f"/movies/{movie_id}/comments",
        headers=user_headers,
        json={"text": "Invalid", "parent_id": 999},
    )
    assert invalid_parent.status_code == 404

    same_user_reply = client.post(
        f"/movies/{movie_id}/comments",
        headers=user_headers,
        json={"text": "My reply", "parent_id": comment_id},
    )
    assert same_user_reply.status_code == 201

    reply = client.post(
        f"/movies/{movie_id}/comments",
        headers=reply_headers,
        json={"text": "I agree", "parent_id": comment_id},
    )
    assert reply.status_code == 201

    like = client.post(
        f"/movies/comments/{comment_id}/like",
        headers=reply_headers,
    )
    assert like.status_code == 200
    like_again = client.post(
        f"/movies/comments/{comment_id}/like",
        headers=reply_headers,
    )
    assert like_again.status_code == 200

    notifications = client.get(
        "/movies/notifications",
        headers=user_headers,
    )
    assert notifications.status_code == 200
    assert len(notifications.json()) == 2
    notification_id = notifications.json()[0]["id"]
    mark_read = client.post(
        f"/movies/notifications/{notification_id}/read",
        headers=user_headers,
    )
    assert mark_read.status_code == 200

    comments = client.get(f"/movies/{movie_id}/comments")
    assert comments.status_code == 200
    assert comments.json()[0]["like_count"] == 1

    remove_reaction = client.delete(
        f"/movies/{movie_id}/reaction",
        headers=user_headers,
    )
    assert remove_reaction.status_code == 200
    remove_reaction_again = client.delete(
        f"/movies/{movie_id}/reaction",
        headers=user_headers,
    )
    assert remove_reaction_again.status_code == 404
    remove_favorite = client.delete(
        f"/movies/{movie_id}/favorite",
        headers=user_headers,
    )
    assert remove_favorite.status_code == 200
    remove_favorite_again = client.delete(
        f"/movies/{movie_id}/favorite",
        headers=user_headers,
    )
    assert remove_favorite_again.status_code == 404

    unlike = client.delete(
        f"/movies/comments/{comment_id}/like",
        headers=reply_headers,
    )
    assert unlike.status_code == 200
    unlike_again = client.delete(
        f"/movies/comments/{comment_id}/like",
        headers=reply_headers,
    )
    assert unlike_again.status_code == 404


def test_purchased_movie_cannot_be_deleted(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    user, _ = _create_user(
        db_session,
        "user@example.com",
        UserGroupEnum.USER,
    )
    assert moderator.id and user.id
    catalog_ids = _create_catalog(client, moderator_token)
    movie = _create_movie(
        client,
        moderator_token,
        *catalog_ids,
    )
    movie_id = int(movie["id"])
    db_session.add(
        PurchasedMovie(
            user_id=user.id,
            movie_id=movie_id,
            purchased_at=datetime.now(UTC),
        )
    )
    db_session.commit()

    response = client.delete(
        f"/moderator/movies/{movie_id}",
        headers=_headers(moderator_token),
    )
    assert response.status_code == 409


def test_movie_in_pending_order_cannot_be_deleted(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "pending-moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    user, user_token = _create_user(
        db_session,
        "pending-user@example.com",
        UserGroupEnum.USER,
    )
    catalog_ids = _create_catalog(client, moderator_token)
    movie = _create_movie(
        client,
        moderator_token,
        *catalog_ids,
    )
    movie_id = int(movie["id"])

    cart = client.post(
        f"/cart/items/{movie_id}",
        headers=_headers(user_token),
    )
    assert cart.status_code == 200
    order = client.post(
        "/orders",
        headers=_headers(user_token),
    )
    assert order.status_code == 201

    response = client.delete(
        f"/moderator/movies/{movie_id}",
        headers=_headers(moderator_token),
    )
    assert response.status_code == 409
    assert moderator.id and user.id


def test_delete_movie_in_cart_notifies_moderators(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "cart-moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    user, user_token = _create_user(
        db_session,
        "cart-user@example.com",
        UserGroupEnum.USER,
    )
    catalog_ids = _create_catalog(client, moderator_token)
    movie = _create_movie(
        client,
        moderator_token,
        *catalog_ids,
    )
    movie_id = int(movie["id"])

    cart = Cart(user_id=user.id)
    db_session.add(cart)
    db_session.flush()
    db_session.add(CartItem(cart_id=cart.id, movie_id=movie_id))
    db_session.commit()

    response = client.delete(
        f"/moderator/movies/{movie_id}",
        headers=_headers(moderator_token),
    )
    assert response.status_code == 200

    notification = db_session.scalar(
        select(Notification).where(
            Notification.user_id == moderator.id,
            Notification.message.contains("deleted while present"),
        )
    )
    assert notification is not None
    assert user_token


def test_regular_user_cannot_use_moderator_endpoint(
    client: TestClient,
    db_session: Session,
) -> None:
    _, user_token = _create_user(
        db_session,
        "user@example.com",
        UserGroupEnum.USER,
    )

    response = client.post(
        "/moderator/genres",
        headers=_headers(user_token),
        json={"name": "Drama"},
    )
    assert response.status_code == 403


def test_movie_validation_and_missing_relations(
    client: TestClient,
    db_session: Session,
) -> None:
    moderator, moderator_token = _create_user(
        db_session,
        "moderator@example.com",
        UserGroupEnum.MODERATOR,
    )
    assert moderator.id
    certification_id, genre_id, star_id, director_id = _create_catalog(
        client,
        moderator_token,
    )

    invalid = client.post(
        "/moderator/movies",
        headers=_headers(moderator_token),
        json={
            "name": "Invalid",
            "year": 2024,
            "time": 120,
            "imdb": 11,
            "votes": 1,
            "description": "Invalid",
            "price": "10.00",
            "certification_id": certification_id,
            "genre_ids": [genre_id],
            "star_ids": [star_id],
            "director_ids": [director_id],
        },
    )
    assert invalid.status_code == 422

    missing = client.post(
        "/moderator/movies",
        headers=_headers(moderator_token),
        json={
            "name": "Missing",
            "year": 2024,
            "time": 120,
            "imdb": 8,
            "votes": 1,
            "description": "Missing",
            "price": "10.00",
            "certification_id": 999,
            "genre_ids": [],
            "star_ids": [],
            "director_ids": [],
        },
    )
    assert missing.status_code == 404

    missing_genre = client.post(
        "/moderator/movies",
        headers=_headers(moderator_token),
        json={
            "name": "Missing genre",
            "year": 2024,
            "time": 120,
            "imdb": 8,
            "votes": 1,
            "description": "Missing genre",
            "price": "10.00",
            "certification_id": certification_id,
            "genre_ids": [999],
            "star_ids": [],
            "director_ids": [],
        },
    )
    assert missing_genre.status_code == 404

    unknown_named = client.patch(
        "/moderator/genres/999",
        headers=_headers(moderator_token),
        json={"name": "Unknown"},
    )
    assert unknown_named.status_code == 404

    duplicate = client.post(
        "/moderator/genres",
        headers=_headers(moderator_token),
        json={"name": "Action"},
    )
    assert duplicate.status_code == 409

    _create_movie(
        client,
        moderator_token,
        certification_id,
        genre_id,
        star_id,
        director_id,
    )
    unknown_movie = client.get("/movies/999")
    assert unknown_movie.status_code == 404

    db_session.expire_all()
    assert db_session.scalar(select(Movie)) is not None
    assert db_session.scalar(select(Certification)) is not None
    assert db_session.scalar(select(Genre)) is not None
    assert db_session.scalar(select(Star)) is not None
    assert db_session.scalar(select(Director)) is not None
