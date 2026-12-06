from dataclasses import replace

from chair.requests import (
    Interruption, get_chair_request, get_interruption, save_chair_request, save_interruption,
)
from output.receipts import get_air_receipt
from session.store import BusinessError, control_transaction
from turn.continuation import settle_continuation, suspend_turn


def status(service, room, request_id):
    return reconcile_chair_request(service, room, request_id)


def reconcile_chair_request(service, room, request_id, observed=None):
    with service.control() as db:
        request = get_chair_request(db, room, request_id)
    if request is None:
        raise BusinessError('unknown_request', 404)
    if request.result is not None:
        return request.reply()
    if observed is None and service.evidence_available(room):
        with service.air() as db:
            observed = get_air_receipt(db, room, request.kind, request_id)
    if observed is None:
        return request.reply()

    with service.control() as db, control_transaction(db):
        request = get_chair_request(db, room, request_id)
        if request.result is None:
            result = _settle(db, request, observed)
            request = replace(request, result=result)
            save_chair_request(db, request)
    return request.reply()


def _settle(db, request, observed):
    if observed.error is not None:
        return {'error': observed.error}
    room = request.room
    interruption_id = request.interruption_id
    if request.kind == 'interrupt':
        turn_id = request.subject
        save_interruption(db, Interruption(room, interruption_id, turn_id, request.request_id))
        suspend_turn(db, room, turn_id, interruption_id, observed.air_id)
    else:
        interruption = get_interruption(db, room, interruption_id)
        turn_id = interruption.turn_id
        if observed.status == 'restored':
            settle_continuation(db, room, turn_id, interruption_id, observed.air_id)
    return {
        'status': observed.status, 'turn_id': turn_id,
        'interruption_id': interruption_id, 'air_id': observed.air_id,
    }
