import json
import tempfile
import unittest
from dataclasses import dataclass, field
from http.client import HTTPConnection
from pathlib import Path
from threading import Event, Lock, Thread

from session.http import AirReplyLost, make_server


@dataclass
class Gate:
    arrived: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)

    def wait(self):
        if not self.arrived.wait(6):
            raise AssertionError('HTTP request did not reach the requested delivery stage')


class DeliveryControls:
    def __init__(self):
        self._lock = Lock()
        self._gates = {}
        self._split = set()
        self._lost = set()
        self._paused = set()

    def hold(self, room, request_id, stage):
        gate = Gate()
        with self._lock:
            self._gates[(room, request_id, stage)] = gate
            if stage == 'restore':
                self._split.add((room, request_id))
        return gate

    def release_all(self):
        with self._lock:
            for gate in self._gates.values():
                gate.release.set()

    def before_air(self, room, request_id, stage):
        with self._lock:
            gate = self._gates.get((room, request_id, stage))
        if gate is not None:
            gate.arrived.set()
            if not gate.release.wait(10):
                raise TimeoutError('held delivery was not released')

    def split_yield(self, room, request_id):
        with self._lock:
            return (room, request_id) in self._split

    def drop_reply(self, room, request_id):
        with self._lock:
            self._lost.add((room, request_id))

    def after_yield(self, room, request_id):
        key = (room, request_id)
        with self._lock:
            if key not in self._lost:
                return
            self._lost.remove(key)
        raise AirReplyLost()

    def pause_evidence(self, room):
        with self._lock:
            self._paused.add(room)

    def resume_evidence(self, room):
        with self._lock:
            self._paused.discard(room)

    def evidence_available(self, room):
        with self._lock:
            return room not in self._paused


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict


class LiveFixture:
    def __init__(self):
        self.directory = tempfile.TemporaryDirectory(prefix='qinghe-live-')
        self.root = Path(self.directory.name)
        self.controls = DeliveryControls()
        self.server = None
        self.thread = None

    def __enter__(self):
        try:
            self.start()
        except BaseException:
            self.directory.cleanup()
            raise
        return self

    def __exit__(self, *exception):
        try:
            self.stop()
        finally:
            self.directory.cleanup()

    def start(self):
        self.server = make_server(self.root / 'control.sqlite3', self.root / 'air.sqlite3', transport=self.controls)
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    def stop(self):
        if self.server is None:
            return
        self.controls.release_all()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        if self.thread.is_alive():
            raise AssertionError('HTTP server did not stop')
        self.server = None
        self.thread = None

    def reopen(self):
        self.stop()
        self.controls = DeliveryControls()
        self.start()

    def call(self, operation, **payload):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=12)
        try:
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            connection.request('POST', f'/{operation}', body, {'Content-Type': 'application/json'})
            response = connection.getresponse()
            return Reply(response.status, json.loads(response.read()))
        finally:
            connection.close()


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.live = self.enterContext(LiveFixture())

    def post(self, operation, http_status=200, **payload):
        reply = self.live.call(operation, **payload)
        self.assertEqual(reply.status, http_status, reply.body)
        return reply.body

    def register(self, room='r', agenda='步道照明', seats=None, request_id=None):
        if seats is None:
            seats = [{'seat_id': 'a', 'name': '甲'}]
        return self.post('open_room', room=room, request_id=request_id or f'open-{room}', agenda=agenda, seats=seats)

    def open_turn(self, room='r', request_id='s1', seat_id='a'):
        return self.post('start_turn', room=room, request_id=request_id, seat_id=seat_id)

    def end(self, turn_id, request_id='e1', room='r'):
        return self.post('end_turn', room=room, request_id=request_id, turn_id=turn_id)

    def prepare_interruption(self, room='r'):
        self.register(room)
        opening = self.open_turn(room)
        host = self.post('interrupt', room=room, request_id='h1', turn_id=opening['turn_id'])
        return opening['turn_id'], host['interruption_id']

    def yield_mic(self, interruption_id, room='r', request_id='y1', http_status=200):
        return self.post('yield', http_status, room=room, request_id=request_id, interruption_id=interruption_id)

    def air(self, room='r'):
        return self.post('air', room=room)
