import sqlite3
from contextlib import contextmanager


@contextmanager
def open_air_store(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        yield db
    finally:
        db.close()


def initialize_air_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS sound_sources (
            room TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('resident', 'chair')),
            source_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS air_actions (
            room TEXT NOT NULL, air_id INTEGER NOT NULL, kind TEXT NOT NULL, request_id TEXT NOT NULL,
            before_kind TEXT, before_id TEXT, after_kind TEXT, after_id TEXT,
            turn_id TEXT NOT NULL, interruption_id TEXT, PRIMARY KEY(room, air_id)
        );
        CREATE TABLE IF NOT EXISTS air_receipts (
            room TEXT NOT NULL, kind TEXT NOT NULL, request_id TEXT NOT NULL,
            status TEXT NOT NULL, air_id INTEGER, error TEXT,
            PRIMARY KEY(room, kind, request_id),
            FOREIGN KEY(room, air_id) REFERENCES air_actions(room, air_id)
        );
        CREATE TABLE IF NOT EXISTS retired_turns (
            room TEXT NOT NULL, turn_id TEXT NOT NULL, PRIMARY KEY(room, turn_id)
        );
        CREATE TABLE IF NOT EXISTS topic_changes (
            room TEXT NOT NULL, request_id TEXT NOT NULL, turn_id TEXT NOT NULL,
            topic TEXT NOT NULL, boundary INTEGER NOT NULL,
            PRIMARY KEY(room, request_id), UNIQUE(room, boundary)
        );
    ''')


@contextmanager
def air_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
