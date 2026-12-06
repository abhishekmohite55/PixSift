"""Tables (SQLAlchemy Core) and the database connection. Schema changes go through Alembic."""
from functools import cache
from pathlib import Path

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
)
from sqlalchemy.dialects.postgresql import BIT

from pixsift import config

metadata = MetaData()

scans = Table(
    "scans", metadata,
    Column("id", Integer, primary_key=True),
    Column("root", Text, nullable=False),
    Column("started_at", DateTime, nullable=False),
    Column("finished_at", DateTime),
    Column("files_seen", Integer),
    Column("bytes_seen", BigInteger),
    Column("files_hashed", Integer),
    Column("seconds_inventory", Float),
    Column("seconds_hash", Float),
    Column("seconds_facts", Float),
    Column("seconds_phash", Float),
    # Stage 4: last CLIP run on this scan (embed = whole run, read = time the GPU waited for
    # files, gpu = time in the model); images_embedded = new embeddings made in that run.
    Column("seconds_embed", Float),
    Column("seconds_embed_read", Float),
    Column("seconds_embed_gpu", Float),
    Column("images_embedded", Integer),
    # Stage 5: files whose values were taken from an earlier scan (same path, size, date)
    Column("files_reused", Integer),
    Column("seconds_reuse", Float),
)

files = Table(
    "files", metadata,
    Column("id", Integer, primary_key=True),
    Column("scan_id", Integer, ForeignKey("scans.id"), nullable=False, index=True),
    Column("path", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("modified_at", DateTime, nullable=False),
    # Only files that share a size with another file are hashed in Stage 1 (size pre-filter).
    # A unique size cannot have an exact duplicate, so sha256 stays NULL for those until Stage 4.
    Column("sha256", String(64), index=True),
    Column("width", Integer),
    Column("height", Integer),
    Column("taken_at", DateTime),
    Column("phash", BIT(64)),  # Stage 3: perceptual hash, empty for older scans
    Column("status", String(16), nullable=False, default="ok"),  # ok / unreadable / quarantined
    Column("error", Text),
)

groups = Table(
    "groups", metadata,
    Column("id", Integer, primary_key=True),
    Column("scan_id", Integer, ForeignKey("scans.id"), nullable=False, index=True),
    Column("kind", String(16), nullable=False),  # exact / near / similar
    Column("reclaimable_bytes", BigInteger, nullable=False),
)

group_members = Table(
    "group_members", metadata,
    Column("group_id", Integer, ForeignKey("groups.id"), primary_key=True),
    Column("file_id", Integer, ForeignKey("files.id"), primary_key=True, index=True),
    Column("is_keeper", Boolean, nullable=False, default=False),
)

# Stage 4: one CLIP vector per unique image (sha256), shared by every scan that holds it.
embeddings = Table(
    "embeddings", metadata,
    Column("sha256", String(64), primary_key=True),
    Column("embedding", Vector(512), nullable=False),  # unit length, so dot = cosine
    Column("model", Text, nullable=False),  # e.g. "ViT-B-32/laion2b_s34b_b79k"
    Column("created_at", DateTime, nullable=False),
)

# Stage 4: photo pairs of a scan whose CLIP cosine is at least similar.pair_floor. The Review
# slider builds Similar groups from these, so changing it needs no CLIP run.
similar_pairs = Table(
    "similar_pairs", metadata,
    Column("scan_id", Integer, ForeignKey("scans.id"), nullable=False, index=True),
    Column("file_a", Integer, ForeignKey("files.id"), primary_key=True),
    Column("file_b", Integer, ForeignKey("files.id"), primary_key=True, index=True),
    Column("cosine", Float, nullable=False),
)

actions = Table(
    "actions", metadata,
    Column("id", Integer, primary_key=True),
    Column("file_id", Integer, ForeignKey("files.id"), nullable=False, index=True),
    Column("from_path", Text, nullable=False),
    Column("to_path", Text, nullable=False),
    Column("done_at", DateTime, nullable=False),
    Column("undone_at", DateTime),
)


@cache
def get_engine(url: str | None = None):
    # connect_timeout: fail in seconds with a clear error instead of hanging when the DB is down.
    return create_engine(url or config.DATABASE_URL, pool_pre_ping=True,
                         connect_args={"connect_timeout": config.DB_CONNECT_TIMEOUT})


def init_db(url: str | None = None):
    """Bring the database to the latest schema (Alembic upgrade head) and return the engine."""
    from alembic import command
    from alembic.config import Config

    engine = get_engine(url)
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    return engine
