from dataclasses import dataclass


@dataclass(frozen=True)
class SoundSource:
    kind: str
    source_id: str


def get_source(db, room):
    row = db.execute('SELECT kind, source_id FROM sound_sources WHERE room = ?', (room,)).fetchone()
    return SoundSource(row['kind'], row['source_id']) if row is not None else None


def replace_source(db, room, expected, next_source):
    if get_source(db, room) != expected:
        raise ValueError('the source changed before the switch')
    if next_source is None:
        db.execute('DELETE FROM sound_sources WHERE room = ?', (room,))
    else:
        db.execute('''
            INSERT INTO sound_sources(room, kind, source_id) VALUES (?, ?, ?)
            ON CONFLICT(room) DO UPDATE SET kind = excluded.kind, source_id = excluded.source_id
        ''', (room, next_source.kind, next_source.source_id))
