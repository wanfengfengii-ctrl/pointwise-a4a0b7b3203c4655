import argparse
from http.server import ThreadingHTTPServer

from session.http import LiveRequestHandler, LiveService


class RuntimeHandler(LiveRequestHandler):
    def do_GET(self):
        if self.path == "/ready":
            self._send_result(200, {"status": "ready"})
        else:
            self._send_result(404, {"error": "unknown_route"})


def main():
    parser = argparse.ArgumentParser(description="青禾议事直播 HTTP 服务")
    parser.add_argument("--host", required=True, choices=("127.0.0.1",))
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--control-db", required=True)
    parser.add_argument("--air-db", required=True)
    args = parser.parse_args()
    service = LiveService(args.control_db, args.air_db)
    with ThreadingHTTPServer((args.host, args.port), RuntimeHandler) as server:
        server.daemon_threads = False
        server.service = service
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
