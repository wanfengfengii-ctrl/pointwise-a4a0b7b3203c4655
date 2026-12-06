from dataclasses import replace

from output.topic import apply_retopic
from session.agenda import normalize_agenda
from session.lifecycle import require_open_room
from session.store import BusinessError, control_transaction, identifier
from turn.retopic_receipts import RetopicReceipt, get_retopic_receipt, save_retopic_receipt
from turn.state import get_turn


def retopic(service, room, request_id, turn_id, topic):
    identifier(turn_id, 'turn_id', 256)
    identifier(request_id, 'request_id')
    normalize_agenda(topic)
    with service.control() as db, control_transaction(db):
        receipt = get_retopic_receipt(db, room, request_id)
        if receipt is not None:
            receipt.require_input(turn_id, topic)
            if receipt.result is not None:
                return receipt.reply()
        else:
            require_open_room(db, room)
            turn = get_turn(db, room, turn_id)
            if turn is None:
                raise BusinessError('unknown_turn', 404)
            if turn.state == 'ended':
                raise BusinessError('turn_ended')
            save_retopic_receipt(db, RetopicReceipt(room, request_id, turn_id, topic))

    service.before_air(room, request_id, 'retopic')
    with service.air() as db:
        if service.evidence_available(room):
            observed = apply_retopic(db, room, request_id, turn_id, topic)
        else:
            observed = None

    if observed is None:
        return {'status': 'pending', 'room': room, 'request_id': request_id}
    if observed.status == 'conflict':
        raise BusinessError('request_conflict')
    if observed.status == 'rejected':
        # The turn ended after the control check; the air store is the final
        # ordering authority and leaves no boundary for this request.
        with service.control() as db, control_transaction(db):
            receipt = get_retopic_receipt(db, room, request_id)
            if receipt is not None and receipt.result is None:
                save_retopic_receipt(db, replace(receipt, result={'error': observed.error}))
        raise BusinessError(observed.error)

    result = {
        'status': 'applied', 'room': room, 'request_id': request_id,
        'turn_id': turn_id, 'topic': topic, 'boundary': observed.boundary,
    }
    with service.control() as db, control_transaction(db):
        receipt = get_retopic_receipt(db, room, request_id)
        if receipt is not None and receipt.result is None:
            save_retopic_receipt(db, replace(receipt, result=result))
        receipt = get_retopic_receipt(db, room, request_id)
    return receipt.reply()
