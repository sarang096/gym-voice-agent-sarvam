"""plans for new members: only for someone's first plan at the gym

Revision ID: 8b1f0c6d2a97
Revises: 4057d5e74e3c
Create Date: 2026-12-25 20:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8b1f0c6d2a97'
down_revision: Union[str, Sequence[str], None] = '4057d5e74e3c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

plans = sa.table('plans', sa.column('id', sa.Integer), sa.column('gym_id', sa.Integer), sa.column('name', sa.String),
                 sa.column('price', sa.Integer), sa.column('duration_days', sa.Integer), sa.column('off_peak', sa.Boolean),
                 sa.column('max_discount_pct', sa.Integer), sa.column('description', sa.Text),
                 sa.column('new_members_only', sa.Boolean))
# The same starter plan a new gym gets. A copy on purpose: this must keep doing the same thing when app/gyms.py changes.
STARTER = {
    'name': "New Member Monthly", 'price': 1500, 'duration_days': 30, 'off_peak': False, 'max_discount_pct': 0,
    'description': "A lower price for your first month, to see if the gym suits you. A trainer shows you around on your "
                   "first day. Full use of the gym at any time it is open. There are dumbbells, barbells, squat racks, "
                   "weight machines, treadmills and cycles. A trainer is on the floor to help with your form and your "
                   "workout plan. Lockers and drinking water are included.",
    'new_members_only': True,
}


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('plans', schema=None) as batch_op:
        # The server default lets the version of the app that doesn't know this column keep adding plans
        batch_op.add_column(sa.Column('new_members_only', sa.Boolean(), server_default=sa.false(), nullable=False))
    # Only gyms still on the starter prices get it: next to other prices, ₹1500 could be a bad deal
    have_it = sa.select(plans.c.gym_id).where(plans.c.name == STARTER['name'])
    gyms = sa.select(plans.c.gym_id, *(sa.literal(v, plans.c[k].type) for k, v in STARTER.items())).where(
        plans.c.name == "Monthly", plans.c.price == 1800, plans.c.gym_id.not_in(have_it))
    op.execute(plans.insert().from_select(['gym_id', *STARTER], gyms))


def downgrade() -> None:
    """Downgrade schema."""
    # Without the column these would be offered to every member, so the ones nobody has are taken out
    used = lambda table: sa.select(sa.column('plan_id')).select_from(sa.table(table, sa.column('plan_id'))).where(
        sa.column('plan_id').is_not(None))
    op.execute(plans.delete().where(plans.c.new_members_only, plans.c.id.not_in(used('members')),
                                    plans.c.id.not_in(used('offers'))))
    with op.batch_alter_table('plans', schema=None) as batch_op:
        batch_op.drop_column('new_members_only')
