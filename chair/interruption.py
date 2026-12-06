from chair.requests import ChairRequest, get_chair_request, save_chair_request
from chair.status import reconcile_chair_request
from output.switching import switch_to_chair
from session.lifecycle import require_open_room
from session.store import BusinessError, control_transaction, scoped_id
from turn.state import get_turn


def interrupt(service, room, request_id, turn_id):
    kind = 'interrupt'
    interruption_id = scoped_id('interrupt', room, request_id)
    with service.control() as db, control_transaction(db):
        request = get_chair_request(db, room, request_id)
        if request is not None:
            request.require_input(kind, turn_id)
            if request.result is not None:
                return request.reply()
        else:
            require_open_room(db, room)
            if get_turn(db, room, turn_id) is None:
                raise BusinessError('unknown_turn', 404)
            save_chair_request(db, ChairRequest(room, request_id, kind, turn_id, interruption_id))

    with service.air() as db:
        observed = switch_to_chair(db, room, request_id, turn_id, interruption_id)
    return reconcile_chair_request(service, room, request_id, observed)
