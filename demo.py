import json

from tests.fixture import LiveFixture


def main():
    with LiveFixture() as live:
        def post(operation, **payload):
            result = live.call(operation, **payload)
            if result.status != 200:
                raise RuntimeError(f'{operation} returned HTTP {result.status} {result.body}')
            return result.body

        room = 'qinghe'
        agenda = '步道照明与夜间通行'
        seats = [{'seat_id': 'a', 'name': '甲'}, {'seat_id': 'b', 'name': '乙'}]
        registration = post('open_room', room=room, request_id='opening', agenda=agenda, seats=seats)
        if registration != {'room': room, 'agenda': agenda, 'seats': seats, 'status': 'open'}:
            raise AssertionError(registration)
        turn = post('start_turn', room=room, request_id='resident-open', seat_id='a')
        host = post('interrupt', room=room, request_id='host-note', turn_id=turn['turn_id'])
        returned = post('yield', room=room, request_id='hand-back', interruption_id=host['interruption_id'])
        reply = post('status', room=room, request_id='hand-back')
        if reply != returned or reply['status'] != 'restored' or reply['air_id'] != 3:
            raise AssertionError(reply)
        post('end_turn', room=room, request_id='resident-end', turn_id=turn['turn_id'])
        sealed = post('seal_room', room=room, request_id='closing')
        air = post('air', room=room)
        live.reopen()
        saved = post('read_record', room=room, record_id=sealed['record_id'])
        expected = [['resident', 1, 2], ['chair', 2, 3], ['resident', 3, 4]]
        actual = [[row['kind'], row['start'], row['end']] for row in sealed['segments']]
        downstream_expected = [turn['turn_id'], host['interruption_id'], 'hand-back', 3]
        origin = saved['segments'][-1]['origin']
        downstream_actual = [origin['turn_id'], origin['interruption_id'], origin['request_id'], origin['air_id']]
        if actual != expected or saved != sealed or downstream_actual != downstream_expected:
            raise AssertionError({'expected': expected, 'actual': actual, 'saved': saved})
        print(json.dumps(saved, ensure_ascii=False, indent=2))
        evidence = {
            'case_id': 'N7.SequenceProjection', 'input': air['actions'], 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['output/switching.py', 'record/segments.py', 'record/sealing.py', 'record/reading.py'],
            'oracle': '按开麦、切入、返麦、结束四步手算区间，原插话号取主持回执，返麦出处取提交的业务号和手算序号',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False))


if __name__ == '__main__':
    main()
