"""more topics: conduct, outsourcing, fraud

Revision ID: e47deee3fd6f
Revises: 3964b24246a6
Create Date: 2026-12-01 22:10:33.606738
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e47deee3fd6f"
down_revision: str | None = "3964b24246a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD = "'kyc', 'digital_lending', 'payment_aggregators', 'ppi'"
NEW = OLD + ", 'conduct', 'outsourcing', 'fraud'"


def _topics_check(values: str) -> None:
    op.drop_constraint(op.f("ck_documents_topics_valid"), "documents", type_="check")
    op.create_check_constraint(
        op.f("ck_documents_topics_valid"), "documents", f"topics <@ ARRAY[{values}]::text[]"
    )


def upgrade() -> None:
    _topics_check(NEW)


def downgrade() -> None:
    _topics_check(OLD)
