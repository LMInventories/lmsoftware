"""Per-request database timing.

Counts SQL statements and the time spent in the database for each request and
logs one `[perf]` line for any request slower than SLOW_REQUEST_MS (default
1000 ms), e.g.

    [perf] GET /api/templates 12310ms db=11870ms queries=412

so slow endpoints can be told apart: many small queries (N+1), one big query,
or time spent outside the database. Cheap: two counters per request.
"""
import os
import time

from flask import g, has_request_context, request
from sqlalchemy import event
from sqlalchemy.engine import Engine

SLOW_REQUEST_MS = int(os.environ.get('SLOW_REQUEST_MS', '1000'))
_installed = False


def install(app):
    global _installed
    if not _installed:
        _installed = True

        @event.listens_for(Engine, 'before_cursor_execute')
        def _before(conn, cursor, statement, parameters, context, executemany):
            if has_request_context():
                context._perf_t0 = time.perf_counter()

        @event.listens_for(Engine, 'after_cursor_execute')
        def _after(conn, cursor, statement, parameters, context, executemany):
            t0 = getattr(context, '_perf_t0', None)
            if t0 is not None and has_request_context():
                g._perf_queries = getattr(g, '_perf_queries', 0) + 1
                g._perf_db_s = getattr(g, '_perf_db_s', 0.0) + (time.perf_counter() - t0)

    @app.before_request
    def _perf_start():
        g._perf_t0 = time.perf_counter()

    @app.after_request
    def _perf_end(response):
        t0 = getattr(g, '_perf_t0', None)
        if t0 is not None and request.method != 'OPTIONS':
            ms = (time.perf_counter() - t0) * 1000
            if ms >= SLOW_REQUEST_MS:
                print(f'[perf] {request.method} {request.path} {ms:.0f}ms '
                      f'db={getattr(g, "_perf_db_s", 0.0) * 1000:.0f}ms '
                      f'queries={getattr(g, "_perf_queries", 0)}', flush=True)
        return response
