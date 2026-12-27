from collections.abc import Sequence
from typing import Any, Literal, TypeVar

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from online_cinema.models.auth import User, UserGroup, UserGroupEnum
from online_cinema.models.cart import CartItem
from online_cinema.models.movie import (
    Certification,
    CommentLike,
    Director,
    Genre,
    Movie,
    MovieComment,
    MovieFavorite,
    MovieRating,
    MovieReaction,
    Notification,
    PurchasedMovie,
    ReactionType,
    Star,
)
from online_cinema.models.order import Order, OrderItem, OrderStatus
from online_cinema.movies.schemas import (
    CertificationResponse,
    CommentResponse,
    DirectorResponse,
    GenreCountResponse,
    GenreResponse,
    MovieCreate,
    MovieListResponse,
    MovieResponse,
    MovieUpdate,
    NotificationResponse,
    StarResponse,
)

SortBy = Literal["price", "year", "imdb", "popularity"]
SortOrder = Literal["asc", "desc"]
NamedModel = TypeVar("NamedModel", Genre, Star, Director)


class MovieError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class MovieService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_movies(
        self,
        page: int,
        per_page: int,
        search: str | None,
        year: int | None,
        imdb_min: float | None,
        imdb_max: float | None,
        genre_id: int | None,
        star_id: int | None,
        director_id: int | None,
        certification_id: int | None,
        sort_by: SortBy,
        sort_order: SortOrder,
    ) -> MovieListResponse:
        criteria = self._catalog_criteria(
            search,
            year,
            imdb_min,
            imdb_max,
            genre_id,
            star_id,
            director_id,
            certification_id,
        )
        count_stmt = select(func.count(Movie.id)).where(*criteria)
        total = self.session.scalar(count_stmt) or 0

        statement = (
            select(Movie)
            .options(
                selectinload(Movie.certification),
                selectinload(Movie.genres),
                selectinload(Movie.stars),
                selectinload(Movie.directors),
            )
            .where(*criteria)
        )
        sort_column = {
            "price": Movie.price,
            "year": Movie.year,
            "imdb": Movie.imdb,
            "popularity": Movie.votes,
        }[sort_by]
        statement = statement.order_by(
            sort_column.desc() if sort_order == "desc" else sort_column.asc()
        )
        statement = statement.offset((page - 1) * per_page).limit(per_page)
        movies = list(self.session.scalars(statement).all())
        return MovieListResponse(
            items=[self._to_movie_response(movie) for movie in movies],
            total=total,
            page=page,
            per_page=per_page,
        )

    def get_movie(self, movie_id: int) -> MovieResponse:
        return self._to_movie_response(self._get_movie(movie_id))

    def create_movie(self, request: MovieCreate) -> MovieResponse:
        certification = self._get_certification(request.certification_id)
        genres = self._get_named_records(Genre, request.genre_ids)
        stars = self._get_named_records(Star, request.star_ids)
        directors = self._get_named_records(Director, request.director_ids)
        movie = Movie(
            name=request.name,
            year=request.year,
            time=request.time,
            imdb=request.imdb,
            votes=request.votes,
            meta_score=request.meta_score,
            gross=request.gross,
            description=request.description,
            price=request.price,
            is_available=request.is_available,
            region=request.region,
            certification_id=certification.id,
            genres=genres,
            stars=stars,
            directors=directors,
        )
        self.session.add(movie)
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise MovieError(409, "Movie already exists") from error
        self.session.refresh(movie)
        return self._to_movie_response(self._get_movie(movie.id))

    def update_movie(
        self,
        movie_id: int,
        request: MovieUpdate,
    ) -> MovieResponse:
        movie = self._get_movie(movie_id)
        values = request.model_dump(exclude_unset=True)
        if "genre_ids" in values:
            movie.genres = self._get_named_records(
                Genre,
                values.pop("genre_ids"),
            )
        if "star_ids" in values:
            movie.stars = self._get_named_records(
                Star,
                values.pop("star_ids"),
            )
        if "director_ids" in values:
            movie.directors = self._get_named_records(
                Director,
                values.pop("director_ids"),
            )
        if "certification_id" in values:
            self._get_certification(values["certification_id"])
        for field, value in values.items():
            setattr(movie, field, value)
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise MovieError(409, "Movie already exists") from error
        self.session.refresh(movie)
        return self._to_movie_response(self._get_movie(movie.id))

    def delete_movie(self, movie_id: int) -> None:
        movie = self._get_movie(movie_id)
        purchased = self.session.scalar(
            select(PurchasedMovie).where(PurchasedMovie.movie_id == movie.id)
        )
        if purchased is not None:
            raise MovieError(409, "A purchased movie cannot be deleted")
        pending_order = self.session.scalar(
            select(OrderItem.id)
            .join(Order)
            .where(
                OrderItem.movie_id == movie.id,
                Order.status == OrderStatus.PENDING,
            )
        )
        if pending_order is not None:
            raise MovieError(409, "A movie in a pending order cannot be deleted")
        cart_item = self.session.scalar(
            select(CartItem).where(CartItem.movie_id == movie.id)
        )
        if cart_item is not None:
            moderator_ids = self.session.scalars(
                select(User.id)
                .join(UserGroup, User.group_id == UserGroup.id)
                .where(
                    UserGroup.name.in_([UserGroupEnum.MODERATOR, UserGroupEnum.ADMIN])
                )
            ).all()
            self.session.add_all(
                Notification(
                    user_id=moderator_id,
                    message=(
                        f"Movie '{movie.name}' was deleted while present "
                        "in a user's cart"
                    ),
                )
                for moderator_id in moderator_ids
            )
        self.session.delete(movie)
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise MovieError(
                409,
                "A movie referenced by an order cannot be deleted",
            ) from error

    def list_genres(self) -> list[GenreCountResponse]:
        statement = (
            select(
                Genre,
                func.count(Movie.id).label("movie_count"),
            )
            .outerjoin(Genre.movies)
            .group_by(Genre.id)
            .order_by(Genre.name)
        )
        rows = self.session.execute(statement).all()
        return [
            GenreCountResponse(
                id=genre.id,
                name=genre.name,
                movie_count=count,
            )
            for genre, count in rows
        ]

    def list_stars(self) -> list[StarResponse]:
        return [
            StarResponse.model_validate(star)
            for star in self.session.scalars(select(Star).order_by(Star.name))
        ]

    def list_directors(self) -> list[DirectorResponse]:
        return [
            DirectorResponse.model_validate(director)
            for director in self.session.scalars(
                select(Director).order_by(Director.name)
            )
        ]

    def list_certifications(self) -> list[CertificationResponse]:
        return [
            CertificationResponse.model_validate(certification)
            for certification in self.session.scalars(
                select(Certification).order_by(Certification.name)
            )
        ]

    def create_certification(self, name: str) -> CertificationResponse:
        existing = self.session.scalar(
            select(Certification).where(Certification.name == name)
        )
        if existing is not None:
            raise MovieError(409, "Certification already exists")
        certification = Certification(name=name)
        self.session.add(certification)
        self.session.commit()
        self.session.refresh(certification)
        return CertificationResponse.model_validate(certification)

    def update_certification(
        self,
        certification_id: int,
        name: str,
    ) -> CertificationResponse:
        certification = self._get_certification(certification_id)
        certification.name = name
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise MovieError(409, "Certification already exists") from error
        self.session.refresh(certification)
        return CertificationResponse.model_validate(certification)

    def delete_certification(self, certification_id: int) -> None:
        certification = self._get_certification(certification_id)
        self.session.delete(certification)
        self.session.commit()

    def create_named(
        self,
        model: type[NamedModel],
        name: str,
    ) -> NamedModel:
        existing = self.session.scalar(select(model).where(model.name == name))
        if existing is not None:
            raise MovieError(409, f"{model.__name__} already exists")
        record = model(name=name)
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return record

    def update_named(
        self,
        model: type[NamedModel],
        record_id: int,
        name: str,
    ) -> NamedModel:
        record = self._get_named(model, record_id)
        record.name = name
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise MovieError(409, f"{model.__name__} already exists") from error
        self.session.refresh(record)
        return record

    def delete_named(
        self,
        model: type[NamedModel],
        record_id: int,
    ) -> None:
        record = self._get_named(model, record_id)
        self.session.delete(record)
        self.session.commit()

    def add_favorite(self, user_id: int, movie_id: int) -> None:
        self._get_movie(movie_id)
        existing = self.session.scalar(
            select(MovieFavorite).where(
                MovieFavorite.user_id == user_id,
                MovieFavorite.movie_id == movie_id,
            )
        )
        if existing is not None:
            return
        self.session.add(MovieFavorite(user_id=user_id, movie_id=movie_id))
        self.session.commit()

    def remove_favorite(self, user_id: int, movie_id: int) -> None:
        favorite = self.session.scalar(
            select(MovieFavorite).where(
                MovieFavorite.user_id == user_id,
                MovieFavorite.movie_id == movie_id,
            )
        )
        if favorite is None:
            raise MovieError(404, "Favorite does not exist")
        self.session.delete(favorite)
        self.session.commit()

    def list_favorites(
        self,
        user_id: int,
        page: int,
        per_page: int,
        search: str | None,
        year: int | None,
        imdb_min: float | None,
        imdb_max: float | None,
        genre_id: int | None,
        star_id: int | None,
        director_id: int | None,
        certification_id: int | None,
        sort_by: SortBy,
        sort_order: SortOrder,
    ) -> MovieListResponse:
        criteria = self._catalog_criteria(
            search,
            year,
            imdb_min,
            imdb_max,
            genre_id,
            star_id,
            director_id,
            certification_id,
        )
        count_statement = (
            select(func.count(Movie.id))
            .join(MovieFavorite, MovieFavorite.movie_id == Movie.id)
            .where(
                MovieFavorite.user_id == user_id,
                *criteria,
            )
        )
        total = self.session.scalar(count_statement) or 0
        statement = (
            select(Movie)
            .join(MovieFavorite, MovieFavorite.movie_id == Movie.id)
            .where(
                MovieFavorite.user_id == user_id,
                *criteria,
            )
            .options(
                selectinload(Movie.certification),
                selectinload(Movie.genres),
                selectinload(Movie.stars),
                selectinload(Movie.directors),
            )
        )
        sort_column = {
            "price": Movie.price,
            "year": Movie.year,
            "imdb": Movie.imdb,
            "popularity": Movie.votes,
        }[sort_by]
        statement = statement.order_by(
            sort_column.desc() if sort_order == "desc" else sort_column.asc()
        )
        statement = statement.offset((page - 1) * per_page).limit(per_page)
        movies = list(self.session.scalars(statement).all())
        return MovieListResponse(
            items=[self._to_movie_response(movie) for movie in movies],
            total=total,
            page=page,
            per_page=per_page,
        )

    def rate_movie(
        self,
        user_id: int,
        movie_id: int,
        rating: int,
    ) -> None:
        self._get_movie(movie_id)
        existing = self.session.scalar(
            select(MovieRating).where(
                MovieRating.user_id == user_id,
                MovieRating.movie_id == movie_id,
            )
        )
        if existing is None:
            self.session.add(
                MovieRating(
                    user_id=user_id,
                    movie_id=movie_id,
                    rating=rating,
                )
            )
        else:
            existing.rating = rating
        self.session.commit()

    def react(
        self,
        user_id: int,
        movie_id: int,
        reaction: ReactionType,
    ) -> None:
        self._get_movie(movie_id)
        existing = self.session.scalar(
            select(MovieReaction).where(
                MovieReaction.user_id == user_id,
                MovieReaction.movie_id == movie_id,
            )
        )
        if existing is None:
            self.session.add(
                MovieReaction(
                    user_id=user_id,
                    movie_id=movie_id,
                    reaction=reaction,
                )
            )
        else:
            existing.reaction = reaction
        self.session.commit()

    def remove_reaction(self, user_id: int, movie_id: int) -> None:
        reaction = self.session.scalar(
            select(MovieReaction).where(
                MovieReaction.user_id == user_id,
                MovieReaction.movie_id == movie_id,
            )
        )
        if reaction is None:
            raise MovieError(404, "Reaction does not exist")
        self.session.delete(reaction)
        self.session.commit()

    def add_comment(
        self,
        user_id: int,
        movie_id: int,
        text: str,
        parent_id: int | None,
    ) -> CommentResponse:
        self._get_movie(movie_id)
        parent = None
        if parent_id is not None:
            parent = self.session.scalar(
                select(MovieComment).where(MovieComment.id == parent_id)
            )
            if parent is None or parent.movie_id != movie_id:
                raise MovieError(404, "Parent comment does not exist")
        comment = MovieComment(
            user_id=user_id,
            movie_id=movie_id,
            parent_id=parent_id,
            text=text,
        )
        self.session.add(comment)
        self.session.flush()
        if parent is not None and parent.user_id != user_id:
            self.session.add(
                Notification(
                    user_id=parent.user_id,
                    message=f"Your comment received a reply: {text}",
                )
            )
        self.session.commit()
        self.session.refresh(comment)
        return self._to_comment_response(comment)

    def list_comments(self, movie_id: int) -> list[CommentResponse]:
        self._get_movie(movie_id)
        comments = self.session.scalars(
            select(MovieComment)
            .where(MovieComment.movie_id == movie_id)
            .order_by(MovieComment.created_at)
        )
        return [self._to_comment_response(comment) for comment in comments]

    def like_comment(self, user_id: int, comment_id: int) -> None:
        comment = self.session.scalar(
            select(MovieComment).where(MovieComment.id == comment_id)
        )
        if comment is None:
            raise MovieError(404, "Comment does not exist")
        existing = self.session.scalar(
            select(CommentLike).where(
                CommentLike.user_id == user_id,
                CommentLike.comment_id == comment_id,
            )
        )
        if existing is not None:
            return
        self.session.add(CommentLike(user_id=user_id, comment_id=comment_id))
        if comment.user_id != user_id:
            self.session.add(
                Notification(
                    user_id=comment.user_id,
                    message="Your comment received a like",
                )
            )
        self.session.commit()

    def unlike_comment(self, user_id: int, comment_id: int) -> None:
        like = self.session.scalar(
            select(CommentLike).where(
                CommentLike.user_id == user_id,
                CommentLike.comment_id == comment_id,
            )
        )
        if like is None:
            raise MovieError(404, "Comment like does not exist")
        self.session.delete(like)
        self.session.commit()

    def list_notifications(self, user_id: int) -> list[NotificationResponse]:
        notifications = self.session.scalars(
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
        )
        return [
            NotificationResponse.model_validate(notification)
            for notification in notifications
        ]

    def mark_notification_read(
        self,
        user_id: int,
        notification_id: int,
    ) -> None:
        notification = self.session.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if notification is None:
            raise MovieError(404, "Notification does not exist")
        notification.is_read = True
        self.session.commit()

    def _catalog_criteria(
        self,
        search: str | None,
        year: int | None,
        imdb_min: float | None,
        imdb_max: float | None,
        genre_id: int | None,
        star_id: int | None,
        director_id: int | None,
        certification_id: int | None,
    ) -> list[Any]:
        criteria: list[Any] = []
        if search:
            pattern = f"%{search}%"
            criteria.append(
                or_(
                    Movie.name.ilike(pattern),
                    Movie.description.ilike(pattern),
                    Movie.stars.any(Star.name.ilike(pattern)),
                    Movie.directors.any(Director.name.ilike(pattern)),
                )
            )
        if year is not None:
            criteria.append(Movie.year == year)
        if imdb_min is not None:
            criteria.append(Movie.imdb >= imdb_min)
        if imdb_max is not None:
            criteria.append(Movie.imdb <= imdb_max)
        if genre_id is not None:
            criteria.append(Movie.genres.any(Genre.id == genre_id))
        if star_id is not None:
            criteria.append(Movie.stars.any(Star.id == star_id))
        if director_id is not None:
            criteria.append(Movie.directors.any(Director.id == director_id))
        if certification_id is not None:
            criteria.append(Movie.certification_id == certification_id)
        return criteria

    def _get_movie(self, movie_id: int) -> Movie:
        movie = self.session.scalar(
            select(Movie)
            .where(Movie.id == movie_id)
            .options(
                selectinload(Movie.certification),
                selectinload(Movie.genres),
                selectinload(Movie.stars),
                selectinload(Movie.directors),
            )
        )
        if movie is None:
            raise MovieError(404, "Movie does not exist")
        return movie

    def _get_certification(self, certification_id: int) -> Certification:
        certification = self.session.scalar(
            select(Certification).where(Certification.id == certification_id)
        )
        if certification is None:
            raise MovieError(404, "Certification does not exist")
        return certification

    def _get_named_records(
        self,
        model: type[NamedModel],
        ids: Sequence[int],
    ) -> list[NamedModel]:
        records = list(
            self.session.scalars(select(model).where(model.id.in_(ids))).all()
        )
        if len(records) != len(set(ids)):
            raise MovieError(404, f"{model.__name__} does not exist")
        return records

    def _get_named(
        self,
        model: type[NamedModel],
        record_id: int,
    ) -> NamedModel:
        record = self.session.scalar(select(model).where(model.id == record_id))
        if record is None:
            raise MovieError(404, f"{model.__name__} does not exist")
        return record

    def _to_movie_response(self, movie: Movie) -> MovieResponse:
        average = self.session.scalar(
            select(func.avg(MovieRating.rating)).where(MovieRating.movie_id == movie.id)
        )
        count = self.session.scalar(
            select(func.count(MovieRating.id)).where(MovieRating.movie_id == movie.id)
        )
        return MovieResponse(
            id=movie.id,
            uuid=movie.uuid,
            name=movie.name,
            year=movie.year,
            time=movie.time,
            imdb=movie.imdb,
            votes=movie.votes,
            meta_score=movie.meta_score,
            gross=movie.gross,
            description=movie.description,
            price=movie.price,
            is_available=movie.is_available,
            region=movie.region,
            certification=CertificationResponse.model_validate(movie.certification),
            genres=[GenreResponse.model_validate(genre) for genre in movie.genres],
            stars=[StarResponse.model_validate(star) for star in movie.stars],
            directors=[
                DirectorResponse.model_validate(director)
                for director in movie.directors
            ],
            average_rating=float(average) if average is not None else None,
            rating_count=count or 0,
        )

    def _to_comment_response(
        self,
        comment: MovieComment,
    ) -> CommentResponse:
        like_count = self.session.scalar(
            select(func.count(CommentLike.id)).where(
                CommentLike.comment_id == comment.id
            )
        )
        return CommentResponse(
            id=comment.id,
            user_id=comment.user_id,
            movie_id=comment.movie_id,
            parent_id=comment.parent_id,
            text=comment.text,
            created_at=comment.created_at,
            like_count=like_count or 0,
        )
