import json
from dataclasses import dataclass

from session.store import encode


@dataclass(frozen=True)
class ClosedRecord:
    room: str
    record_id: str
    request_id: str
    body: dict


def initialize_record_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS closed_records (
            room TEXT NOT NULL REFERENCES rooms(room), record_id TEXT NOT NULL UNIQUE,
            request_id TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(room, request_id)
        )
    ''')


def _from_row(row):
    if row is None:
        return None
    return ClosedRecord(row['room'], row['record_id'], row['request_id'], json.loads(row['body']))


def find_seal_receipt(db, room, request_id):
    row = db.execute('SELECT * FROM closed_records WHERE room = ? AND request_id = ?', (room, request_id)).fetchone()
    return _from_row(row)


def save_closed_record(db, record):
    db.execute('''
        INSERT INTO closed_records(room, record_id, request_id, body) VALUES (?, ?, ?, ?)
    ''', (record.room, record.record_id, record.request_id, encode(record.body)))


def get_closed_record(db, room, record_id):
    row = db.execute('SELECT * FROM closed_records WHERE room = ? AND record_id = ?', (room, record_id)).fetchone()
    return _from_row(row)
