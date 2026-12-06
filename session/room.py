import json
from dataclasses import asdict, dataclass

from session.agenda import Agenda, normalize_agenda
from session.seats import Seat, normalize_seats
from session.store import BusinessError, control_transaction, encode


@dataclass(frozen=True)
class Room:
    room: str
    agenda: Agenda
    seats: tuple[Seat, ...]
    state: str

    def view(self):
        return {
            'room': self.room,
            'agenda': self.agenda.title,
            'seats': [asdict(seat) for seat in self.seats],
            'status': self.state,
        }


def get_room(db, room):
    row = db.execute('SELECT * FROM rooms WHERE room = ?', (room,)).fetchone()
    if row is None:
        raise BusinessError('unknown_room', 404)
    seats = tuple(Seat(**value) for value in json.loads(row['seats']))
    return Room(room, Agenda(row['agenda']), seats, row['state'])


def open_room(service, room, request_id, agenda, seats):
    original = encode({'room': room, 'agenda': agenda, 'seats': seats})
    with service.control() as db, control_transaction(db):
        receipt = db.execute(
            'SELECT input, result FROM open_receipts WHERE request_id = ?', (request_id,)
        ).fetchone()
        if receipt is not None:
            if receipt['input'] != original:
                raise BusinessError('request_conflict')
            return json.loads(receipt['result'])
        registration = Room(room, normalize_agenda(agenda), normalize_seats(seats), 'open')
        if db.execute('SELECT 1 FROM rooms WHERE room = ?', (room,)).fetchone():
            raise BusinessError('room_already_registered')
        result = registration.view()
        db.execute(
            'INSERT INTO rooms(room, agenda, seats, state) VALUES (?, ?, ?, ?)',
            (room, registration.agenda.title, encode(result['seats']), registration.state),
        )
        db.execute(
            'INSERT INTO open_receipts(request_id, room, input, result) VALUES (?, ?, ?, ?)',
            (request_id, room, original, encode(result)),
        )
        return result
