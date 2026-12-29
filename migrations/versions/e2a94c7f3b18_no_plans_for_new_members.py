"""no plans for new members: everyone is offered the same plans

Revision ID: e2a94c7f3b18
Revises: c5d27e9b1a40
Create Date: 2026-12-29 05:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e2a94c7f3b18'
down_revision: Union[str, Sequence[str], None] = 'c5d27e9b1a40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

plans = sa.table('plans', sa.column('id', sa.Integer), sa.column('gym_id', sa.Integer), sa.column('off_peak', sa.Boolean),
                 sa.column('duration_days', sa.Integer), sa.column('new_members_only', sa.Boolean))


def take_out(connection) -> int:
    """Deletes the plans for new members. Whoever has one, or was offered one, goes to the gym's regular plan closest
    in length. A gym with no other plan keeps it, as a regular plan."""
    taken_out = 0
    for old in connection.execute(sa.select(plans).where(plans.c.new_members_only)).all():
        others = connection.execute(sa.select(plans).where(plans.c.gym_id == old.gym_id, ~plans.c.new_members_only)).all()
        if not others:
            continue
        new = min(others, key=lambda p: (p.off_peak != old.off_peak, abs(p.duration_days - old.duration_days), p.id))
        for name in ('members', 'offers'):
            t = sa.table(name, sa.column('plan_id', sa.Integer))
            connection.execute(t.update().where(t.c.plan_id == old.id).values(plan_id=new.id))
        connection.execute(plans.delete().where(plans.c.id == old.id))
        taken_out += 1
    return taken_out


def upgrade() -> None:
    """Upgrade schema."""
    take_out(op.get_bind())
    with op.batch_alter_table('plans', schema=None) as batch_op:
        batch_op.drop_column('new_members_only')


def downgrade() -> None:
    """Downgrade schema. The deleted plans don't come back."""
    with op.batch_alter_table('plans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('new_members_only', sa.Boolean(), server_default=sa.false(), nullable=False))
