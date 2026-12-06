from dataclasses import replace

from output.receipts import get_air_receipt
from output.switching import disconnect_resident
from session.lifecycle import require_open_room
from session.store import BusinessError, control_transaction
from turn.continuation import read_continuation, revoke_continuation
from turn.receipts import TurnReceipt, get_turn_receipt, save_turn_receipt


def end_turn(service, room, request_id, turn_id):
    kind = 'end_turn'
    with service.control() as db, control_transaction(db):
        receipt = get_turn_receipt(db, room, request_id)
        if receipt is not None:
            receipt.require_input(kind, turn_id)
            if receipt.result is not None:
                return receipt.reply()
        else:
            require_open_room(db, room)
            if read_continuation(db, room, turn_id) is None:
                raise BusinessError('unknown_turn', 404)
            receipt = TurnReceipt(room, request_id, kind, turn_id)
            save_turn_receipt(db, receipt)

    with service.air() as db:
        disconnect_resident(db, room, request_id, turn_id)
        observed = get_air_receipt(db, room, kind, request_id) if service.evidence_available(room) else None

    with service.control() as db, control_transaction(db):
        receipt = get_turn_receipt(db, room, request_id)
        if receipt.result is None and observed is not None:
            revoke_continuation(db, room, turn_id, observed)
            result = {'status': 'ended', 'turn_id': turn_id, 'air_id': observed.air_id}
            receipt = replace(receipt, result=result)
            save_turn_receipt(db, receipt)
    return receipt.reply()
