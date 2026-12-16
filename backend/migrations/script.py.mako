"""${message}"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade():
    """Apply this immutable migration to the configured database."""
    ${upgrades if upgrades else "pass"}


def downgrade():
    """Reverse this migration; requires an explicit operator backup/approval for data loss."""
    ${downgrades if downgrades else "pass"}
