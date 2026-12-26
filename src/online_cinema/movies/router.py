from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from online_cinema.auth.dependencies import get_current_user, require_roles
from online_cinema.auth.schemas import MessageResponse
from online_cinema.database import get_db
from online_cinema.models.auth import User, UserGroupEnum
from online_cinema.models.movie import (
    Director,
    Genre,
    Star,
)
from online_cinema.movies.schemas import (
    CertificationResponse,
    CommentRequest,
    CommentResponse,
    DirectorResponse,
    GenreCountResponse,
    GenreResponse,
    MovieCreate,
    MovieListResponse,
    MovieResponse,
    MovieUpdate,
    NameRequest,
    NotificationResponse,
    RatingRequest,
    ReactionRequest,
    StarResponse,
)
from online_cinema.movies.service import (
    MovieError,
    MovieService,
    SortBy,
    SortOrder,
)

movie_router = APIRouter(prefix="/movies", tags=["movies"])
catalog_router = APIRouter(tags=["catalog"])
moderator_router = APIRouter(prefix="/moderator", tags=["moderator"])


def get_movie_service(
    session: Annotated[Session, Depends(get_db)],
) -> MovieService:
    """Build a movie service for a request."""

    return MovieService(session)


def movie_error_handler(_request: Request, error: Exception) -> JSONResponse:
    """Convert movie service errors to API responses."""

    if isinstance(error, MovieError):
        return JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@movie_router.get(
    "",
    response_model=MovieListResponse,
    summary="Browse the movie catalog",
)
def list_movies(
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=255)] = None,
    year: Annotated[int | None, Query(ge=1888, le=2100)] = None,
    imdb_min: Annotated[float | None, Query(ge=0, le=10)] = None,
    imdb_max: Annotated[float | None, Query(ge=0, le=10)] = None,
    genre_id: Annotated[int | None, Query(gt=0)] = None,
    star_id: Annotated[int | None, Query(gt=0)] = None,
    director_id: Annotated[int | None, Query(gt=0)] = None,
    certification_id: Annotated[int | None, Query(gt=0)] = None,
    sort_by: SortBy = "year",
    sort_order: SortOrder = "desc",
) -> MovieListResponse:
    """List movies with pagination, search, filters, and sorting."""

    return movie_service.list_movies(
        page=page,
        per_page=per_page,
        search=search,
        year=year,
        imdb_min=imdb_min,
        imdb_max=imdb_max,
        genre_id=genre_id,
        star_id=star_id,
        director_id=director_id,
        certification_id=certification_id,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@movie_router.get(
    "/{movie_id}",
    response_model=MovieResponse,
    summary="Get movie details",
)
def get_movie(
    movie_id: int,
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MovieResponse:
    """Return full details for one movie."""

    return movie_service.get_movie(movie_id)


@catalog_router.get(
    "/movies/favorites",
    response_model=MovieListResponse,
    summary="List favorite movies",
)
def list_favorites(
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=255)] = None,
    year: Annotated[int | None, Query(ge=1888, le=2100)] = None,
    imdb_min: Annotated[float | None, Query(ge=0, le=10)] = None,
    imdb_max: Annotated[float | None, Query(ge=0, le=10)] = None,
    genre_id: Annotated[int | None, Query(gt=0)] = None,
    star_id: Annotated[int | None, Query(gt=0)] = None,
    director_id: Annotated[int | None, Query(gt=0)] = None,
    certification_id: Annotated[int | None, Query(gt=0)] = None,
    sort_by: SortBy = "year",
    sort_order: SortOrder = "desc",
) -> MovieListResponse:
    """List favorites with catalog search, filters, sorting, and pagination."""

    return movie_service.list_favorites(
        user_id=current_user.id,
        page=page,
        per_page=per_page,
        search=search,
        year=year,
        imdb_min=imdb_min,
        imdb_max=imdb_max,
        genre_id=genre_id,
        star_id=star_id,
        director_id=director_id,
        certification_id=certification_id,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@catalog_router.get(
    "/movies/notifications",
    response_model=list[NotificationResponse],
    summary="List notifications",
)
def list_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[NotificationResponse]:
    """List notifications for the authenticated user."""

    return movie_service.list_notifications(current_user.id)


@catalog_router.get(
    "/genres",
    response_model=list[GenreCountResponse],
    summary="List genres and movie counts",
)
def list_genres(
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[GenreCountResponse]:
    """List all genres with their movie counts."""

    return movie_service.list_genres()


@catalog_router.get(
    "/stars",
    response_model=list[StarResponse],
    summary="List stars",
)
def list_stars(
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[StarResponse]:
    """List all actors and actresses."""

    return movie_service.list_stars()


@catalog_router.get(
    "/directors",
    response_model=list[DirectorResponse],
    summary="List directors",
)
def list_directors(
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[DirectorResponse]:
    """List all directors."""

    return movie_service.list_directors()


@catalog_router.get(
    "/certifications",
    response_model=list[CertificationResponse],
    summary="List certifications",
)
def list_certifications(
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[CertificationResponse]:
    """List all movie certifications."""

    return movie_service.list_certifications()


@movie_router.post(
    "/{movie_id}/favorite",
    response_model=MessageResponse,
    summary="Add a movie to favorites",
)
def add_favorite(
    movie_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Add a movie to the authenticated user's favorites."""

    movie_service.add_favorite(current_user.id, movie_id)
    return MessageResponse(message="Movie added to favorites")


@movie_router.delete(
    "/{movie_id}/favorite",
    response_model=MessageResponse,
    summary="Remove a movie from favorites",
)
def remove_favorite(
    movie_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Remove a movie from the authenticated user's favorites."""

    movie_service.remove_favorite(current_user.id, movie_id)
    return MessageResponse(message="Movie removed from favorites")


@movie_router.post(
    "/{movie_id}/rating",
    response_model=MessageResponse,
    summary="Rate a movie",
)
def rate_movie(
    movie_id: int,
    request: RatingRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Create or update a 1-to-10 rating."""

    movie_service.rate_movie(current_user.id, movie_id, request.rating)
    return MessageResponse(message="Rating saved")


@movie_router.post(
    "/{movie_id}/reaction",
    response_model=MessageResponse,
    summary="Like or dislike a movie",
)
def react(
    movie_id: int,
    request: ReactionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Create or update a like/dislike reaction."""

    movie_service.react(current_user.id, movie_id, request.reaction)
    return MessageResponse(message="Reaction saved")


@movie_router.delete(
    "/{movie_id}/reaction",
    response_model=MessageResponse,
    summary="Remove a movie reaction",
)
def remove_reaction(
    movie_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Remove the authenticated user's reaction."""

    movie_service.remove_reaction(current_user.id, movie_id)
    return MessageResponse(message="Reaction removed")


@movie_router.get(
    "/{movie_id}/comments",
    response_model=list[CommentResponse],
    summary="List movie comments",
)
def list_comments(
    movie_id: int,
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> list[CommentResponse]:
    """List comments and replies for a movie."""

    return movie_service.list_comments(movie_id)


@movie_router.post(
    "/{movie_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a movie comment",
)
def add_comment(
    movie_id: int,
    request: CommentRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> CommentResponse:
    """Create a comment or reply to an existing comment."""

    return movie_service.add_comment(
        current_user.id,
        movie_id,
        request.text,
        request.parent_id,
    )


@movie_router.post(
    "/comments/{comment_id}/like",
    response_model=MessageResponse,
    summary="Like a comment",
)
def like_comment(
    comment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Like a comment and notify its author."""

    movie_service.like_comment(current_user.id, comment_id)
    return MessageResponse(message="Comment liked")


@movie_router.delete(
    "/comments/{comment_id}/like",
    response_model=MessageResponse,
    summary="Remove a comment like",
)
def unlike_comment(
    comment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Remove the authenticated user's comment like."""

    movie_service.unlike_comment(current_user.id, comment_id)
    return MessageResponse(message="Comment like removed")


@movie_router.post(
    "/notifications/{notification_id}/read",
    response_model=MessageResponse,
    summary="Mark a notification as read",
)
def mark_notification_read(
    notification_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Mark one notification as read."""

    movie_service.mark_notification_read(
        current_user.id,
        notification_id,
    )
    return MessageResponse(message="Notification marked as read")


moderator_dependency = require_roles(
    UserGroupEnum.MODERATOR,
    UserGroupEnum.ADMIN,
)


@moderator_router.post(
    "/movies",
    response_model=MovieResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a movie",
)
def create_movie(
    request: MovieCreate,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MovieResponse:
    """Create a movie. Requires MODERATOR or ADMIN."""

    return movie_service.create_movie(request)


@moderator_router.patch(
    "/movies/{movie_id}",
    response_model=MovieResponse,
    summary="Update a movie",
)
def update_movie(
    movie_id: int,
    request: MovieUpdate,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MovieResponse:
    """Update a movie. Requires MODERATOR or ADMIN."""

    return movie_service.update_movie(movie_id, request)


@moderator_router.delete(
    "/movies/{movie_id}",
    response_model=MessageResponse,
    summary="Delete a movie",
)
def delete_movie(
    movie_id: int,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Delete a movie unless it has been purchased."""

    movie_service.delete_movie(movie_id)
    return MessageResponse(message="Movie deleted")


@moderator_router.post(
    "/genres",
    response_model=GenreResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_genre(
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> GenreResponse:
    """Create a unique genre from the request's `name` field."""

    return GenreResponse.model_validate(movie_service.create_named(Genre, request.name))


@moderator_router.patch(
    "/genres/{record_id}",
    response_model=GenreResponse,
)
def update_genre(
    record_id: int,
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> GenreResponse:
    """Rename the genre identified by `record_id`."""

    return GenreResponse.model_validate(
        movie_service.update_named(Genre, record_id, request.name)
    )


@moderator_router.delete(
    "/genres/{record_id}",
    response_model=MessageResponse,
)
def delete_genre(
    record_id: int,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Delete the genre identified by `record_id`."""

    movie_service.delete_named(Genre, record_id)
    return MessageResponse(message="Genre deleted")


@moderator_router.post(
    "/stars",
    response_model=StarResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_star(
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> StarResponse:
    """Create a unique actor/actress name from the request's `name` field."""

    return StarResponse.model_validate(movie_service.create_named(Star, request.name))


@moderator_router.patch(
    "/stars/{record_id}",
    response_model=StarResponse,
)
def update_star(
    record_id: int,
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> StarResponse:
    """Rename the star identified by `record_id`."""

    return StarResponse.model_validate(
        movie_service.update_named(Star, record_id, request.name)
    )


@moderator_router.delete(
    "/stars/{record_id}",
    response_model=MessageResponse,
)
def delete_star(
    record_id: int,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Delete the star identified by `record_id`."""

    movie_service.delete_named(Star, record_id)
    return MessageResponse(message="Star deleted")


@moderator_router.post(
    "/directors",
    response_model=DirectorResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_director(
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> DirectorResponse:
    """Create a unique director name from the request's `name` field."""

    return DirectorResponse.model_validate(
        movie_service.create_named(Director, request.name)
    )


@moderator_router.patch(
    "/directors/{record_id}",
    response_model=DirectorResponse,
)
def update_director(
    record_id: int,
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> DirectorResponse:
    """Rename the director identified by `record_id`."""

    return DirectorResponse.model_validate(
        movie_service.update_named(Director, record_id, request.name)
    )


@moderator_router.delete(
    "/directors/{record_id}",
    response_model=MessageResponse,
)
def delete_director(
    record_id: int,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Delete the director identified by `record_id`."""

    movie_service.delete_named(Director, record_id)
    return MessageResponse(message="Director deleted")


@moderator_router.post(
    "/certifications",
    response_model=CertificationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_certification(
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> CertificationResponse:
    """Create a unique certification from the request's `name` field."""

    return movie_service.create_certification(request.name)


@moderator_router.patch(
    "/certifications/{certification_id}",
    response_model=CertificationResponse,
)
def update_certification(
    certification_id: int,
    request: NameRequest,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> CertificationResponse:
    """Rename the certification identified by `certification_id`."""

    return movie_service.update_certification(
        certification_id,
        request.name,
    )


@moderator_router.delete(
    "/certifications/{certification_id}",
    response_model=MessageResponse,
)
def delete_certification(
    certification_id: int,
    _moderator: Annotated[User, Depends(moderator_dependency)],
    movie_service: Annotated[
        MovieService,
        Depends(get_movie_service),
    ],
) -> MessageResponse:
    """Delete the certification identified by `certification_id`."""

    movie_service.delete_certification(certification_id)
    return MessageResponse(message="Certification deleted")
