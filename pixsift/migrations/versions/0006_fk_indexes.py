"""Stage 5: indexes on the columns that point at files, so deleting a scan's files does not
scan these tables once per file (deleting a 43k-file scan took minutes without them).

Revision ID: 0006
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_group_members_file_id", "group_members", ["file_id"])
    op.create_index("ix_similar_pairs_file_b", "similar_pairs", ["file_b"])
    op.create_index("ix_actions_file_id", "actions", ["file_id"])


def downgrade():
    op.drop_index("ix_actions_file_id", "actions")
    op.drop_index("ix_similar_pairs_file_b", "similar_pairs")
    op.drop_index("ix_group_members_file_id", "group_members")
