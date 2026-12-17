"""The link to the InspectPro Platform (the admin panel that runs InspectPro for many companies).

DORMANT unless PLATFORM_URL and PLATFORM_SECRET are both set: with neither, every function here says
"not linked" and the app behaves exactly as it always has.

When linked, this server only ever calls OUT to the Platform (nothing calls in):
  - fetches its settings (access on/off, plan limits, AI on/off, per-minute rates) and keeps the last copy,
  - reports one day of usage numbers (never report contents).
If the Platform cannot be reached the last settings keep applying, so customers carry on working."""
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta

import requests

log = logging.getLogger(__name__)
CONFIG_KEY = 'platform_config'
_lock = threading.Lock()
_cache = {'loaded': False, 'config': None, 'at': 0.0}
RELOAD_SECONDS = 15     # each server process re-reads the saved settings this often, so changes reach every process


def is_linked() -> bool:
    return bool(os.environ.get('PLATFORM_URL') and os.environ.get('PLATFORM_SECRET'))


def _call(method, path, **kwargs):
    url = os.environ['PLATFORM_URL'].rstrip('/') + path
    headers = {'Authorization': f"Bearer {os.environ['PLATFORM_SECRET']}", 'User-Agent': 'InspectPro-Instance'}
    return requests.request(method, url, headers=headers, timeout=15, **kwargs)


def cached_config():
    """The last settings we received (memory, then the saved copy). Never touches the network, so it is safe on every request."""
    if not is_linked():
        return None
    if not _cache['loaded'] or time.time() - _cache['at'] > RELOAD_SECONDS:
        with _lock:
            if not _cache['loaded'] or time.time() - _cache['at'] > RELOAD_SECONDS:
                from models import SystemSetting
                row = SystemSetting.query.filter_by(key=CONFIG_KEY).first()
                try:
                    _cache['config'] = json.loads(row.value) if row and row.value else None
                except ValueError:
                    _cache['config'] = None
                _cache['loaded'] = True
                _cache['at'] = time.time()
    return _cache['config']


def reset_cache():
    _cache.update(loaded=False, config=None, at=0.0)


def refresh():
    """Fetch fresh settings and save them. Returns them, or None if the Platform could not be reached (old ones stay)."""
    if not is_linked():
        return None
    from models import SystemSetting, db
    try:
        res = _call('GET', '/api/instance/config', params={'version': os.environ.get('RAILWAY_GIT_COMMIT_SHA', '')[:12]})
        if res.status_code != 200:
            log.warning('platform config: HTTP %s', res.status_code)
            return None
        config = res.json()
    except (requests.RequestException, ValueError) as e:
        log.warning('platform config unreachable: %s', e)
        return None
    row = SystemSetting.query.filter_by(key=CONFIG_KEY).first() or SystemSetting(key=CONFIG_KEY)
    row.value = json.dumps(config)
    db.session.add(row)
    db.session.commit()
    with _lock:
        _cache.update(loaded=True, config=config, at=time.time())
    return config


# ── What the settings mean for this server ───────────────────────────────────

def suspended() -> bool:
    cfg = cached_config()
    return bool(cfg and cfg.get('status') == 'suspended')


def suspended_message() -> str:
    reason = ((cached_config() or {}).get('suspended_reason') or '').strip().rstrip('.')
    return 'This account is suspended' + (f': {reason}.' if reason else '.') + ' Please contact InspectPro.'


def ai_allowed() -> bool:
    """Linked companies need AI on their plan. Not linked (or no settings yet) means no restriction."""
    cfg = cached_config()
    return True if cfg is None else bool(cfg.get('ai_enabled'))


def gate(method: str, path: str):
    """Decide whether to refuse a request: None to carry on, or (body, status) to refuse it."""
    if method == 'OPTIONS' or not path.startswith('/api/') or path.startswith('/api/platform/'):
        return None
    if suspended():
        return {'error': suspended_message(), 'code': 'account_suspended'}, 403
    if method == 'POST' and path.startswith('/api/transcribe/') and not ai_allowed():
        return {'error': 'AI typing is not included in your plan. Please contact InspectPro to add it.',
                'code': 'ai_not_in_plan'}, 403
    return None


def transcription_rate():
    """This company's per-minute rate (GBP), or None."""
    cfg = cached_config() or {}
    return (cfg.get('rates') or {}).get('transcription_per_min_gbp')


def status() -> dict:
    cfg = cached_config()
    from services import profile
    if not is_linked():
        return {'linked': False, 'customer': profile.is_customer()}
    cfg = cfg or {}
    return {'linked': True, 'customer': profile.is_customer(), 'company': (cfg.get('company') or {}).get('name'), 'status': cfg.get('status'),
            'suspended_reason': cfg.get('suspended_reason'), 'plan': (cfg.get('tier') or {}).get('name'),
            'ai_enabled': ai_allowed(), 'rates': cfg.get('rates') or {}, 'have_settings': bool(cfg)}


# ── Usage ────────────────────────────────────────────────────────────────────

def usage_for(day: date) -> dict:
    """One day's usage numbers (UTC day): audio, tokens, new jobs, users and our raw provider cost. No contents."""
    from models import Inspection, TranscriptionUsage, User
    from services import rates
    start, end = datetime(day.year, day.month, day.day), datetime(day.year, day.month, day.day) + timedelta(days=1)
    rows = TranscriptionUsage.query.filter(TranscriptionUsage.created_at >= start, TranscriptionUsage.created_at < end).all()
    spoken = [r for r in rows if r.call_type in ('item', 'room', 'full')]
    return {
        'day': day.isoformat(),
        'audio_seconds': round(sum(r.audio_seconds or 0 for r in spoken), 1),
        'ai_input_tokens': sum(r.input_tokens or 0 for r in rows),
        'ai_output_tokens': sum(r.output_tokens or 0 for r in rows),
        'jobs': Inspection.query.filter(Inspection.created_at >= start, Inspection.created_at < end).count(),
        'users': User.query.count(),
        'raw_cost_gbp': round(sum(rates.row_cost_gbp(r) for r in rows), 4),
    }


def push_usage(day: date) -> bool:
    if not is_linked():
        return False
    try:
        res = _call('POST', '/api/instance/usage', json={**usage_for(day), 'version': os.environ.get('RAILWAY_GIT_COMMIT_SHA', '')[:12]})
        return res.status_code == 200
    except (requests.RequestException, ValueError) as e:
        log.warning('platform usage push failed: %s', e)
        return False
