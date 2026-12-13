import os
import sys
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base


def get_app_base_dir() -> Path:
    """Writable directory next to the executable (PyInstaller) or project root (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_dir() -> Path:
    """Read-only bundled resources directory (PyInstaller _MEIPASS) or project root (source)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


DATA_DIR = Path(os.environ.get("SWIMMATRIC_DATA_DIR", get_app_base_dir() / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR = DATA_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("SWIMMATRIC_DB_PATH", DATA_DIR / "swimmatric.db"))
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_size=16,
    max_overflow=32,
    pool_timeout=30,
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from sqlalchemy import text
    from backend import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    # Lightweight additive SQLite schema migration for existing databases
    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(lane_assignments)")).fetchall()}
        if "reaction_time_ms" not in cols:
            conn.execute(text("ALTER TABLE lane_assignments ADD COLUMN reaction_time_ms INTEGER"))
        if "reaction_time_str" not in cols:
            conn.execute(text("ALTER TABLE lane_assignments ADD COLUMN reaction_time_str VARCHAR(20) DEFAULT ''"))
        if "splits_json" not in cols:
            conn.execute(text("ALTER TABLE lane_assignments ADD COLUMN splits_json TEXT DEFAULT '[]'"))
        if "watches_json" not in cols:
            conn.execute(text("ALTER TABLE lane_assignments ADD COLUMN watches_json TEXT DEFAULT '[]'"))
