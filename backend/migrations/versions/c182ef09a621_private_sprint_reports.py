"""Private evidence-bound sprint reports; existing analyses remain compatible."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'c182ef09a621'
down_revision = 'ebaf9aa9bfa7'
branch_labels = None
depends_on = None


def upgrade():
    """Create private report storage and course/latest indexes; existing data is not rewritten."""
    op.create_table('sprint_reports',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('course_id',sa.String(36),sa.ForeignKey('courses.id'),nullable=False),
        sa.Column('input_version',sa.Integer(),nullable=False),
        sa.Column('input_fingerprint',sa.String(64),nullable=False),
        sa.Column('payload',sa.JSON().with_variant(postgresql.JSONB(),'postgresql'),nullable=False))
    op.create_index('ix_sprint_reports_course_id','sprint_reports',['course_id'])
    op.create_index('ix_sprint_reports_course_created','sprint_reports',['course_id','created_at'])


def downgrade():
    """Drop this feature's reports only; operator must explicitly authorize loss before running downgrade."""
    op.drop_table('sprint_reports')
