import json
from dataclasses import dataclass

from session.store import BusinessError, encode


@dataclass(frozen=True)
class TurnReceipt:
    room: str
    request_id: str
    kind: str
    subject: str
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


def initialize_turn_receipts(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS turn_receipts (
            room TEXT NOT NULL REFERENCES rooms(room), request_id TEXT NOT NULL,
            kind TEXT NOT NULL, subject TEXT NOT NULL, result TEXT,
            PRIMARY KEY(room, request_id)
        )
    ''')


def get_turn_receipt(db, room, request_id):
    row = db.execute('SELECT * FROM turn_receipts WHERE room = ? AND request_id = ?', (room, request_id)).fetchone()
    if row is None:
        return None
    result = json.loads(row['result']) if row['result'] is not None else None
    return TurnReceipt(room, request_id, row['kind'], row['subject'], result)


def save_turn_receipt(db, receipt):
    result = encode(receipt.result) if receipt.result is not None else None
    db.execute('''
        INSERT INTO turn_receipts(room, request_id, kind, subject, result) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(room, request_id) DO UPDATE SET result = excluded.result
        WHERE turn_receipts.result IS NULL
    ''', (receipt.room, receipt.request_id, receipt.kind, receipt.subject, result))


def has_pending_turn_receipts(db, room):
    return db.execute(
        'SELECT 1 FROM turn_receipts WHERE room = ? AND result IS NULL LIMIT 1', (room,)
    ).fetchone() is not None
