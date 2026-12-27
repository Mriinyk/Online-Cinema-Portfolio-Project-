"""add mentor review constraints

Revision ID: 862c216a8888
Revises: 2b6a4f345fca
Create Date: 2026-12-27 12:34:40.562972

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "862c216a8888"
down_revision: str | Sequence[str] | None = "2b6a4f345fca"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_context().dialect.name == "sqlite":
        with op.batch_alter_table(
            "order_items",
            recreate="always",
        ) as batch_op:
            batch_op.create_foreign_key(
                "fk_order_items_movie_id_movies_restrict",
                "movies",
                ["movie_id"],
                ["id"],
                ondelete="RESTRICT",
            )
        with op.batch_alter_table(
            "orders",
            recreate="always",
        ) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "stripe_checkout_session_id",
                    sa.String(length=255),
                    nullable=True,
                )
            )
            batch_op.create_unique_constraint(
                "uq_orders_stripe_checkout_session_id",
                ["stripe_checkout_session_id"],
            )
        with op.batch_alter_table(
            "payments",
            recreate="always",
        ) as batch_op:
            batch_op.create_unique_constraint(
                "uq_payments_external_payment_id",
                ["external_payment_id"],
            )
    else:
        op.drop_constraint(
            "order_items_movie_id_fkey",
            "order_items",
            type_="foreignkey",
        )
        op.create_foreign_key(
            "fk_order_items_movie_id_movies_restrict",
            "order_items",
            "movies",
            ["movie_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.add_column(
            "orders",
            sa.Column(
                "stripe_checkout_session_id",
                sa.String(length=255),
                nullable=True,
            ),
        )
        op.create_unique_constraint(
            "uq_orders_stripe_checkout_session_id",
            "orders",
            ["stripe_checkout_session_id"],
        )
        op.create_unique_constraint(
            "uq_payments_external_payment_id",
            "payments",
            ["external_payment_id"],
        )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_context().dialect.name == "sqlite":
        with op.batch_alter_table(
            "payments",
            recreate="always",
        ) as batch_op:
            batch_op.drop_constraint(
                "uq_payments_external_payment_id",
                type_="unique",
            )
        with op.batch_alter_table(
            "orders",
            recreate="always",
        ) as batch_op:
            batch_op.drop_constraint(
                "uq_orders_stripe_checkout_session_id",
                type_="unique",
            )
            batch_op.drop_column("stripe_checkout_session_id")
        with op.batch_alter_table(
            "order_items",
            recreate="always",
        ) as batch_op:
            batch_op.drop_constraint(
                "fk_order_items_movie_id_movies_restrict",
                type_="foreignkey",
            )
    else:
        op.drop_constraint(
            "uq_payments_external_payment_id",
            "payments",
            type_="unique",
        )
        op.drop_constraint(
            "uq_orders_stripe_checkout_session_id",
            "orders",
            type_="unique",
        )
        op.drop_column("orders", "stripe_checkout_session_id")
        op.drop_constraint(
            "fk_order_items_movie_id_movies_restrict",
            "order_items",
            type_="foreignkey",
        )
        op.create_foreign_key(
            "order_items_movie_id_fkey",
            "order_items",
            "movies",
            ["movie_id"],
            ["id"],
            ondelete="CASCADE",
        )
