# -*- coding: utf-8 -*-
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

class ResilientHandler(SimpleHTTPRequestHandler):
    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def log_message(self, format, *args):
        sys.stdout.write(f"[{self.log_date_time_string()}] {format % args}\n")
        sys.stdout.flush()

if __name__ == '__main__':
    port = 8888
    server = ThreadingHTTPServer(('0.0.0.0', port), ResilientHandler)
    sys.stdout.write(f"Delivery server running on 0.0.0.0:{port}\n")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
