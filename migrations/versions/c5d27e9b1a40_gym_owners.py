"""rename gym_users to gym_owners: every login in it is a gym's owner

Revision ID: c5d27e9b1a40
Revises: 8b1f0c6d2a97
Create Date: 2026-12-27 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'c5d27e9b1a40'
down_revision: Union[str, Sequence[str], None] = '8b1f0c6d2a97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def rename(old: str, new: str) -> None:
    op.rename_table(old, new)  # keeps the rows, and Row Level Security stays on
    # The key, link and index have the table's name in theirs
    with op.batch_alter_table(new, schema=None) as batch_op:
        batch_op.drop_index(batch_op.f(f'ix_{old}_gym_id'))
        batch_op.drop_constraint(batch_op.f(f'fk_{old}_gym_id_gyms'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f(f'pk_{old}'), type_='primary')
        batch_op.create_primary_key(batch_op.f(f'pk_{new}'), ['user_id'])
        batch_op.create_foreign_key(batch_op.f(f'fk_{new}_gym_id_gyms'), 'gyms', ['gym_id'], ['id'])
        batch_op.create_index(batch_op.f(f'ix_{new}_gym_id'), ['gym_id'], unique=False)


def upgrade() -> None:
    """Upgrade schema."""
    rename('gym_users', 'gym_owners')


def downgrade() -> None:
    """Downgrade schema."""
    rename('gym_owners', 'gym_users')
