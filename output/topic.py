from dataclasses import dataclass

from output.airlog import latest_coordinate
from output.store import air_transaction


@dataclass(frozen=True)
class TopicChange:
    room: str
    request_id: str
    turn_id: str
    topic: str
    boundary: int


@dataclass(frozen=True)
class TopicChangeResult:
    status: str
    boundary: int | None = None
    topic: str | None = None
    error: str | None = None


def _read_change(row):
    return TopicChange(row['room'], row['request_id'], row['turn_id'], row['topic'], row['boundary'])


def get_topic_change(db, room, request_id):
    row = db.execute(
        'SELECT * FROM topic_changes WHERE room = ? AND request_id = ?', (room, request_id)
    ).fetchone()
    return _read_change(row) if row is not None else None


def list_topic_changes(db, room):
    rows = db.execute('SELECT * FROM topic_changes WHERE room = ? ORDER BY boundary', (room,))
    return [_read_change(row) for row in rows]


def latest_change_for_turn(db, room, turn_id):
    row = db.execute('''
        SELECT * FROM topic_changes WHERE room = ? AND turn_id = ?
        ORDER BY boundary DESC LIMIT 1
    ''', (room, turn_id)).fetchone()
    return _read_change(row) if row is not None else None


def _is_retired(db, room, turn_id):
    return db.execute(
        'SELECT 1 FROM retired_turns WHERE room = ? AND turn_id = ?', (room, turn_id)
    ).fetchone() is not None


def apply_retopic(db, room, request_id, turn_id, topic):
    """Idempotent air-side retopic; callers already validated identifiers and room state."""
    with air_transaction(db):
        existing = get_topic_change(db, room, request_id)
        if existing is not None:
            if (existing.turn_id, existing.topic) != (turn_id, topic):
                return TopicChangeResult('conflict', error='request_conflict')
            return TopicChangeResult('applied', existing.boundary, existing.topic)
        if _is_retired(db, room, turn_id):
            return TopicChangeResult('rejected', error='turn_ended')
        boundary = latest_coordinate(db, room) + 1
        db.execute('''
            INSERT INTO topic_changes(room, request_id, turn_id, topic, boundary)
            VALUES (?, ?, ?, ?, ?)
        ''', (room, request_id, turn_id, topic, boundary))
        return TopicChangeResult('applied', boundary, topic)


def topic_origin(change):
    return {'kind': 'retopic', 'request_id': change.request_id, 'boundary': change.boundary}


def current_topic(db, room, source, agenda):
    """Topic actually audible for the current source; None while the room is silent."""
    if source is None:
        return None, None
    if source.kind == 'chair':
        return agenda, {'kind': 'agenda'}
    change = latest_change_for_turn(db, room, source.source_id)
    if change is None:
        return agenda, {'kind': 'agenda'}
    return change.topic, topic_origin(change)
