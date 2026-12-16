"""Index live document scopes and per-course stage accounting. No source rewrite."""
from alembic import op
import sqlalchemy as sa

revision = '0c0faabb0172'
down_revision = '96d0697ec7b2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_documents_ready_revision','documents',['course_id','id','revision'],
                    postgresql_where=sa.text("state = 'ready'"))
    op.create_index('ix_calls_course_time','model_calls',['course_id','created_at'])


def downgrade():
    op.drop_index('ix_calls_course_time',table_name='model_calls')
    op.drop_index('ix_documents_ready_revision',table_name='documents')
