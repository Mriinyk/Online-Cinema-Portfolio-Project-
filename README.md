# Online Cinema Portfolio Project

FastAPI-based online cinema platform following the provided domain
specification. The project uses Poetry for dependency and virtual-environment
management.

## Requirements

- Python 3.12
- Poetry 2.x
- PostgreSQL 16+
- Redis 7+

## Setup

```powershell
poetry env use C:\Users\<user>\AppData\Local\Programs\Python\Python312\python.exe
poetry install
Copy-Item .env.example .env
```

Update `.env` with local secrets and connection URLs before running the app.

## Run

```powershell
poetry run online-cinema
```

The application is available at `http://127.0.0.1:8000`. Interactive API
documentation is available at `/docs`, with ReDoc at `/redoc`.

## Quality checks

```powershell
poetry run pytest
poetry run ruff check .
poetry run mypy
```

## Database migrations

Apply the latest schema migration:

```powershell
poetry run alembic upgrade head
```

Create a migration after changing SQLAlchemy models:

```powershell
poetry run alembic revision --autogenerate -m "describe schema change"
```

## Authentication API

The authentication endpoints are documented in Swagger at `/docs` and ReDoc at
`/redoc`. Both documentation pages and `/openapi.json` require HTTP Basic
credentials configured by `DOCS_USERNAME` and `DOCS_PASSWORD`.

The API provides account registration and activation, login, refresh/logout,
password change/reset, and admin-only group activation/group changes.

## Movie catalog API

The movie API supports:

- Paginated catalog browsing, full-text search, filters, and sorting.
- Movie details, genres, stars, directors, and certifications.
- User favorites, 1-to-10 ratings, like/dislike reactions, comments, replies,
  comment likes, and notifications.
- Moderator/admin CRUD for movies, genres, stars, directors, and
  certifications.
- Deletion protection for movies that have been purchased.
- Availability and optional region metadata for purchase eligibility.

Swagger and ReDoc describe the request schemas and response models. Use
`GET /movies` for catalog queries and `GET /movies/{movie_id}` for details.
Authenticated user actions require a Bearer access token. Moderator actions
require the `MODERATOR` or `ADMIN` group.

## Shopping cart API

Authenticated users can:

- View their cart and total amount.
- Add available, not-yet-purchased movies.
- Remove one item or clear the entire cart.
- Receive validation errors for duplicate or already-purchased movies.

Administrators can view a specific user's cart through
`GET /moderator/carts/{user_id}`.

## Orders API

Authenticated users can create pending orders from their cart, view order
history/details, and cancel pending orders. Order items store the price at the
time of order creation.

The order workflow:

- Revalidates current movie prices.
- Excludes movies already purchased and reports their IDs.
- Excludes unavailable or region-locked movies and reports their IDs.
- Rejects movies that already have a pending order.
- Clears the cart after successful order creation.

Administrators can filter all orders by user, status, and creation date through
`GET /moderator/orders`.

Pass `region=US` (or another region code) to `POST /orders` to exclude movies
whose configured region does not match the requested region.

## Payments API

The payment module uses Stripe Checkout:

- Authenticated users create Checkout sessions for pending orders.
- Stripe webhooks validate successful or expired sessions.
- Failed async payments return a recommendation to try another payment method.
- Successful webhooks create payment records/items, mark the order paid,
  record purchased movies, and send a confirmation email.
- Checkout sessions are expired when an order is canceled or replaced.
- A late successful payment for a canceled order is refunded automatically.
- Stripe amount totals are compared with the order snapshot before success.
- Users can view payment history.
- Administrators can filter payments and refund successful payments.
- Refunds revoke purchased-movie access and cancel the related order.
- Authenticated users can confirm a completed Checkout session through
  `GET /payments/confirm/{session_id}`.

Configure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, and the frontend
URLs in `.env`. Webhook requests must include the `stripe-signature` header.

## Celery Beat

Run the worker and scheduler in separate terminals:

```powershell
poetry run celery -A online_cinema.tasks.celery.celery_app worker --loglevel=INFO
poetry run celery -A online_cinema.tasks.celery.celery_app beat --loglevel=INFO
```

The beat schedule removes expired activation, password reset, and refresh
tokens every hour.

Email delivery is queued through Celery. Registration, password reset,
payment confirmation, and other email actions do not block the API request.

## Dependency export 

`requirements.txt` is generated from the Poetry lock file:

```powershell
poetry export --without-hashes --format requirements.txt --output requirements.txt
```
