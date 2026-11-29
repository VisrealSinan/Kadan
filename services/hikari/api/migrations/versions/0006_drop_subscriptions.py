"""Drop legacy cloud subscription and capability provider tables.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("capability_providers", if_exists=True)
    op.drop_table("subscriptions", if_exists=True)


def downgrade() -> None:
    op.create_table(
        "subscriptions",
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("credential", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "provider IN ('claude', 'codex')", name=op.f("ck_subscriptions_provider")
        ),
        sa.CheckConstraint(
            "length(credential) > 0",
            name=op.f("ck_subscriptions_credential_not_empty"),
        ),
        sa.PrimaryKeyConstraint("provider", name=op.f("pk_subscriptions")),
    )
    op.create_table(
        "capability_providers",
        sa.Column("capability", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "capability IN ('language', 'image')",
            name=op.f("ck_capability_providers_capability"),
        ),
        sa.CheckConstraint(
            "provider IN ('local', 'claude', 'codex')",
            name=op.f("ck_capability_providers_provider"),
        ),
        sa.CheckConstraint(
            "capability != 'image' OR provider IN ('local', 'codex')",
            name=op.f("ck_capability_providers_image_provider"),
        ),
        sa.PrimaryKeyConstraint("capability", name=op.f("pk_capability_providers")),
    )
