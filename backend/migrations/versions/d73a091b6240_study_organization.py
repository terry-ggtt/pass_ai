"""Reversible course organization, independent of source question storage."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision='d73a091b6240'
down_revision='c182ef09a621'
branch_labels=None
depends_on=None


def upgrade():
    """Add organization metadata only; preserve every existing course, point and question."""
    op.create_table('study_organizations',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('course_id',sa.String(36),sa.ForeignKey('courses.id'),nullable=False,unique=True),
        sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('payload',sa.JSON().with_variant(postgresql.JSONB(),'postgresql'),nullable=False))


def downgrade():
    """Remove only organization metadata when explicitly rolling back this migration."""
    op.drop_table('study_organizations')
