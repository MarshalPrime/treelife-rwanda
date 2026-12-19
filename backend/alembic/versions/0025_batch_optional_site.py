"""Allow planting batches to be registered without a planting site."""

import sqlalchemy as sa
from alembic import op

revision = "0025_batch_optional_site"
down_revision = "0024_upload_object_keys"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("planting_batches", "site_id", existing_type=sa.Uuid(), nullable=True)


def downgrade():
    op.alter_column("planting_batches", "site_id", existing_type=sa.Uuid(), nullable=False)
