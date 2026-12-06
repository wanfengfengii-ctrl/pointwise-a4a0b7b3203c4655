from dataclasses import replace

from chair.requests import (
    ChairRequest, get_chair_request, get_interruption, save_chair_request, save_interruption,
)
from chair.status import reconcile_chair_request
from output.switching import release_chair, restore_resident
from session.lifecycle import require_open_room
from session.store import BusinessError, control_transaction
from turn.continuation import read_continuation


def yield_interruption(service, room, request_id, interruption_id):
    kind = 'yield'
    with service.control() as db, control_transaction(db):
        request = get_chair_request(db, room, request_id)
        if request is not None:
            request.require_input(kind, interruption_id)
            if request.result is not None:
                return request.reply()
        else:
            require_open_room(db, room)
        interruption = get_interruption(db, room, interruption_id)
        if interruption is None:
            raise BusinessError('unknown_interruption', 404)
        turn = read_continuation(db, room, interruption.turn_id)
        if turn is None:
            raise BusinessError('unknown_turn', 404)
        if request is None:
            if interruption.yield_request_id is not None:
                raise BusinessError('yield_already_requested')
            save_interruption(db, replace(interruption, yield_request_id=request_id))
            save_chair_request(db, ChairRequest(room, request_id, kind, interruption_id, interruption_id))

    service.before_air(room, request_id, 'yield')
    if service.split_yield(room, request_id):
        with service.air() as db:
            release_chair(db, room, request_id, turn.turn_id, interruption_id)
        service.before_air(room, request_id, 'restore')
    with service.air() as db:
        restore_resident(db, room, request_id, turn.turn_id, interruption_id)
    service.after_yield(room, request_id)
    return reconcile_chair_request(service, room, request_id)
