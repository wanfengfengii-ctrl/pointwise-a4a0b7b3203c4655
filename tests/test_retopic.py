from concurrent.futures import ThreadPoolExecutor

from tests.fixture import ApiCase


class RetopicTests(ApiCase):
    def _open(self, room='r', agenda='照明'):
        self.register(room, agenda=agenda)
        return self.open_turn(room)['turn_id']

    def _retopic(self, turn_id, request_id, topic, http_status=200, room='r'):
        return self.post('retopic', http_status, room=room, request_id=request_id,
                         turn_id=turn_id, topic=topic)

    def test_R1_receipt_fields_and_unique_boundaries(self):
        turn_id = self._open()
        first = self._retopic(turn_id, 'g1', '无障碍')
        self.assertEqual(set(first), {'status', 'room', 'request_id', 'turn_id', 'topic', 'boundary'})
        self.assertEqual(first['status'], 'applied')
        self.assertEqual(first['room'], 'r')
        self.assertEqual(first['turn_id'], turn_id)
        self.assertEqual(first['topic'], '无障碍')
        self.assertIsInstance(first['boundary'], int)
        self.assertGreater(first['boundary'], 0)
        second = self._retopic(turn_id, 'g2', '公交')
        self.assertGreater(second['boundary'], first['boundary'])
        # Replaying the same request with the same parameters returns the fixed receipt.
        self.assertEqual(self._retopic(turn_id, 'g1', '无障碍'), first)
        self.assertEqual(self._retopic(turn_id, 'g2', '公交'), second)

    def test_R1_live_retopic_splits_without_a_sound_action(self):
        turn_id = self._open()
        before = self.air()
        receipt = self._retopic(turn_id, 'g', '无障碍')
        air = self.air()
        self.assertEqual(air['actions'], before['actions'])
        self.assertEqual(air['source'], before['source'])
        self.assertEqual(air['topic'], '无障碍')
        self.assertEqual(air['topic_origin'],
                         {'kind': 'retopic', 'request_id': 'g', 'boundary': receipt['boundary']})
        self.end(turn_id)
        sealed = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([(row['kind'], row['start'], row['end'], row['topic']) for row in sealed['segments']],
                         [('resident', 1, 2, '照明'),
                          ('resident', 2, 3, '无障碍')])
        self.assertEqual(sealed['segments'][0]['origin'], sealed['segments'][1]['origin'])
        self.assertEqual(sealed['segments'][1]['topic_origin'],
                         {'kind': 'retopic', 'request_id': 'g', 'boundary': receipt['boundary']})

    def test_R2_chair_segment_keeps_agenda_topic(self):
        turn_id = self._open()
        host = self.post('interrupt', room='r', request_id='h1', turn_id=turn_id)
        receipt = self._retopic(turn_id, 'g', '无障碍')
        air = self.air()
        self.assertEqual(air['source'], {'kind': 'chair', 'source_id': host['interruption_id']})
        self.assertEqual(air['topic'], '照明')
        self.assertEqual(air['topic_origin'], {'kind': 'agenda'})
        # The resident's next spoken segment starts directly on the new topic.
        self.yield_mic(host['interruption_id'])
        air = self.air()
        self.assertEqual(air['source'], {'kind': 'resident', 'source_id': turn_id})
        self.assertEqual(air['topic'], '无障碍')
        self.assertEqual(air['topic_origin'],
                         {'kind': 'retopic', 'request_id': 'g', 'boundary': receipt['boundary']})
        self.end(turn_id)
        sealed = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([(row['kind'], row['topic']) for row in sealed['segments']],
                         [('resident', '照明'), ('chair', '照明'), ('resident', '无障碍')])

    def test_R2_silent_retopic_creates_no_segment(self):
        self.register('r', agenda='照明')
        opening = self.open_turn('r')
        turn_id = opening['turn_id']
        host = self.post('interrupt', room='r', request_id='h1', turn_id=turn_id)
        interruption_id = host['interruption_id']
        gate = self.live.controls.hold('r', 'y1', 'restore')
        with ThreadPoolExecutor(max_workers=1) as work:
            waiting = work.submit(self.yield_mic, interruption_id)
            try:
                gate.wait()
                self.assertIsNone(self.air()['source'])
                receipt = self._retopic(turn_id, 'g', '无障碍')
                silent = self.air()
                self.assertIsNone(silent['source'])
                self.assertIsNone(silent['topic'])
                self.assertIsNone(silent['topic_origin'])
            finally:
                gate.release.set()
            waiting.result()
        restored = self.air()
        self.assertEqual(restored['topic'], '无障碍')
        self.end(turn_id)
        sealed = self.post('seal_room', room='r', request_id='c1')
        # Chair segment [2,3), then one resident segment starting at the restore action.
        self.assertEqual([(row['kind'], row['start'], row['end'], row['topic']) for row in sealed['segments']],
                         [('resident', 1, 2, '照明'),
                          ('chair', 2, 3, '照明'),
                          ('resident', 5, 6, '无障碍')])
        self.assertEqual(sealed['segments'][-1]['topic_origin']['boundary'], receipt['boundary'])

    def test_R3_changed_parameters_conflict(self):
        turn_id = self._open()
        self._retopic(turn_id, 'g', '无障碍')
        reply = self._retopic(turn_id, 'g', '公交', http_status=409)
        self.assertEqual(reply, {'error': 'request_conflict'})
        self.assertEqual(self.air()['topic'], '无障碍')

    def test_R3_ended_turn_rejects_new_retopic(self):
        turn_id = self._open()
        self.end(turn_id)
        reply = self._retopic(turn_id, 'g', '公交', http_status=409)
        self.assertEqual(reply, {'error': 'turn_ended'})
        # The rejected retopic left no topic change, so the record keeps the agenda-only shape.
        sealed = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([(row['kind'], row['start'], row['end']) for row in sealed['segments']],
                         [('resident', 1, 2)])
        self.assertNotIn('topic', sealed['segments'][0])

    def test_R4_unknown_room_and_turn(self):
        turn_id = self._open()
        self.assertEqual(self.post('retopic', 404, room='missing', request_id='g',
                                   turn_id=turn_id, topic='公交'), {'error': 'unknown_room'})
        self.assertEqual(self._retopic('turn:9:r:nope', 'g', '公交', http_status=404),
                         {'error': 'unknown_turn'})

    def test_R4_invalid_input(self):
        turn_id = self._open()
        for payload in (
            {'request_id': '', 'topic': '公交'},
            {'request_id': 'g', 'topic': ''},
            {'request_id': 'g', 'topic': 'x' * 201},
            {'request_id': 'g', 'topic': 3},
            {'request_id': 'g'},
            {'request_id': 'g', 'topic': '公交', 'extra': 1},
        ):
            reply = self.live.call('retopic', room='r', turn_id=turn_id, **payload)
            self.assertEqual(reply.status, 400, payload)
        self.assertNotIn('topic', self.air())

    def test_R5_pending_retopic_blocks_seal_and_resumes(self):
        turn_id = self._open()
        self.live.controls.pause_evidence('r')
        pending = self._retopic(turn_id, 'g', '无障碍', http_status=202)
        self.assertEqual(pending, {'status': 'pending', 'room': 'r', 'request_id': 'g'})
        self.assertEqual(self.post('seal_room', 409, room='r', request_id='c1'), {'error': 'unsettled'})
        self.live.controls.resume_evidence('r')
        applied = self._retopic(turn_id, 'g', '无障碍')
        self.assertEqual(applied['status'], 'applied')
        self.end(turn_id)
        sealed = self.post('seal_room', room='r', request_id='c1')
        self.assertEqual([row['topic'] for row in sealed['segments']], ['照明', '无障碍'])
        self.live.reopen()
        self.assertEqual(self._retopic(turn_id, 'g', '无障碍'), applied)

    def test_R5_pending_resumes_after_server_reopen(self):
        turn_id = self._open()
        self.live.controls.pause_evidence('r')
        self.assertEqual(self._retopic(turn_id, 'g', '无障碍', http_status=202)['status'], 'pending')
        self.live.controls.resume_evidence('r')
        self.live.reopen()
        applied = self._retopic(turn_id, 'g', '无障碍')
        self.assertEqual(applied['status'], 'applied')
        self.assertEqual(self.air()['topic'], '无障碍')

    def test_R6_concurrent_retopics_order_by_actual_application(self):
        from threading import Event

        turn_id = self._open()
        first_gate = self.live.controls.hold('r', 'g1', 'retopic')
        second_gate = self.live.controls.hold('r', 'g2', 'retopic')
        first_done = Event()
        with ThreadPoolExecutor(max_workers=2) as work:
            first = work.submit(self.live.call, 'retopic', room='r', request_id='g1',
                                turn_id=turn_id, topic='无障碍')
            second = work.submit(self.live.call, 'retopic', room='r', request_id='g2',
                                 turn_id=turn_id, topic='公交')
            try:
                first_gate.wait()
                second_gate.wait()
            finally:
                first_gate.release.set()
            # Keep g2 parked at its air stage until g1's boundary is durable.
            first.result(timeout=6)
            first_done.set()
            second_gate.release.set()
            replies = [first.result(timeout=6), second.result(timeout=6)]
        self.assertEqual([reply.status for reply in replies], [200, 200])
        first_receipt, second_receipt = (reply.body for reply in replies)
        self.assertEqual(second_receipt['boundary'], first_receipt['boundary'] + 1)
        self.assertEqual(self.air()['topic'], '公交')
        self.end(turn_id)
        sealed = self.post('seal_room', room='r', request_id='c1')
        first_boundary = first_receipt['boundary']
        second_boundary = second_receipt['boundary']
        self.assertEqual([(row['start'], row['end'], row['topic']) for row in sealed['segments']],
                         [(1, first_boundary, '照明'),
                          (first_boundary, second_boundary, '无障碍'),
                          (second_boundary, second_boundary + 1, '公交')])
        # A late reply cannot move the boundary: replays return the fixed receipts.
        self.assertEqual(self._retopic(turn_id, 'g1', '无障碍'), first_receipt)
        self.assertEqual(self._retopic(turn_id, 'g2', '公交'), second_receipt)

    def test_R7_independent_request_id_space_and_history_shape(self):
        # A retopic request id may reuse an opening/interrupt style id in the same room.
        turn_id = self._open()
        self.post('interrupt', room='r', request_id='shared', turn_id=turn_id)
        receipt = self._retopic(turn_id, 'shared', '无障碍')
        self.assertEqual(receipt['request_id'], 'shared')
        # A room that never retopicked keeps the historical /air shape.
        self.register('other')
        other_turn = self.open_turn('other')['turn_id']
        air = self.air('other')
        self.assertEqual(set(air), {'room', 'source', 'actions'})
        self.end(other_turn, room='other')
        sealed = self.post('seal_room', room='other', request_id='c1')
        self.assertTrue(all(set(row) == {'kind', 'start', 'end', 'origin'} for row in sealed['segments']))
