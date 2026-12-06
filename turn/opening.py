from dataclasses import replace

from output.switching import connect_resident
from session.lifecycle import require_open_room
from session.seats import require_registered_seat
from session.store import control_transaction, scoped_id
from turn.receipts import TurnReceipt, get_turn_receipt, save_turn_receipt
from turn.state import allocate_turn


def start_turn(service, room, request_id, seat_id):
    kind = 'start_turn'
    turn_id = scoped_id('turn', room, request_id)
    with service.control() as db, control_transaction(db):
        receipt = get_turn_receipt(db, room, request_id)
        if receipt is not None:
            receipt.require_input(kind, seat_id)
            if receipt.result is not None:
                return receipt.reply()
        else:
            require_registered_seat(require_open_room(db, room), seat_id)
            save_turn_receipt(db, TurnReceipt(room, request_id, kind, seat_id))

    service.before_air(room, request_id, 'start')
    with service.air() as db:
        observed = connect_resident(db, room, request_id, turn_id)

    with service.control() as db, control_transaction(db):
        receipt = get_turn_receipt(db, room, request_id)
        if receipt.result is None:
            if observed.error is None:
                allocate_turn(db, room, turn_id, seat_id, observed.air_id)
                result = {'status': 'started', 'turn_id': turn_id, 'air_id': observed.air_id}
            else:
                result = {'error': observed.error}
            receipt = replace(receipt, result=result)
            save_turn_receipt(db, receipt)
    return receipt.reply()
