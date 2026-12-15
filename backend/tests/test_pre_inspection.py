"""Per-client pre-inspection emails: who, when, once only, and the safety start date."""
from datetime import date, datetime

import pytest
from flask_jwt_extended import create_access_token

from models import ClientBillingProfile, EmailLog, Inspection, Property, db
from routes.billing import billing_bp
from services import billing, mailer, pre_inspection

TODAY = date(2026, 12, 15)


@pytest.fixture()
def setup(app, world, monkeypatch):
    app.register_blueprint(billing_bp, url_prefix='/api/billing')
    billing.seed_defaults()
    sent = []
    monkeypatch.setattr(mailer.ResendProvider, 'send',
                        lambda self, frm, to, subject, html, attachments, bcc=None, reply_to=None, inline_images=None:
                        (sent.append({'to': to, 'subject': subject, 'html': html, 'bcc': bcc}) or (True, 'id1', None)))
    h = lambda u: {'Authorization': f"Bearer {create_access_token(identity=str(u.id))}"}
    return {**world, 'sent': sent, 'http': app.test_client(), 'h': h}


def profile(world, **kw):
    base = dict(client_id=world['client'].id, pre_inspection_enabled=True, pre_inspection_start_date=date(2026, 12, 1),
                pre_inspection_recipients='lettings@example.com', pre_inspection_days=2)
    p = ClientBillingProfile(**{**base, **kw})
    db.session.add(p)
    db.session.commit()
    return p


def job(world, when, ref='J1', status='created', kind='check_in'):
    prop = Property(client_id=world['client'].id, address=f'{ref} Mill Lane', bedrooms=1)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=kind, reference_number=ref, status=status,
                      conduct_date=datetime.fromisoformat(when), created_at=datetime.fromisoformat(when))
    db.session.add(insp)
    db.session.commit()
    return insp


def test_sends_to_the_pre_inspection_recipients_two_days_ahead_with_standard_wording(setup):
    profile(setup, pre_inspection_recipients='a@example.com, b@example.com')
    job(setup, '2026-12-17', 'J1')                      # exactly 2 days after TODAY
    job(setup, '2026-12-18', 'J2')                      # not yet
    result = pre_inspection.run_daily(TODAY)
    assert [s.split()[0] for s in result['sent']] == ['J1'] and result['failed'] == []
    mail = setup['sent'][0]
    assert mail['to'] == ['a@example.com', 'b@example.com'] and mail['subject'] == 'Upcoming Property Inspection – Confirmation Required'
    assert 'Thursday 17 December 2026' in mail['html'] and 'J1 Mill Lane' in mail['html'] and 'Key arrangements unchanged' in mail['html']
    assert mail['bcc'] == ['info@lminventories.co.uk']


def test_each_job_is_emailed_once(setup):
    profile(setup)
    job(setup, '2026-12-17')
    pre_inspection.run_daily(TODAY)
    again = pre_inspection.run_daily(TODAY)
    assert again == {'sent': [], 'failed': []} and len(setup['sent']) == 1
    assert EmailLog.query.filter_by(kind='pre_inspection', status='sent').count() == 1


def test_failed_send_is_retried_next_run(setup, monkeypatch):
    profile(setup)
    job(setup, '2026-12-17')
    monkeypatch.setattr(mailer.ResendProvider, 'send', lambda *a, **k: (False, None, 'down'))
    assert pre_inspection.run_daily(TODAY)['failed'][0].endswith('down')
    monkeypatch.setattr(mailer.ResendProvider, 'send', lambda *a, **k: (True, 'ok', None))
    assert len(pre_inspection.run_daily(TODAY)['sent']) == 1


@pytest.mark.parametrize('kw', [dict(pre_inspection_enabled=False), dict(pre_inspection_start_date=None),
                                dict(pre_inspection_start_date=date(2026, 12, 16)), dict(pre_inspection_recipients='')])
def test_nothing_is_sent_unless_switched_on_with_a_start_date_and_recipients(setup, kw):
    profile(setup, **kw)
    job(setup, '2026-12-17')
    assert pre_inspection.run_daily(TODAY) == {'sent': [], 'failed': []} and setup['sent'] == []


@pytest.mark.parametrize('status,kind', [('cancelled', 'check_in'), ('complete', 'check_in'), ('created', 'heads_up')])
def test_cancelled_complete_and_heads_up_jobs_are_skipped(setup, status, kind):
    profile(setup)
    job(setup, '2026-12-17', status=status, kind=kind)
    assert pre_inspection.run_daily(TODAY)['sent'] == []


def test_days_ahead_wording_and_sender_come_from_the_profile(setup):
    profile(setup, pre_inspection_days=1, pre_inspection_subject='Visit {reference}', pre_inspection_body='Hi {address} on {date}',
            from_override='Office <office@example.com>', bcc='audit@example.com')
    job(setup, '2026-12-16', 'Z9')
    pre_inspection.run_daily(TODAY)
    mail = setup['sent'][0]
    assert mail['subject'] == 'Visit Z9' and 'Hi Z9 Mill Lane on Wednesday 16 December 2026' in mail['html']
    assert mail['bcc'] == ['audit@example.com']


def test_dry_run_setting_logs_without_sending_and_allows_a_real_send_later(setup):
    profile(setup)
    job(setup, '2026-12-17')
    billing.save_settings({'email_dry_run': True})
    pre_inspection.run_daily(TODAY)
    assert setup['sent'] == [] and EmailLog.query.one().status == 'dry_run'
    billing.save_settings({'email_dry_run': False})
    assert len(pre_inspection.run_daily(TODAY)['sent']) == 1


def test_preview_changes_nothing_and_endpoint_is_staff_only(setup):
    profile(setup)
    job(setup, (date.today().replace(year=date.today().year)).isoformat())     # not due: irrelevant to the preview shape
    http = setup['http']
    assert http.post('/api/billing/pre-inspection/run?dry=1', headers=setup['h'](setup['clerk'])).status_code == 403
    out = http.post('/api/billing/pre-inspection/run?dry=1', headers=setup['h'](setup['manager'])).get_json()
    assert set(out) == {'sent', 'failed'} and EmailLog.query.count() == 0


def test_profile_cannot_be_switched_on_without_a_start_date(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    cid = setup['client'].id
    res = http.put(f'/api/billing/profiles/{cid}', headers=h,
                   json={'pre_inspection_enabled': True, 'pre_inspection_recipients': 'a@example.com'})
    assert res.status_code == 400 and 'start' in res.get_json()['error']
    ok = http.put(f'/api/billing/profiles/{cid}', headers=h, json={
        'pre_inspection_enabled': True, 'pre_inspection_recipients': 'a@example.com', 'pre_inspection_start_date': '2026-12-20'})
    assert ok.status_code == 200 and ok.get_json()['pre_inspection_start_date'] == '2026-12-20'
