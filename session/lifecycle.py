from session.room import get_room
from session.store import BusinessError


def require_open_room(db, room):
    registration = get_room(db, room)
    if registration.state != 'open':
        raise BusinessError('room_closed')
    return registration


def close_room(db, room):
    result = db.execute("UPDATE rooms SET state = 'closed' WHERE room = ? AND state = 'open'", (room,))
    if result.rowcount != 1:
        raise BusinessError('room_closed')
