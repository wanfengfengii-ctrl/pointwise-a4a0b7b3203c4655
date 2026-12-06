import json
from dataclasses import dataclass

from session.store import BusinessError, encode


@dataclass(frozen=True)
class RetopicReceipt:
    room: str
    request_id: str
    turn_id: str
    topic: str
    result: dict | None = None

    def require_input(self, turn_id, topic):
        if (self.turn_id, self.topic) != (turn_id, topic):
            raise BusinessError('request_conflict')

    def reply(self):
        if self.result is None:
            return {'status': 'pending', 'room': self.room, 'request_id': self.request_id}
        if 'error' in self.result:
            raise BusinessError(self.result['error'])
        return self.result


def initialize_retopic_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS retopic_receipts (
            room TEXT NOT NULL REFERENCES rooms(room), request_id TEXT NOT NULL,
            turn_id TEXT NOT NULL, topic TEXT NOT NULL, result TEXT,
            PRIMARY KEY(room, request_id)
        )
    ''')


def get_retopic_receipt(db, room, request_id):
    row = db.execute(
        'SELECT * FROM retopic_receipts WHERE room = ? AND request_id = ?', (room, request_id)
    ).fetchone()
    if row is None:
        return None
    result = json.loads(row['result']) if row['result'] is not None else None
    return RetopicReceipt(room, request_id, row['turn_id'], row['topic'], result)


def save_retopic_receipt(db, receipt):
    result = encode(receipt.result) if receipt.result is not None else None
    db.execute('''
        INSERT INTO retopic_receipts(room, request_id, turn_id, topic, result)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(room, request_id) DO UPDATE SET result = excluded.result
        WHERE retopic_receipts.result IS NULL
    ''', (receipt.room, receipt.request_id, receipt.turn_id, receipt.topic, result))


def has_pending_retopic_receipts(db, room):
    return db.execute(
        'SELECT 1 FROM retopic_receipts WHERE room = ? AND result IS NULL LIMIT 1', (room,)
    ).fetchone() is not None
