from dataclasses import dataclass


@dataclass(frozen=True)
class Turn:
    room: str
    turn_id: str
    seat_id: str
    state: str
    air_id: int
    interruption_id: str | None


def initialize_turn_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS turns (
            room TEXT NOT NULL REFERENCES rooms(room), turn_id TEXT NOT NULL,
            seat_id TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN ('live', 'suspended', 'ended')),
            air_id INTEGER NOT NULL, interruption_id TEXT,
            PRIMARY KEY(room, turn_id)
        );
        CREATE TABLE IF NOT EXISTS seat_turns (
            room TEXT NOT NULL, seat_id TEXT NOT NULL, turn_id TEXT NOT NULL,
            PRIMARY KEY(room, seat_id), FOREIGN KEY(room, turn_id) REFERENCES turns(room, turn_id)
        );
    ''')


def allocate_turn(db, room, turn_id, seat_id, air_id):
    db.execute(
        "INSERT INTO turns(room, turn_id, seat_id, state, air_id) VALUES (?, ?, ?, 'live', ?)",
        (room, turn_id, seat_id, air_id),
    )
    db.execute('''
        INSERT INTO seat_turns(room, seat_id, turn_id) VALUES (?, ?, ?)
        ON CONFLICT(room, seat_id) DO UPDATE SET turn_id = excluded.turn_id
    ''', (room, seat_id, turn_id))


def get_turn(db, room, turn_id):
    row = db.execute('SELECT * FROM turns WHERE room = ? AND turn_id = ?', (room, turn_id)).fetchone()
    return Turn(**dict(row)) if row is not None else None


def get_current_turn(db, room, seat_id):
    row = db.execute('SELECT turn_id FROM seat_turns WHERE room = ? AND seat_id = ?', (room, seat_id)).fetchone()
    return get_turn(db, room, row['turn_id']) if row is not None else None


def list_turns(db, room):
    rows = db.execute('SELECT * FROM turns WHERE room = ? ORDER BY turn_id', (room,))
    return [Turn(**dict(row)) for row in rows]


def update_turn_state(db, room, turn_id, state, air_id, interruption_id=None):
    turn = get_turn(db, room, turn_id)
    if turn is None or turn.state == 'ended':
        return
    if state != 'ended' and (air_id is None or air_id <= turn.air_id):
        return
    latest_air = turn.air_id if air_id is None else max(air_id, turn.air_id)
    db.execute('''
        UPDATE turns SET state = ?, air_id = ?, interruption_id = ? WHERE room = ? AND turn_id = ?
    ''', (state, latest_air, interruption_id, room, turn_id))
    if state == 'ended':
        current = get_current_turn(db, room, turn.seat_id)
        if current is not None and current.turn_id == turn_id:
            db.execute('DELETE FROM seat_turns WHERE room = ? AND seat_id = ?', (room, turn.seat_id))
