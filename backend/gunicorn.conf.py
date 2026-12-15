"""
Gunicorn configuration for InspectPro backend.

Key decisions:
- 4 sync workers: handles 4 concurrent requests without asyncio complexity.
  Railway Hobby runs on a shared vCPU; more than 4 workers fights for the same
  core and hurts rather than helps. Increase to 8 on a dedicated-CPU plan.
- sync worker class: our endpoints are DB-bound (fast SQLAlchemy calls), not
  I/O-bound with long waits, so sync workers are the right fit.
- timeout=210: covers large sync payloads, AI transcription calls, and the
  Sheets force-sync's 180s internal time budget (routes/google.py) — must
  stay comfortably above that budget or the worker gets killed mid-request.
- graceful_timeout=30: when Railway sends SIGTERM during a deploy, workers
  get 30s to finish any in-flight request before being force-killed.
  This prevents mid-flight PDF exports or mobile syncs being dropped.
  Keep this below Railway's drain window (default 60s).
- preload_app=True: loads the Flask app once in the master process before
  forking workers, so all 4 workers share the same code memory, DB migrations
  have already run, and the APScheduler only starts once (not once per worker).
- max_requests=1000 (jitter 100): restarts each worker after ~900-1100
  requests. Workers otherwise live for the whole deploy cycle, so any
  in-memory cache (see routes/gallery.py's photo/report_data caches) or
  leak has unlimited time to grow — this bounds the damage even if a cache's
  own cap logic has a bug, which is what drove Railway memory billing up
  after the Aug 2026 gallery/PDF-carousel work despite cutting worker count.
"""
import os

bind             = f"0.0.0.0:{os.environ.get('PORT', '5000')}"
workers          = int(os.environ.get('GUNICORN_WORKERS', '4'))
worker_class     = 'sync'
timeout          = 210
graceful_timeout = 30   # finish in-flight requests after SIGTERM before hard kill
keepalive        = 5    # keep TCP connection alive for 5s between requests
preload_app      = True # load app once, share across workers; scheduler runs once
max_requests        = 1000  # recycle workers periodically to bound memory growth
max_requests_jitter = 100   # stagger restarts so workers don't all recycle at once

# Logging
accesslog    = '-'      # stdout
errorlog     = '-'
loglevel     = os.environ.get('LOG_LEVEL', 'info')

# Memory watchdog: sync workers that run PyMuPDF/Pillow on big files can balloon
# (glibc rarely returns that memory to the OS) and with low traffic max_requests
# never recycles them. After each request, if this worker's RSS is over the
# limit, ask gunicorn to retire it gracefully; the master respawns a fresh one.
WORKER_RSS_LIMIT_MB = int(os.environ.get('WORKER_RSS_LIMIT_MB', '1500'))


def _rss_mb():
    try:
        with open('/proc/self/status') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) / 1024
    except Exception:
        pass
    return 0


SPIKE_LOG_MB = int(os.environ.get('MEMORY_SPIKE_LOG_MB', '200'))


def pre_request(worker, req):
    worker._rss_before = _rss_mb()


def post_request(worker, req, environ, resp):
    # Name the request behind a big memory jump (path only: never log query strings, they can hold personal data)
    grew = _rss_mb() - getattr(worker, '_rss_before', 0)
    if grew > SPIKE_LOG_MB:
        worker.log.warning('MEMORY SPIKE +%.0fMB (now %.0fMB) by %s %s', grew, _rss_mb(), req.method, req.path)
    try:
        import ctypes
        ctypes.CDLL('libc.so.6').malloc_trim(0)  # hand freed arenas back to the OS
    except Exception:
        pass
    rss = _rss_mb()
    if rss > WORKER_RSS_LIMIT_MB:
        worker.log.warning('worker %s RSS %.0fMB > %dMB, recycling', worker.pid, rss, WORKER_RSS_LIMIT_MB)
        worker.alive = False  # finishes this request, then exits; master respawns
