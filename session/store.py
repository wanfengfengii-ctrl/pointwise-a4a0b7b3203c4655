import json
import sqlite3
from contextlib import contextmanager


class BusinessError(Exception):
    def __init__(self, code, http_status=409):
        super().__init__(code)
        self.code = code
        self.http_status = http_status


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def identifier(value, field, limit=96):
    if not isinstance(value, str) or not value or len(value) > limit:
        raise BusinessError(f'invalid_{field}', 400)
    if value != value.strip() or not value.isprintable():
        raise BusinessError(f'invalid_{field}', 400)
    return value


def scoped_id(kind, room, request_id):
    return f'{kind}:{len(room)}:{room}:{request_id}'


@contextmanager
def open_control_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


def initialize_room_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS rooms (
            room TEXT PRIMARY KEY, agenda TEXT NOT NULL, seats TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('open', 'closed'))
        );
        CREATE TABLE IF NOT EXISTS open_receipts (
            request_id TEXT PRIMARY KEY, room TEXT NOT NULL REFERENCES rooms(room),
            input TEXT NOT NULL, result TEXT NOT NULL
        );
    ''')


@contextmanager
def control_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
