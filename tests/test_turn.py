from concurrent.futures import ThreadPoolExecutor

from tests.fixture import ApiCase


class TurnTests(ApiCase):
    def test_N1_ordinary_open_and_end(self):
        self.register()
        opened = self.open_turn()
        turn_id = opened['turn_id']
        self.assertEqual(opened['air_id'], 1)
        self.assertEqual(self.air()['source'], {'kind': 'resident', 'source_id': turn_id})
        self.assertEqual(self.end(turn_id), {'status': 'ended', 'turn_id': turn_id, 'air_id': 2})
        air = self.air()
        self.assertIsNone(air['source'])
        self.assertEqual(
            [(row['air_id'], row['kind'], row['turn_id'], row['after']) for row in air['actions']],
            [(1, 'start_turn', turn_id, {'kind': 'resident', 'source_id': turn_id}),
             (2, 'end_turn', turn_id, None)],
        )
        self.assertEqual(self.post('turns', room='r')['turns'][0]['state'], 'ended')

    def test_N1_open_replay(self):
        seats = [{'seat_id': 'k7', 'name': '柯阿姨'}]
        original = self.register('studio', '轮椅通道', seats, 'reg-7')
        self.assertEqual(self.register('studio', '轮椅通道', seats, 'reg-7'), original)
        rejected = self.post('open_room', 409, room='studio', request_id='reg-7', agenda='旧草案', seats=seats)
        self.assertEqual(rejected, {'error': 'request_conflict'})
        self.assertEqual(self.post('room', room='studio'), original)
        self.open_turn('studio', seat_id='k7')

    def test_N1_duplicate_seats(self):
        duplicate = [{'seat_id': 'a', 'name': '甲'}, {'seat_id': 'a', 'name': '乙'}]
        result = self.post('open_room', 409, room='r', request_id='open-r', agenda='议题', seats=duplicate)
        self.assertEqual(result, {'error': 'duplicate_seat'})
        self.assertEqual(self.post('room', 404, room='r'), {'error': 'unknown_room'})
        self.assertEqual(self.post('turns', 404, room='r'), {'error': 'unknown_room'})
        self.register()
        self.assertEqual(len(self.post('room', room='r')['seats']), 1)

    def test_N1_exclusive_source_race(self):
        self.register(seats=[{'seat_id': 'a', 'name': '甲'}, {'seat_id': 'b', 'name': '乙'}])
        a = self.live.controls.hold('r', 'a-open', 'start')
        b = self.live.controls.hold('r', 'b-open', 'start')
        with ThreadPoolExecutor(max_workers=2) as work:
            first = work.submit(self.live.call, 'start_turn', room='r', request_id='a-open', seat_id='a')
            second = work.submit(self.live.call, 'start_turn', room='r', request_id='b-open', seat_id='b')
            try:
                a.wait()
                b.wait()
                self.assertIsNone(self.air()['source'])
            finally:
                a.release.set()
                b.release.set()
            replies = sorted([first.result(), second.result()], key=lambda reply: reply.status)
        winner, loser = replies
        self.assertEqual([winner.status, loser.status], [200, 409])
        self.assertEqual(loser.body, {'error': 'source_busy'})
        air = self.air()
        self.assertEqual([row['turn_id'] for row in air['actions']], [winner.body['turn_id']])
        self.assertEqual(air['source']['source_id'], winner.body['turn_id'])
        self.assertEqual([row['turn_id'] for row in self.post('turns', room='r')['turns']], [winner.body['turn_id']])

    def test_N2_unregistered_seat(self):
        self.register()
        response = self.post('start_turn', 409, room='r', request_id='bad', seat_id='b')
        self.assertEqual(response, {'error': 'seat_not_registered'})
        self.assertEqual(self.post('turns', room='r')['turns'], [])
        self.assertEqual(self.air()['actions'], [])

    def test_N2_cross_room_seat(self):
        self.register('r1')
        self.register('r2', seats=[{'seat_id': 'b', 'name': '乙'}])
        response = self.post('start_turn', 409, room='r1', request_id='s', seat_id='b')
        self.assertEqual(response, {'error': 'seat_not_registered'})
        self.assertEqual(self.air('r1')['actions'], [])
        self.assertEqual(self.post('turns', room='r1')['turns'], [])
        self.assertEqual(self.open_turn('r2', 's', 'b')['air_id'], 1)

    def test_N3_same_seat_new_turn(self):
        self.register()
        first = self.open_turn()
        self.end(first['turn_id'])
        second = self.open_turn(request_id='s2')
        self.assertNotEqual(first['turn_id'], second['turn_id'])
        self.assertEqual((first['air_id'], second['air_id']), (1, 3))
        self.assertEqual(
            {row['turn_id']: row['state'] for row in self.post('turns', room='r')['turns']},
            {first['turn_id']: 'ended', second['turn_id']: 'live'},
        )

    def test_N3_end_replay_during_later_turn(self):
        self.register()
        first = self.open_turn()
        ended = self.end(first['turn_id'])
        second = self.open_turn(request_id='s2')
        before = self.air()
        self.assertEqual(self.end(first['turn_id']), ended)
        rejected = self.post('end_turn', 409, room='r', request_id='e1', turn_id=second['turn_id'])
        self.assertEqual(rejected, {'error': 'request_conflict'})
        self.assertEqual(self.air(), before)

    def test_end_without_evidence_resumes_same_request(self):
        self.register()
        turn_id = self.open_turn()['turn_id']
        self.live.controls.pause_evidence('r')
        result = self.post('end_turn', 202, room='r', request_id='e1', turn_id=turn_id)
        self.assertEqual(result, {'status': 'pending', 'room': 'r', 'request_id': 'e1'})
        self.assertIsNone(self.air()['source'])
        self.live.reopen()
        self.assertEqual(self.end(turn_id)['air_id'], 2)
        self.assertEqual(len(self.air()['actions']), 2)
