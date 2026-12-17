"""The link to the InspectPro Platform: dormant by default, gentle when the Platform is down, strict when told to be."""
import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from models import Inspection, SystemSetting, TranscriptionUsage, User, db
from services import platform, rates


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for name in ('PLATFORM_URL', 'PLATFORM_SECRET'):
        monkeypatch.delenv(name, raising=False)
    platform.reset_cache()
    yield
    platform.reset_cache()


def link(monkeypatch, config=None):
    monkeypatch.setenv('PLATFORM_URL', 'https://admin.example.test')
    monkeypatch.setenv('PLATFORM_SECRET', 'shh')
    platform.reset_cache()
    if config is not None:
        db.session.add(SystemSetting(key=platform.CONFIG_KEY, value=json.dumps(config)))
        db.session.commit()


def fake_response(status=200, body=None):
    return SimpleNamespace(status_code=status, json=lambda: body)


# ── Dormant when not linked ──────────────────────────────────────────────────

def test_not_linked_changes_nothing(app):
    assert platform.is_linked() is False and platform.cached_config() is None
    assert platform.suspended() is False and platform.ai_allowed() is True and platform.transcription_rate() is None
    assert platform.gate('POST', '/api/transcribe/room') is None
    assert platform.status() == {'linked': False, 'customer': False}
    assert platform.refresh() is None and platform.push_usage(date.today()) is False


def test_linked_but_no_settings_yet_fails_open(app, monkeypatch):
    link(monkeypatch)
    assert platform.suspended() is False and platform.ai_allowed() is True
    assert platform.gate('POST', '/api/transcribe/room') is None


# ── Suspension and plan ──────────────────────────────────────────────────────

def test_suspended_company_is_refused_everywhere_except_the_status_page(app, monkeypatch):
    link(monkeypatch, {'status': 'suspended', 'suspended_reason': 'Invoice overdue'})
    body, code = platform.gate('GET', '/api/inspections')
    assert code == 403 and body['code'] == 'account_suspended' and 'Invoice overdue' in body['error']
    assert platform.gate('POST', '/api/auth/login')[1] == 403
    assert platform.gate('GET', '/api/platform/status') is None
    assert platform.gate('OPTIONS', '/api/inspections') is None
    assert platform.gate('GET', '/health') is None


def test_active_company_is_not_refused(app, monkeypatch):
    link(monkeypatch, {'status': 'active', 'ai_enabled': True})
    assert platform.gate('GET', '/api/inspections') is None
    assert platform.gate('POST', '/api/transcribe/room') is None


def test_ai_features_need_ai_on_the_plan_but_reading_usage_still_works(app, monkeypatch):
    link(monkeypatch, {'status': 'active', 'ai_enabled': False})
    body, code = platform.gate('POST', '/api/transcribe/room')
    assert code == 403 and body['code'] == 'ai_not_in_plan'
    assert platform.gate('GET', '/api/transcribe/usage') is None
    assert platform.gate('POST', '/api/inspections') is None


def test_status_describes_the_link(app, monkeypatch):
    link(monkeypatch, {'company': {'name': 'Acme'}, 'status': 'active', 'tier': {'name': 'Pro'}, 'ai_enabled': True,
                       'rates': {'transcription_per_min_gbp': 0.1}})
    status = platform.status()
    assert status['linked'] and status['company'] == 'Acme' and status['plan'] == 'Pro' and status['rates']['transcription_per_min_gbp'] == 0.1
    assert platform.transcription_rate() == 0.1


# ── Fetching settings ────────────────────────────────────────────────────────

def test_refresh_saves_settings_so_they_survive_a_restart(app, monkeypatch):
    link(monkeypatch)
    monkeypatch.setattr(platform.requests, 'request', lambda *a, **k: fake_response(200, {'status': 'suspended', 'suspended_reason': 'x'}))
    assert platform.refresh()['status'] == 'suspended'
    platform.reset_cache()                                  # as if the server restarted
    assert platform.suspended() is True


