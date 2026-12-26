"""plan descriptions: what each plan includes, for members who ask the agent

Revision ID: 4057d5e74e3c
Revises: f26c69eabec8
Create Date: 2026-12-25 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4057d5e74e3c'
down_revision: Union[str, Sequence[str], None] = 'f26c69eabec8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Gyms that already have the starter plans get the same example texts a new gym starts with.
# A copy on purpose: this must keep doing the same thing when app/gyms.py changes.
INSIDE = ("There are dumbbells, barbells, squat racks, weight machines, treadmills and cycles. A trainer is on the floor "
          "to help with your form and your workout plan. Lockers and drinking water are included.")
ANY_TIME = f"Full use of the gym at any time it is open. {INSIDE}"
EXAMPLES = {
    "Off-peak Monthly": "Good for students and anyone with a flexible day. Full use of the gym, but only in the quieter "
                        f"hours, so there is usually less waiting. {INSIDE}",
    "Monthly": f"Good if you like to pay month by month, or your plans change often. {ANY_TIME}",
    "Quarterly": f"Good for keeping a steady routine, with one payment instead of three. {ANY_TIME}",
    "Half-yearly": f"Good for working towards a goal, with one payment instead of six. {ANY_TIME}",
    "Yearly": f"Good for regulars, with one payment and no renewals to think about until next year. {ANY_TIME}",
}


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('plans', schema=None) as batch_op:
        # The server default lets the version of the app that doesn't know this column keep adding plans
        batch_op.add_column(sa.Column('description', sa.Text(), server_default='', nullable=False))
    plans = sa.table('plans', sa.column('name', sa.String), sa.column('description', sa.Text))
    for name, text in EXAMPLES.items():
        op.execute(plans.update().where(plans.c.name == name).values(description=text))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('plans', schema=None) as batch_op:
        batch_op.drop_column('description')
