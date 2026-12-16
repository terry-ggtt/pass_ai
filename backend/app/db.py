"""SQLAlchemy session boundary shared by API and workers."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings


class Base(DeclarativeBase):
    """Base for versioned relational models."""


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    """Yield a request session; close and roll back uncommitted work on exit."""
    with SessionLocal() as db:
        yield db
