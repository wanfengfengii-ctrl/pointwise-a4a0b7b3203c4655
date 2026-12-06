from turn.state import get_turn, update_turn_state


def suspend_turn(db, room, turn_id, interruption_id, air_id):
    update_turn_state(db, room, turn_id, 'suspended', air_id, interruption_id)


def read_continuation(db, room, turn_id):
    return get_turn(db, room, turn_id)


def settle_continuation(db, room, turn_id, interruption_id, air_id):
    if air_id is None:
        return
    turn = read_continuation(db, room, turn_id)
    if turn is not None and turn.state == 'suspended' and turn.interruption_id == interruption_id:
        update_turn_state(db, room, turn_id, 'live', air_id)


def revoke_continuation(db, room, turn_id, end_receipt):
    if end_receipt.kind != 'end_turn' or end_receipt.status != 'ended' or end_receipt.room != room:
        raise ValueError('resident end requires its confirmed output receipt')
    update_turn_state(db, room, turn_id, 'ended', end_receipt.air_id)
