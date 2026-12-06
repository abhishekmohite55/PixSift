"""Stage 4: CLIP embeddings (one per sha256) and embed timings per scan.

Revision ID: 0003
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "embeddings",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("embedding", Vector(512), nullable=False),
        sa.Column("model", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.execute("CREATE INDEX embeddings_hnsw ON embeddings "
               "USING hnsw (embedding vector_cosine_ops)")
    op.add_column("scans", sa.Column("seconds_embed", sa.Float))
    op.add_column("scans", sa.Column("seconds_embed_read", sa.Float))
    op.add_column("scans", sa.Column("seconds_embed_gpu", sa.Float))
    op.add_column("scans", sa.Column("images_embedded", sa.Integer))


def downgrade():
    for name in ("images_embedded", "seconds_embed_gpu", "seconds_embed_read", "seconds_embed"):
        op.drop_column("scans", name)
    op.drop_table("embeddings")
