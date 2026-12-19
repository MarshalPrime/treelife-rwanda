"""Add contact person and contact fields to planting sites (nurseries)."""

import sqlalchemy as sa
from alembic import op

revision = "0027_site_contact_fields"
down_revision = "0026_farmer_supplier_fields"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("planting_sites", sa.Column("contact_person", sa.String(200), nullable=True))
    op.add_column("planting_sites", sa.Column("contact", sa.String(120), nullable=True))


def downgrade():
    op.drop_column("planting_sites", "contact")
    op.drop_column("planting_sites", "contact_person")