def test_an_unreachable_platform_keeps_the_last_settings(app, monkeypatch):
    link(monkeypatch, {'status': 'suspended'})
    def boom(*a, **k):
        raise platform.requests.ConnectionError('down')
    monkeypatch.setattr(platform.requests, 'request', boom)
    assert platform.refresh() is None
    assert platform.suspended() is True


def test_a_refused_secret_keeps_the_last_settings_too(app, monkeypatch):
    link(monkeypatch, {'status': 'active', 'ai_enabled': False})
    monkeypatch.setattr(platform.requests, 'request', lambda *a, **k: fake_response(401, {}))
    assert platform.refresh() is None
    assert platform.ai_allowed() is False


# ── Usage ────────────────────────────────────────────────────────────────────

def _row(call_type, seconds=0, tin=0, tout=0, when=None):
    row = TranscriptionUsage(call_type=call_type, audio_seconds=seconds, input_tokens=tin, output_tokens=tout)
    row.created_at = when or datetime(2026, 12, 15, 10, 0)
    db.session.add(row)


def test_usage_for_a_day_counts_only_that_day_and_never_contents(app):
    db.session.add(User(name='A', email='a@example.com', password_hash='x', role='admin'))
    _row('item', 90, 1000, 200)
    _row('room', 30, 500, 100)
    _row('photo', 0, 2000, 300)
    _row('item', 600, when=datetime(2026, 12, 14, 23, 59))      # the day before
    db.session.commit()
    usage = platform.usage_for(date(2026, 12, 15))
    assert usage['audio_seconds'] == 120.0 and usage['ai_input_tokens'] == 3500 and usage['ai_output_tokens'] == 600
    assert usage['users'] == 1 and usage['raw_cost_gbp'] > 0
    assert set(usage) == {'day', 'audio_seconds', 'ai_input_tokens', 'ai_output_tokens', 'jobs', 'users', 'raw_cost_gbp'}


def test_raw_cost_matches_the_figure_settings_transcription_already_shows(app):
    _row('item', 120, 4000, 800)
    db.session.commit()
    row = TranscriptionUsage.query.first()
    assert round(rates.row_cost_gbp(row), 4) == row.to_dict()['cost_gbp']


def test_push_usage_sends_the_day_to_the_platform(app, monkeypatch):
    link(monkeypatch)
    sent = {}
    def capture(method, url, **kwargs):
        sent.update(method=method, url=url, auth=kwargs['headers']['Authorization'], body=kwargs['json'])
        return fake_response(200, {})
    monkeypatch.setattr(platform.requests, 'request', capture)
    assert platform.push_usage(date(2026, 12, 15)) is True
    assert sent['url'] == 'https://admin.example.test/api/instance/usage' and sent['auth'] == 'Bearer shh'
    assert sent['body']['day'] == '2026-12-15'


def test_customer_profile_starts_blank(app, monkeypatch):
    """A company's own server (INSTANCE_PROFILE=customer) starts with none of L&M's sections, fees or addresses."""
    from routes import fixed_sections as fs
    from services import billing, profile
    assert profile.is_customer() is False
    assert fs._start(fs.DEFAULT_FIXED_SECTIONS) == fs.DEFAULT_FIXED_SECTIONS      # L&M unchanged
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    assert profile.is_customer() is True
    assert fs._start(fs.DEFAULT_HEADS_UP_SECTIONS) == []
    assert platform.status() == {'linked': False, 'customer': True}


def test_a_second_process_sees_settings_saved_by_another(app, monkeypatch):
    """With several server processes only one runs the sync; the others must pick up what it saved."""
    link(monkeypatch, {'status': 'active', 'ai_enabled': False})
    assert platform.ai_allowed() is False            # this process has now loaded the old settings
    row = SystemSetting.query.filter_by(key=platform.CONFIG_KEY).first()
    row.value = json.dumps({'status': 'active', 'ai_enabled': True})     # another process saved new ones
    db.session.commit()
    assert platform.ai_allowed() is False            # still inside the reload window
    monkeypatch.setattr(platform, 'RELOAD_SECONDS', -1)
    assert platform.ai_allowed() is True             # window over: re-read, so the change shows
