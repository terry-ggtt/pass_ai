"""Fence sparse and dense reads with the revision that finished indexing."""
from alembic import op
import sqlalchemy as sa

revision = '1d0bb71891bc'
down_revision = '0c0faabb0172'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('documents',sa.Column('indexed_revision',sa.Integer(),nullable=True))
    op.execute("UPDATE documents SET indexed_revision = revision WHERE state = 'ready'")


def downgrade():
    op.drop_column('documents','indexed_revision')
