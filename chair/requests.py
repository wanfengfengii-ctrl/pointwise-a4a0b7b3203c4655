import json
from dataclasses import dataclass

from session.store import BusinessError, encode


@dataclass(frozen=True)
class Interruption:
    room: str
    interruption_id: str
    turn_id: str
    interrupt_request_id: str
    yield_request_id: str | None = None


@dataclass(frozen=True)
class ChairRequest:
    room: str
    request_id: str
    kind: str
    subject: str
    interruption_id: str
    result: dict | None = None

    def require_input(self, kind, subject):
        if (self.kind, self.subject) != (kind, subject):
            raise BusinessError('request_conflict')

    def reply(self):
        if self.result is None:
            return {'status': 'pending', 'room': self.room, 'request_id': self.request_id}
        if 'error' in self.result:
            raise BusinessError(self.result['error'])
        return self.result


def initialize_chair_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS interruptions (
            room TEXT NOT NULL, interruption_id TEXT NOT NULL, turn_id TEXT NOT NULL,
            interrupt_request_id TEXT NOT NULL, yield_request_id TEXT,
            PRIMARY KEY(room, interruption_id), FOREIGN KEY(room, turn_id) REFERENCES turns(room, turn_id)
        );
        CREATE TABLE IF NOT EXISTS chair_requests (
            room TEXT NOT NULL REFERENCES rooms(room), request_id TEXT NOT NULL,
            kind TEXT NOT NULL, subject TEXT NOT NULL, interruption_id TEXT NOT NULL,
            result TEXT, PRIMARY KEY(room, request_id)
        );
    ''')


def get_interruption(db, room, interruption_id):
    row = db.execute(
        'SELECT * FROM interruptions WHERE room = ? AND interruption_id = ?', (room, interruption_id)
    ).fetchone()
    return Interruption(**dict(row)) if row is not None else None


def get_chair_request(db, room, request_id):
    row = db.execute('SELECT * FROM chair_requests WHERE room = ? AND request_id = ?', (room, request_id)).fetchone()
    if row is None:
        return None
    result = json.loads(row['result']) if row['result'] is not None else None
    return ChairRequest(room, request_id, row['kind'], row['subject'], row['interruption_id'], result)


def save_interruption(db, interruption):
    db.execute('''
        INSERT INTO interruptions(room, interruption_id, turn_id, interrupt_request_id, yield_request_id)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(room, interruption_id) DO UPDATE SET yield_request_id = excluded.yield_request_id
    ''', (interruption.room, interruption.interruption_id, interruption.turn_id,
          interruption.interrupt_request_id, interruption.yield_request_id))


def save_chair_request(db, request):
    result = encode(request.result) if request.result is not None else None
    db.execute('''
        INSERT INTO chair_requests(room, request_id, kind, subject, interruption_id, result)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(room, request_id) DO UPDATE SET result = excluded.result
        WHERE chair_requests.result IS NULL
    ''', (request.room, request.request_id, request.kind, request.subject, request.interruption_id, result))


def has_pending_chair_requests(db, room):
    return db.execute(
        'SELECT 1 FROM chair_requests WHERE room = ? AND result IS NULL LIMIT 1', (room,)
    ).fetchone() is not None
