"""Track immutable upload object keys; NULL keeps legacy filenames readable."""

import sqlalchemy as sa
from alembic import op

revision = "0024_upload_object_keys"
down_revision = "0023_harvest_interests"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("profile_photo_key", sa.String(512), nullable=True))
    op.add_column("carbon_documents", sa.Column("storage_key", sa.String(512), nullable=True))
    op.add_column("carbon_measurements", sa.Column("photo_key", sa.String(512), nullable=True))


def downgrade():
    op.drop_column("carbon_measurements", "photo_key")
    op.drop_column("carbon_documents", "storage_key")
    op.drop_column("users", "profile_photo_key")
