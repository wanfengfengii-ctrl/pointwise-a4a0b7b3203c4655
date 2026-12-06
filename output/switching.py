from output.airlog import append_air_action, latest_air_id
from output.receipts import AirReceipt, get_air_receipt, save_air_receipt
from output.routing import SoundSource, get_source, replace_source
from output.store import air_transaction


def _switch(db, room, kind, request_id, before, after, turn_id, interruption_id=None):
    replace_source(db, room, before, after)
    return append_air_action(db, room, kind, request_id, before, after, turn_id, interruption_id)


def _retired(db, room, turn_id):
    return db.execute(
        'SELECT 1 FROM retired_turns WHERE room = ? AND turn_id = ?', (room, turn_id)
    ).fetchone() is not None


def connect_resident(db, room, request_id, turn_id):
    kind = 'start_turn'
    with air_transaction(db):
        receipt = get_air_receipt(db, room, kind, request_id)
        if receipt is not None:
            return receipt
        if get_source(db, room) is not None:
            return save_air_receipt(db, AirReceipt(room, kind, request_id, 'rejected', error='source_busy'))
        after = SoundSource('resident', turn_id)
        air_id = _switch(db, room, kind, request_id, None, after, turn_id)
        return save_air_receipt(db, AirReceipt(room, kind, request_id, 'started', air_id))


def disconnect_resident(db, room, request_id, turn_id):
    kind = 'end_turn'
    with air_transaction(db):
        receipt = get_air_receipt(db, room, kind, request_id)
        if receipt is not None:
            return receipt
        db.execute('INSERT OR IGNORE INTO retired_turns(room, turn_id) VALUES (?, ?)', (room, turn_id))
        before = SoundSource('resident', turn_id)
        air_id = None
        if get_source(db, room) == before:
            air_id = _switch(db, room, kind, request_id, before, None, turn_id)
        return save_air_receipt(db, AirReceipt(room, kind, request_id, 'ended', air_id))


def switch_to_chair(db, room, request_id, turn_id, interruption_id):
    kind = 'interrupt'
    with air_transaction(db):
        receipt = get_air_receipt(db, room, kind, request_id)
        if receipt is not None:
            return receipt
        before = SoundSource('resident', turn_id)
        if get_source(db, room) != before:
            return save_air_receipt(db, AirReceipt(room, kind, request_id, 'rejected', error='turn_not_on_air'))
        after = SoundSource('chair', interruption_id)
        air_id = _switch(db, room, kind, request_id, before, after, turn_id, interruption_id)
        return save_air_receipt(db, AirReceipt(room, kind, request_id, 'interrupted', air_id))


def _release(db, room, request_id, turn_id, interruption_id):
    kind = 'release'
    receipt = get_air_receipt(db, room, kind, request_id)
    if receipt is not None:
        return receipt
    host = SoundSource('chair', interruption_id)
    air_id = None
    if get_source(db, room) == host:
        air_id = _switch(db, room, kind, request_id, host, None, turn_id, interruption_id)
    return save_air_receipt(db, AirReceipt(room, kind, request_id, 'released', air_id))


def release_chair(db, room, request_id, turn_id, interruption_id):
    with air_transaction(db):
        if get_air_receipt(db, room, 'yield', request_id) is None:
            _release(db, room, request_id, turn_id, interruption_id)


def _owns_silence(db, room, request_id):
    release = get_air_receipt(db, room, 'release', request_id)
    return release is not None and release.air_id == latest_air_id(db, room)


def restore_resident(db, room, request_id, turn_id, interruption_id):
    with air_transaction(db):
        receipt = get_air_receipt(db, room, 'yield', request_id)
        if receipt is not None:
            return receipt
        before = get_source(db, room)
        host_is_live = before == SoundSource('chair', interruption_id)
        released_to_silence = before is None and _owns_silence(db, room, request_id)
        if (host_is_live or released_to_silence) and not _retired(db, room, turn_id):
            source = SoundSource('resident', turn_id)
            air_id = _switch(db, room, 'restore', request_id, before, source, turn_id, interruption_id)
            return save_air_receipt(db, AirReceipt(room, 'yield', request_id, 'restored', air_id))
        if host_is_live:
            _release(db, room, request_id, turn_id, interruption_id)
        return save_air_receipt(db, AirReceipt(room, 'yield', request_id, 'not_restored'))
