"""Add supplier type, cultivated species/variety, area, and healthy tree count to farmers."""

import sqlalchemy as sa
from alembic import op

revision = "0026_farmer_supplier_fields"
down_revision = "0025_batch_optional_site"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("farmers", sa.Column("supplier_type", sa.String(40), nullable=True))
    op.add_column("farmers", sa.Column("species_name", sa.String(200), nullable=True))
    op.add_column("farmers", sa.Column("variety_name", sa.String(200), nullable=True))
    op.add_column("farmers", sa.Column("area_hectares", sa.Float(), nullable=True))
    op.add_column("farmers", sa.Column("healthy_tree_count", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_farmers_supplier_type",
        "farmers",
        "supplier_type IS NULL OR supplier_type IN ('individual', 'cooperative')",
    )
    op.create_check_constraint(
        "ck_farmers_area_hectares",
        "farmers",
        "area_hectares IS NULL OR (area_hectares >= 0 AND area_hectares <= 100000)",
    )
    op.create_check_constraint(
        "ck_farmers_healthy_tree_count",
        "farmers",
        "healthy_tree_count IS NULL OR (healthy_tree_count >= 0 AND healthy_tree_count <= 10000000)",
    )


def downgrade():
    op.drop_constraint("ck_farmers_healthy_tree_count", "farmers", type_="check")
    op.drop_constraint("ck_farmers_area_hectares", "farmers", type_="check")
    op.drop_constraint("ck_farmers_supplier_type", "farmers", type_="check")
    op.drop_column("farmers", "healthy_tree_count")
    op.drop_column("farmers", "area_hectares")
    op.drop_column("farmers", "variety_name")
    op.drop_column("farmers", "species_name")
    op.drop_column("farmers", "supplier_type")
