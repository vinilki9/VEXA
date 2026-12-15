"""Opt-in, loopback-only partner ETA pilot. Not a public production gateway."""
import argparse
from collections import deque
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from http.server import BaseHTTPRequestHandler
from server import HTTPServer, Store

PATH = '/v1/eta'
MAX_BODY = 2048
FIELDS = ('start_lat', 'start_lon', 'end_lat', 'end_lon')
ETA_FIELDS = ('schema', 'distance_meters', 'duration_seconds', 'duration_minutes',
              'departure_utc', 'arrival_at_utc', 'routing_engine', 'traffic_included',
              'approximate', 'scope', 'start_snap_meters', 'end_snap_meters',
              'last_mile_included', 'missing_graph_regions', 'experimental')
TOKEN_PATTERN = re.compile(r'[A-Za-z0-9_-]{43,128}', re.ASCII)


def token_digest(token):
    if not isinstance(token, str) or not TOKEN_PATTERN.fullmatch(token):
        raise ValueError('Expected URL-safe random key (43–128 characters)')
    return hashlib.sha256(token.encode('ascii')).digest()


class WindowLimit:
    """One process / one partner key. Bounded rolling window, not a distributed quota."""
    def __init__(self, maximum=30, seconds=60, clock=time.monotonic):
        if type(maximum) is not int or not 1 <= maximum <= 300 or not 1 <= seconds <= 3600:
            raise ValueError('Invalid quota')
        self.maximum, self.seconds, self.clock = maximum, seconds, clock
        self.events = deque()
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            now = self.clock()
            while self.events and now - self.events[0] >= self.seconds:
                self.events.popleft()
            if len(self.events) >= self.maximum:
                return max(1, math.ceil(self.seconds - (now - self.events[0])))
            self.events.append(now)
            return 0


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate field')
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError('Nonfinite constant')


def parse_body(raw):
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object, parse_constant=invalid_constant)
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        raise ValueError('Unexpected fields')
    values = []
    for name in FIELDS:
        value = data[name]
        limit = 90 if name.endswith('_lat') else 180
        if type(value) not in (int, float) or not -limit <= value <= limit:
            raise ValueError('Invalid coordinate')
        values.append(float(value))
    return tuple(values[:2]), tuple(values[2:])


class PilotServer(HTTPServer):
    def __init__(self, address, *args, **kwargs):
        if address[0] != '127.0.0.1':
            raise ValueError('Partner ETA pilot must bind to IPv4 loopback')
        super().__init__(address, *args, **kwargs)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(5)
        return sock, addr

    def handle_error(self, request, client_address):
        # Do not log request content, keys, coordinates or exception detail.
        pass


def handler(store, token, limiter=None):
    expected = token_digest(token)
    quota = limiter if limiter is not None else WindowLimit()
    slot = threading.BoundedSemaphore(1)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        server_version = 'VEXA-ETA-Pilot'
        sys_version = ''

        def log_message(self, fmt, *args):
            pass

        def reply(self, status, payload, headers=None):
            raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
            self.close_connection = True
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.send_header('Content-Length', str(len(raw)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(raw)

        def fail(self, status, code, headers=None):
            self.reply(status, {'error': {'code': code}}, headers)

        def send_error(self, code, message=None, explain=None):
            self.fail(code, 'http_error')

        def do_GET(self):
            self.fail(405, 'method_not_allowed', {'Allow': 'POST'}) if self.path == PATH else self.fail(404, 'not_found')

        do_HEAD = do_GET
        do_OPTIONS = do_GET
        do_PUT = do_GET
        do_DELETE = do_GET
        do_PATCH = do_GET

        def authorized(self):
            values = self.headers.get_all('Authorization', [])
            if len(values) != 1:
                return False
            scheme, separator, key = values[0].partition(' ')
            if not separator or scheme.lower() != 'bearer':
                return False
            try:
                return hmac.compare_digest(token_digest(key), expected)
            except ValueError:
                return False

        def do_POST(self):
            try:
                self.process_eta()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def process_eta(self):
            if self.path != PATH:
                return self.fail(404, 'not_found')
            if not self.authorized():
                return self.fail(401, 'unauthorized', {'WWW-Authenticate': 'Bearer'})
            retry = quota.acquire()
            if retry:
                return self.fail(429, 'rate_limited', {'Retry-After': str(retry)})
            if self.headers.get_all('Transfer-Encoding') or self.headers.get_all('Content-Encoding'):
                return self.fail(400, 'unsupported_encoding')
            types = self.headers.get_all('Content-Type', [])
            if len(types) != 1 or types[0].lower() not in ('application/json', 'application/json; charset=utf-8'):
                return self.fail(415, 'unsupported_media_type')
            lengths = self.headers.get_all('Content-Length', [])
            if len(lengths) != 1 or not re.fullmatch(r'[0-9]{1,10}', lengths[0]):
                return self.fail(400, 'invalid_length')
            length = int(lengths[0])
            if length > MAX_BODY:
                return self.fail(413, 'body_too_large')
            if length == 0:
                return self.fail(400, 'invalid_request')
            try:
                raw = self.rfile.read(length)
                if len(raw) != length:
                    return self.fail(400, 'invalid_request')
                start, end = parse_body(raw)
            except (ValueError, RecursionError):
                return self.fail(400, 'invalid_request')
            if not slot.acquire(False):
                return self.fail(503, 'routing_busy', {'Retry-After': '1'})
            try:
                result = store.eta(start, end)
                # Explicit allowlist; never forward internal data, route geometry or exceptions.
                payload = {key: result[key] for key in ETA_FIELDS}
                if payload['schema'] != 'vexa.eta.v1':
                    raise ValueError('Unexpected ETA schema')
                json.dumps(payload, allow_nan=False)
            except Exception:
                return self.fail(503, 'eta_unavailable')
            finally:
                slot.release()
            return self.reply(200, payload)

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--enable-pilot', action='store_true')
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--routing-set', type=Path)
    parser.add_argument('--port', type=int, default=8091)
    args = parser.parse_args(argv)
    if not args.enable_pilot:
        parser.error('Explicit --enable-pilot required')
    if not args.root.is_dir() or not 1024 <= args.port <= 65535:
        parser.error('Invalid root or port')
    key = os.environ.get('VEXA_PARTNER_ETA_KEY', '')
    try:
        token_digest(key)
    except ValueError:
        parser.error('Set VEXA_PARTNER_ETA_KEY to a generated random key')
    try:
        # No OSRM URL / outbound provider and no Backend or DB access.
        store = Store(args.root.resolve(), routing_set=args.routing_set)
        if not store.status()['routing_configured']:
            raise ValueError('No routing graph')
    except Exception:
        parser.error('Local routing graph is unavailable or invalid')
    with PilotServer(('127.0.0.1', args.port), handler(store, key)) as http:
        print(f'VEXA ETA pilot: http://127.0.0.1:{args.port}{PATH} (loopback only)')
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
