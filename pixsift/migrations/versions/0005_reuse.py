"""Stage 5: incremental scan. How many files a scan took from earlier scans, and how long
the lookup took.

Revision ID: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scans", sa.Column("files_reused", sa.Integer))
    op.add_column("scans", sa.Column("seconds_reuse", sa.Float))


def downgrade():
    op.drop_column("scans", "seconds_reuse")
    op.drop_column("scans", "files_reused")
