from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.fixture import ApiCase


class ReturnTests(ApiCase):
    def test_N4_actual_return(self):
        turn_id, interruption_id = self.prepare_interruption()
        self.assertEqual(self.post('turns', room='r')['turns'][0]['state'], 'suspended')
        result = self.yield_mic(interruption_id)
        self.assertEqual(result, {
            'status': 'restored', 'turn_id': turn_id, 'interruption_id': interruption_id, 'air_id': 3,
        })
        self.assertEqual(self.post('status', room='r', request_id='y1'), result)
        self.assertEqual([row['after']['source_id'] for row in self.air()['actions']], [turn_id, interruption_id, turn_id])
        self.assertEqual(self.post('turns', room='r')['turns'][0]['state'], 'live')

    def test_N4_invalid_interrupt(self):
        self.register()
        ended = self.open_turn()['turn_id']
        self.end(ended)
        active = self.open_turn(request_id='s2')['turn_id']
        pre = self.air()
        result = self.post('interrupt', 409, room='r', request_id='bad', turn_id=ended)
        self.assertEqual(result, {'error': 'turn_not_on_air'})
        self.assertEqual(self.air(), pre)
        self.post('interrupt', room='r', request_id='h1', turn_id=active)
        pre = self.air()
        result = self.post('interrupt', 409, room='r', request_id='h2', turn_id=active)
        self.assertEqual(result, {'error': 'turn_not_on_air'})
        self.assertEqual(self.air(), pre)

    def test_N4_invalid_yield(self):
        _, interruption_id = self.prepare_interruption()
        self.register('other')
        before = self.air()
        for room, invalid in [('other', interruption_id), ('r', 'unknown')]:
            self.assertEqual(self.yield_mic(invalid, room, http_status=404), {'error': 'unknown_interruption'})
        self.assertEqual(self.post('status', 404, room='r', request_id='y1'), {'error': 'unknown_request'})
        self.assertEqual(self.air(), before)
        self.assertEqual(self.yield_mic(interruption_id)['status'], 'restored')
        self.assertEqual(self.yield_mic(interruption_id, request_id='y2', http_status=409),
                         {'error': 'yield_already_requested'})

    def test_N5_end_first_while_chair_is_live(self):
        turn_id, interruption_id = self.prepare_interruption()
        gate = self.live.controls.hold('r', 'y1', 'yield')
        with ThreadPoolExecutor(max_workers=1) as work:
            waiting = work.submit(self.yield_mic, interruption_id)
            try:
                gate.wait()
                self.assertEqual(self.post('status', 202, room='r', request_id='y1'),
                                 {'status': 'pending', 'room': 'r', 'request_id': 'y1'})
                self.assertEqual(self.end(turn_id)['status'], 'ended')
                self.assertEqual(self.air()['source'], {'kind': 'chair', 'source_id': interruption_id})
            finally:
                gate.release.set()
            result = waiting.result()
        self.assertEqual(result['status'], 'not_restored')
        self.assertIsNone(result['air_id'])
        self.assertEqual(self.post('status', room='r', request_id='y1'), result)
        self.assertIsNone(self.air()['source'])
        self.assertEqual([row['kind'] for row in self.air()['actions']], ['start_turn', 'interrupt', 'release'])
        saved = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([item['kind'] for item in saved['segments']], ['resident', 'chair'])

    def test_N5_same_seat_restart(self):
        old_turn, interruption_id = self.prepare_interruption()
        gate = self.live.controls.hold('r', 'y1', 'restore')
        with ThreadPoolExecutor(max_workers=1) as work:
            waiting = work.submit(self.yield_mic, interruption_id)
            try:
                gate.wait()
                self.assertIsNone(self.air()['source'])
                self.assertEqual(self.end(old_turn)['status'], 'ended')
                new_turn = self.open_turn(request_id='s2')['turn_id']
                while_live = self.air()
            finally:
                gate.release.set()
            result = waiting.result()
        self.assertEqual(result['status'], 'not_restored')
        self.assertIsNone(result['air_id'])
        self.assertNotEqual(new_turn, old_turn)
        self.assertEqual(self.air(), while_live)
        self.assertEqual(while_live['source'], {'kind': 'resident', 'source_id': new_turn})
        self.assertEqual((while_live['actions'][-1]['request_id'], while_live['actions'][-1]['turn_id']), ('s2', new_turn))
        self.end(new_turn, request_id='e2')
        saved = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([(item['kind'], item['origin']['request_id']) for item in saved['segments']],
                         [('resident', 's1'), ('chair', 'h1'), ('resident', 's2')])

    def _lose_yield_reply(self, interruption_id):
        self.live.controls.pause_evidence('r')
        self.live.controls.drop_reply('r', 'y1')
        with self.assertRaises(RemoteDisconnected):
            self.live.call('yield', room='r', request_id='y1', interruption_id=interruption_id)
        original = self.air()
        self.assertEqual([a['kind'] for a in original['actions']], ['start_turn', 'interrupt', 'restore'])
        return original

    def test_N6_lost_reply_reopen(self):
        turn_id, interruption_id = self.prepare_interruption()
        original = self._lose_yield_reply(interruption_id)
        self.assertEqual(self.post('status', 202, room='r', request_id='y1')['status'], 'pending')
        self.live.reopen()
        restored = self.yield_mic(interruption_id)
        self.assertEqual(restored, {'status': 'restored', 'turn_id': turn_id,
                                    'interruption_id': interruption_id, 'air_id': original['actions'][-1]['air_id']})
        self.assertEqual(self.post('status', room='r', request_id='y1'), restored)
        self.assertEqual(self.air(), original)

    def test_N6_replay_parameters(self):
        _, interruption_id = self.prepare_interruption()
        original = self._lose_yield_reply(interruption_id)
        self.live.reopen()
        self.assertEqual(self.yield_mic('different-id', http_status=409), {'error': 'request_conflict'})
        self.assertEqual(self.air(), original)
        self.assertEqual(self.yield_mic(interruption_id)['air_id'], 3)
        self.assertEqual(self.yield_mic(interruption_id)['air_id'], 3)
        self.assertEqual(self.air(), original)

    def test_N6_historical_receipt(self):
        turn_id, interruption_id = self.prepare_interruption()
        self._lose_yield_reply(interruption_id)
        self.live.reopen()
        self.assertEqual(self.end(turn_id)['air_id'], 4)
        restored = self.post('status', room='r', request_id='y1')
        self.assertEqual((restored['status'], restored['air_id']), ('restored', 3))
        self.assertEqual(self.post('turns', room='r')['turns'][0]['state'], 'ended')
        self.assertIsNone(self.air()['source'])
        saved = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([item['start'] for item in saved['segments'] if item['origin']['request_id'] == 'y1'], [3])

    def test_N6_evidence_isolation(self):
        _, interruption_id = self.prepare_interruption()
        original = self._lose_yield_reply(interruption_id)
        self.assertEqual(self.post('status', 202, room='r', request_id='y1'),
                         {'status': 'pending', 'room': 'r', 'request_id': 'y1'})
        self.register('other')
        opened = self.open_turn('other')
        self.assertEqual(opened['air_id'], 1)
        self.assertEqual(self.air('other')['source']['source_id'], opened['turn_id'])
        self.assertEqual(self.air(), original)
        self.live.controls.resume_evidence('r')
        self.assertEqual(self.post('status', room='r', request_id='y1')['air_id'], 3)
