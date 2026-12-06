"""Stage 4: similar photo pairs with their CLIP score, so the Review slider can regroup
instantly without running CLIP again.

Revision ID: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "similar_pairs",
        sa.Column("scan_id", sa.Integer, sa.ForeignKey("scans.id"), nullable=False, index=True),
        sa.Column("file_a", sa.Integer, sa.ForeignKey("files.id"), primary_key=True),
        sa.Column("file_b", sa.Integer, sa.ForeignKey("files.id"), primary_key=True),
        sa.Column("cosine", sa.Float, nullable=False),
    )


def downgrade():
    op.drop_table("similar_pairs")
