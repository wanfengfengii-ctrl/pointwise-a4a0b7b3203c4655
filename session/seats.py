from dataclasses import dataclass

from session.store import BusinessError, identifier


@dataclass(frozen=True)
class Seat:
    seat_id: str
    name: str


def normalize_seats(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 64:
        raise BusinessError('invalid_seats', 400)
    seats = []
    seen = set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {'seat_id', 'name'}:
            raise BusinessError('invalid_seat', 400)
        seat = Seat(identifier(entry['seat_id'], 'seat_id'), identifier(entry['name'], 'name'))
        if seat.seat_id in seen:
            raise BusinessError('duplicate_seat')
        seen.add(seat.seat_id)
        seats.append(seat)
    return tuple(seats)


def require_registered_seat(room, seat_id):
    for seat in room.seats:
        if seat.seat_id == seat_id:
            return seat
    raise BusinessError('seat_not_registered')
