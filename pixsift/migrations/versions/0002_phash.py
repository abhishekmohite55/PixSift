"""Stage 3: pHash per file and pHash seconds per scan.

Revision ID: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import BIT

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("files", sa.Column("phash", BIT(64)))
    op.add_column("scans", sa.Column("seconds_phash", sa.Float))


def downgrade():
    op.drop_column("scans", "seconds_phash")
    op.drop_column("files", "phash")
