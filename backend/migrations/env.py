"""Alembic migration runtime; uses the same configured database as API/worker."""
from alembic import context
from app.db import engine, Base
from app import models


def online():
    """Apply versioned migrations on a transactional connection using registered application metadata."""
    with engine.connect() as connection:
        context.configure(connection=connection,target_metadata=Base.metadata,compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


online()
