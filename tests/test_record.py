import json

from tests.fixture import ApiCase


class RecordTests(ApiCase):
    def _complete_live(self, room='r', register=True):
        if register:
            self.register(room)
        turn_id = self.open_turn(room)['turn_id']
        host = self.post('interrupt', room=room, request_id='h1', turn_id=turn_id)
        returned = self.yield_mic(host['interruption_id'], room)
        self.end(turn_id, room=room)
        return turn_id, host, returned

    def _seal(self, room='r'):
        return self.post('seal_room', room=room, request_id='c1')

    def _read(self, saved):
        return self.post('read_record', room=saved['room'], record_id=saved['record_id'])

    def test_N7_closed_record_reopen(self):
        self._complete_live()
        saved = self._seal()
        self.assertEqual([segment['kind'] for segment in saved['segments']], ['resident', 'chair', 'resident'])
        self.live.reopen()
        self.assertEqual(self._read(saved), saved)
        self.assertEqual(self._seal(), saved)

    def test_N7_sequence_projection(self):
        turn_id, host, _ = self._complete_live()
        saved = self._seal()
        expected = [['resident', 1, 2, turn_id], ['chair', 2, 3, turn_id], ['resident', 3, 4, turn_id]]
        actual = [[row['kind'], row['start'], row['end'], row['origin']['turn_id']] for row in saved['segments']]
        self.assertEqual(actual, expected)
        air = self.air()['actions']
        self.assertEqual([row['air_id'] for row in air], [1, 2, 3, 4])
        self.assertEqual([row['request_id'] for row in air], ['s1', 'h1', 'y1', 'e1'])
        downstream_expected = [None, host['interruption_id'], host['interruption_id']]
        loaded = self._read(saved)
        self.assertEqual(loaded, saved)
        downstream_actual = [row['origin']['interruption_id'] for row in loaded['segments']]
        self.assertEqual(downstream_actual, downstream_expected)
        evidence = {
            'case_id': 'N7.SequenceProjection', 'input': air, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['output/airlog.py', 'record/segments.py', 'record/provenance.py',
                           'record/sealing.py', 'record/reading.py'],
            'oracle': '手算四次直接切换及三个左闭右开区间，并按主持回执独立核对插话出处',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False))

    def test_N7_return_provenance(self):
        turn_id, host, returned = self._complete_live()
        interruption_id = host['interruption_id']
        self.assertEqual(len({turn_id, interruption_id, 'y1'}), 3)
        saved = self._seal()
        self.live.reopen()
        opening, chair, resumed = self._read(saved)['segments']
        self.assertEqual(opening['origin'], {'turn_id': turn_id, 'seat_id': 'a', 'interruption_id': None,
                                             'request_id': 's1', 'air_id': 1})
        self.assertEqual(chair['origin'], {'turn_id': turn_id, 'seat_id': 'a', 'interruption_id': interruption_id,
                                           'request_id': 'h1', 'air_id': host['air_id']})
        self.assertEqual(resumed['origin'], {'turn_id': turn_id, 'seat_id': 'a', 'interruption_id': interruption_id,
                                             'request_id': 'y1', 'air_id': returned['air_id']})

    def test_N7_empty_room(self):
        self.register()
        self.assertEqual(self.air()['actions'], [])
        saved = self._seal()
        self.assertEqual(saved['segments'], [])
        self.assertEqual(self._read(saved), saved)

    def test_N7_read_scope(self):
        self._complete_live()
        saved = self._seal()
        self.register('other')
        self.live.reopen()
        self.assertEqual(self.post('read_record', 404, room='other', record_id=saved['record_id']),
                         {'error': 'unknown_record'})
        self.assertEqual(self.post('read_record', 404, room='r', record_id='missing'), {'error': 'unknown_record'})
        self.assertEqual(self._read(saved), saved)

    def test_N7_reopen_initialization_preserves_operator_data(self):
        room = '台乙-17'
        seats = [{'seat_id': 'k7', 'name': '柯阿姨'}, {'seat_id': 'j2', 'name': '焦师傅'}]
        opened = self.register(room, '雨棚与坡道', seats, '开场-17')
        turn_id = self.open_turn(room, seat_id='k7')['turn_id']
        host = self.post('interrupt', room=room, request_id='h1', turn_id=turn_id)
        yielded = self.yield_mic(host['interruption_id'], room)
        self.end(turn_id, room=room)
        air = self.air(room)
        saved = self._seal(room)
        self.live.reopen()
        self.assertEqual(self.post('room', room=room), {**opened, 'status': 'closed'})
        self.assertEqual(self.register(room, '雨棚与坡道', seats, '开场-17'), opened)
        self.assertEqual(self.post('status', room=room, request_id='y1'), yielded)
        self.assertEqual(self.air(room), air)
        self.assertEqual(self._read(saved), saved)

    def test_N7_closed_admission(self):
        _, _, yielded = self._complete_live()
        saved = self._seal()
        before = self.air()
        self.assertEqual(self.post('start_turn', 409, room='r', request_id='new', seat_id='a'), {'error': 'room_closed'})
        self.assertEqual(self.air(), before)
        self.assertEqual(self.post('status', room='r', request_id='y1'), yielded)
        self.assertEqual(self._read(saved), saved)

    def _silent_pending_return(self):
        turn_id, interruption_id = self.prepare_interruption()
        self.end(turn_id)
        self.live.controls.pause_evidence('r')
        self.assertEqual(self.yield_mic(interruption_id, http_status=202)['status'], 'pending')
        self.assertIsNone(self.air()['source'])
        self.assertEqual(self.post('status', 202, room='r', request_id='y1')['status'], 'pending')

    def test_N8_unsettled_while_silent(self):
        self._silent_pending_return()
        self.assertEqual(self.post('seal_room', 409, room='r', request_id='c1'), {'error': 'unsettled'})
        self.assertEqual(self.post('room', room='r')['status'], 'open')
        self.assertEqual(self.post('read_record', 404, room='r', record_id='seal:1:r:c1'), {'error': 'unknown_record'})

    def test_N8_live_source(self):
        self.register()
        turn_id = self.open_turn()['turn_id']
        self.assertEqual(self.post('seal_room', 409, room='r', request_id='c1'), {'error': 'unsettled'})
        self.assertEqual(self.air()['source']['source_id'], turn_id)
        self.assertEqual(self.post('room', room='r')['status'], 'open')

    def test_N8_resume_seal(self):
        self._silent_pending_return()
        self.assertEqual(self.post('seal_room', 409, room='r', request_id='c1'), {'error': 'unsettled'})
        self.live.controls.resume_evidence('r')
        self.assertEqual(self.post('status', room='r', request_id='y1')['status'], 'not_restored')
        saved = self._seal()
        self.assertEqual([(row['kind'], row['start'], row['end']) for row in saved['segments']],
                         [('resident', 1, 2), ('chair', 2, 3)])
        self.assertEqual(self._read(saved), saved)
