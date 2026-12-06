from record.repository import get_closed_record
from session.store import BusinessError


def read_record(service, room, record_id):
    with service.control() as db:
        record = get_closed_record(db, room, record_id)
    if record is None:
        raise BusinessError('unknown_record', 404)
    return record.body
