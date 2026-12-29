"""no inbound_messages table: WhatsApp replies are acted on, not kept

Revision ID: a7d31f5c9e20
Revises: e2a94c7f3b18
Create Date: 2026-12-29 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7d31f5c9e20'
down_revision: Union[str, Sequence[str], None] = 'e2a94c7f3b18'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_table('inbound_messages')  # its index and keys go with it


def downgrade() -> None:
    """Downgrade schema. The table comes back empty."""
    op.create_table('inbound_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('gym_id', sa.Integer(), nullable=True),
    sa.Column('channel', sa.String(), nullable=False),
    sa.Column('provider_id', sa.String(length=200), nullable=False),
    sa.Column('member_id', sa.Integer(), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['gym_id'], ['gyms.id'], name=op.f('fk_inbound_messages_gym_id_gyms')),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], name=op.f('fk_inbound_messages_member_id_members')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_inbound_messages')),
    sa.UniqueConstraint('channel', 'provider_id', name=op.f('uq_inbound_messages_channel_provider_id'))
    )
    op.create_index(op.f('ix_inbound_messages_gym_id'), 'inbound_messages', ['gym_id'], unique=False)
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE inbound_messages ENABLE ROW LEVEL SECURITY")
