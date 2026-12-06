import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chair.interruption import interrupt
from chair.requests import initialize_chair_schema
from chair.status import status
from chair.yielding import yield_interruption
from output.airlog import list_air_actions
from output.routing import get_source
from output.store import initialize_air_schema, open_air_store
from output.topic import current_topic, list_topic_changes
from record.reading import read_record
from record.repository import initialize_record_schema
from record.sealing import seal_room
from session.room import get_room, open_room
from session.store import BusinessError, encode, identifier, initialize_room_schema, open_control_store
from turn.closing import end_turn
from turn.opening import start_turn
from turn.receipts import initialize_turn_receipts
from turn.retopic import retopic
from turn.retopic_receipts import initialize_retopic_schema
from turn.state import initialize_turn_schema, list_turns


class AirReplyLost(Exception):
    pass


class LiveService:
    def __init__(self, control_path, air_path, transport=None):
        self.control_path = Path(control_path).resolve()
        self.air_path = Path(air_path).resolve()
        same_file = self.control_path == self.air_path
        if not same_file and self.control_path.exists() and self.air_path.exists():
            same_file = self.control_path.samefile(self.air_path)
        if same_file:
            raise ValueError('control and air stores must be separate files')
        self.transport = transport
        with self.control() as db:
            initialize_room_schema(db)
            initialize_turn_schema(db)
            initialize_turn_receipts(db)
            initialize_retopic_schema(db)
            initialize_chair_schema(db)
            initialize_record_schema(db)
        with self.air() as db:
            initialize_air_schema(db)

    def control(self):
        return open_control_store(self.control_path)

    def air(self):
        return open_air_store(self.air_path)

    def before_air(self, room, request_id, stage):
        if self.transport is not None:
            self.transport.before_air(room, request_id, stage)

    def split_yield(self, room, request_id):
        return self.transport is not None and self.transport.split_yield(room, request_id)

    def after_yield(self, room, request_id):
        if self.transport is not None:
            self.transport.after_yield(room, request_id)

    def evidence_available(self, room):
        return self.transport is None or self.transport.evidence_available(room)


def _read_room(service, room):
    with service.control() as db:
        return get_room(db, room).view()


def _read_turns(service, room):
    with service.control() as db:
        get_room(db, room)
        return {'room': room, 'turns': [asdict(turn) for turn in list_turns(db, room)]}


def _read_air(service, room):
    with service.control() as db:
        registration = get_room(db, room)
        agenda = registration.agenda.title
    with service.air() as db:
        db.execute('BEGIN')
        source = get_source(db, room)
        actions = list_air_actions(db, room)
        changes = list_topic_changes(db, room)
        topic, topic_origin = current_topic(db, room, source, agenda) if changes else (None, None)
    result = {
        'room': room, 'source': asdict(source) if source is not None else None,
        'actions': [asdict(action) for action in actions],
    }
    if changes:
        result['topic'] = topic
        result['topic_origin'] = topic_origin
    return result


ROUTES = {
    '/open_room': (open_room, ('room', 'request_id', 'agenda', 'seats')),
    '/start_turn': (start_turn, ('room', 'request_id', 'seat_id')),
    '/end_turn': (end_turn, ('room', 'request_id', 'turn_id')),
    '/interrupt': (interrupt, ('room', 'request_id', 'turn_id')),
    '/yield': (yield_interruption, ('room', 'request_id', 'interruption_id')),
    '/retopic': (retopic, ('room', 'request_id', 'turn_id', 'topic')),
    '/status': (status, ('room', 'request_id')),
    '/seal_room': (seal_room, ('room', 'request_id')),
    '/read_record': (read_record, ('room', 'record_id')),
    '/room': (_read_room, ('room',)),
    '/turns': (_read_turns, ('room',)),
    '/air': (_read_air, ('room',)),
}

LIMITS = {'room': 64, 'turn_id': 256, 'interruption_id': 256, 'record_id': 256}


def dispatch_request(service, path, payload):
    route = ROUTES.get(path)
    if route is None:
        raise BusinessError('unknown_route', 404)
    operation, fields = route
    if not isinstance(payload, dict) or set(payload) != set(fields):
        raise BusinessError('invalid_fields', 400)
    for field in fields:
        if field not in ('agenda', 'seats', 'topic'):
            identifier(payload[field], field, LIMITS.get(field, 96))
    result = operation(service, **payload)
    return (202 if result.get('status') == 'pending' else 200), result


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate JSON key')
    return value


def _invalid_constant(value):
    raise ValueError(f'invalid JSON constant {value}')


class LiveRequestHandler(BaseHTTPRequestHandler):
    timeout = 12

    def _read_json(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise BusinessError('invalid_length', 400) from error
        if not 1 <= size <= 65536:
            raise BusinessError('invalid_length', 400)
        try:
            text = self.rfile.read(size).decode('utf-8')
            return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        except (ValueError, RecursionError) as error:
            raise BusinessError('invalid_json', 400) from error

    def do_POST(self):
        try:
            self._send_result(*dispatch_request(self.server.service, self.path, self._read_json()))
        except BusinessError as error:
            self._send_result(error.http_status, {'error': error.code})
        except AirReplyLost:
            self.close_connection = True

    def _send_result(self, status_code, result):
        body = encode(result).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class LiveServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, service, port):
        self.service = service
        super().__init__(('127.0.0.1', port), LiveRequestHandler)


def make_server(control_path, air_path, port=0, transport=None):
    return LiveServer(LiveService(control_path, air_path, transport), port)


def main(argv=None):
    parser = argparse.ArgumentParser(description='青禾社区议事直播本机服务')
    parser.add_argument('--control-db', required=True)
    parser.add_argument('--air-db', required=True)
    parser.add_argument('--port', type=int, default=8080)
    args = parser.parse_args(argv)
    with make_server(args.control_db, args.air_db, args.port) as server:
        print(f'Listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
