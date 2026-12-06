from dataclasses import dataclass


@dataclass(frozen=True)
class AirReceipt:
    room: str
    kind: str
    request_id: str
    status: str
    air_id: int | None = None
    error: str | None = None


def get_air_receipt(db, room, kind, request_id):
    row = db.execute('''
        SELECT * FROM air_receipts WHERE room = ? AND kind = ? AND request_id = ?
    ''', (room, kind, request_id)).fetchone()
    return AirReceipt(**dict(row)) if row is not None else None


def save_air_receipt(db, receipt):
    db.execute('''
        INSERT INTO air_receipts(room, kind, request_id, status, air_id, error) VALUES (?, ?, ?, ?, ?, ?)
    ''', (receipt.room, receipt.kind, receipt.request_id, receipt.status, receipt.air_id, receipt.error))
    return receipt
