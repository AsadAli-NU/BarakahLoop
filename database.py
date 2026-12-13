"""Database connection (SQLite file next to the code)."""
import os
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

# DATABASE_URL lets tests use a separate database file.
DB_FILE = Path(__file__).resolve().parent / "barakahloop.db"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DB_FILE.as_posix()}")

# check_same_thread=False: FastAPI may use the connection from different threads.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


def create_tables():
    import models  # noqa: F401  (registers the tables)
    SQLModel.metadata.create_all(engine)


def drop_tables():
    import models  # noqa: F401
    SQLModel.metadata.drop_all(engine)


def get_session():
    """FastAPI dependency: one database session per request."""
    with Session(engine) as session:
        yield session
