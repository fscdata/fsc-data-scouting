"""store events.event_code_tba without the year

The TBA event key is built as f"{event_year}{event_code_tba}", but every event
had been saved with the year already in its TBA code (e.g. '2026sccha'), which
made the key '20262026sccha' and broke the TBA lookup. This removes the leading
year from stored codes.

Revision ID: d3f8b1c6e2a7
Revises: c7e2a9d41f3b
Create Date: 2026-12-17 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd3f8b1c6e2a7'
down_revision = 'c7e2a9d41f3b'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    events = connection.execute(sa.text(
        'SELECT event_id, event_year, event_code_tba FROM events WHERE event_code_tba IS NOT NULL'
    )).fetchall()
    for event_id, event_year, code in events:
        year = str(event_year)
        new_code = code.strip().lower()
        if new_code.startswith(year):
            new_code = new_code[len(year):]
        if new_code != code:
            print(f' > event {event_id}: TBA code {code!r} -> {new_code!r}')
            connection.execute(
                sa.text('UPDATE events SET event_code_tba = :code WHERE event_id = :event_id'),
                {'code': new_code or None, 'event_id': event_id})


def downgrade():
    # Nothing to undo: codes without the year are what the app expects, and
    # putting the year back would break the TBA lookup again.
    pass
