from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from online_cinema.models.movie import ReactionType


class NameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class GenreResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class GenreCountResponse(GenreResponse):
    movie_count: int


class StarResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class DirectorResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class CertificationResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class MovieCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    year: int = Field(ge=1888, le=2100)
    time: int = Field(gt=0)
    imdb: float = Field(ge=0, le=10)
    votes: int = Field(ge=0)
    meta_score: float | None = Field(default=None, ge=0, le=100)
    gross: float | None = Field(default=None, ge=0)
    description: str = Field(min_length=1)
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    is_available: bool = True
    region: str | None = Field(default=None, max_length=100)
    certification_id: int = Field(gt=0)
    genre_ids: list[int] = Field(default_factory=list)
    star_ids: list[int] = Field(default_factory=list)
    director_ids: list[int] = Field(default_factory=list)


class MovieUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    year: int | None = Field(default=None, ge=1888, le=2100)
    time: int | None = Field(default=None, gt=0)
    imdb: float | None = Field(default=None, ge=0, le=10)
    votes: int | None = Field(default=None, ge=0)
    meta_score: float | None = Field(default=None, ge=0, le=100)
    gross: float | None = Field(default=None, ge=0)
    description: str | None = Field(default=None, min_length=1)
    price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )
    is_available: bool | None = None
    region: str | None = Field(default=None, max_length=100)
    certification_id: int | None = Field(default=None, gt=0)
    genre_ids: list[int] | None = None
    star_ids: list[int] | None = None
    director_ids: list[int] | None = None


class MovieResponse(BaseModel):
    id: int
    uuid: UUID
    name: str
    year: int
    time: int
    imdb: float
    votes: int
    meta_score: float | None
    gross: float | None
    description: str
    price: Decimal
    is_available: bool
    region: str | None
    certification: CertificationResponse
    genres: list[GenreResponse]
    stars: list[StarResponse]
    directors: list[DirectorResponse]
    average_rating: float | None = None
    rating_count: int = 0

    model_config = {"from_attributes": True}


class MovieListResponse(BaseModel):
    items: list[MovieResponse]
    total: int
    page: int
    per_page: int


class RatingRequest(BaseModel):
    rating: int = Field(ge=1, le=10)


class ReactionRequest(BaseModel):
    reaction: ReactionType


class CommentRequest(BaseModel):
    text: str = Field(min_length=1)
    parent_id: int | None = Field(default=None, gt=0)


class CommentResponse(BaseModel):
    id: int
    user_id: int
    movie_id: int
    parent_id: int | None
    text: str
    created_at: datetime
    like_count: int = 0

    model_config = {"from_attributes": True}


class NotificationResponse(BaseModel):
    id: int
    message: str
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}
