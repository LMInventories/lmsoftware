"""Invoices: numbers, uplift, files, the daily run's safety rules, sending and Drive."""
import io
from datetime import date, datetime

import pytest
from flask_jwt_extended import create_access_token

from models import ClientBillingProfile, EmailLog, Inspection, Invoice, Property, db
from routes.billing import billing_bp
from services import billing, invoicing, mailer


@pytest.fixture()
def setup(app, world, monkeypatch):
    app.register_blueprint(billing_bp, url_prefix='/api/billing')
    billing.seed_defaults()
    billing.save_settings({'payee_name': 'Miss R Lee', 'account_number': '12345678', 'sort_code': '11-22-33'})
    sent = []
    monkeypatch.setattr(mailer.ResendProvider, 'send',
                        lambda self, frm, to, subject, html, attachments, bcc=None, reply_to=None, inline_images=None:
                        (sent.append({'to': to, 'subject': subject, 'html': html, 'files': [a[0] for a in attachments],
                                      'bcc': bcc, 'from': frm}) or (True, 'msg1', None)))
    h = lambda u: {'Authorization': f"Bearer {create_access_token(identity=str(u.id))}"}
    return {**world, 'http': app.test_client(), 'h': h, 'sent': sent}


def profile(world, **kw):
    base = dict(client_id=world['client'].id, invoice_enabled=True, invoice_start_date=date(2026, 12, 1),
                invoice_recipients='accounts@example.com', save_to_drive=False)
    p = ClientBillingProfile(**{**base, **kw})
    db.session.add(p)
    db.session.commit()
    return p


def job(world, when='2026-12-10', ref='LM100', bedrooms=2, kind='check_in', address=None):
    prop = Property(client_id=world['client'].id, address=address or f'{ref} High Street', bedrooms=bedrooms)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=kind, reference_number=ref,
                      conduct_date=datetime.fromisoformat(when), created_at=datetime.fromisoformat(when), inspector_id=world['clerk'].id)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_invoice_freezes_fee_uplift_and_dates(setup):
    profile(setup, uplift_pct=10)
    inv, warnings, error = invoicing.generate_invoice(job(setup, '2026-12-10', 'LM100', bedrooms=2))
    assert error is None and warnings == []
    assert inv.number == 'LM100' and inv.job_label == 'Inventory & Check In'
    assert float(inv.net) == 130 and float(inv.total) == 143            # £130 + 10%
    assert inv.invoice_date == date(2026, 12, 11) and inv.due_date == date(2026, 12, 18)   # job date +1 and +8


def test_generating_twice_never_double_invoices(setup):
    profile(setup)
    insp = job(setup)
    first, _, _ = invoicing.generate_invoice(insp)
    second, _, _ = invoicing.generate_invoice(insp)
    assert first.id == second.id and Invoice.query.count() == 1


@pytest.mark.parametrize('what,expect', [
    ('no_ref', 'no reference'), ('no_fee', 'No fee is set'), ('no_date', 'no date')])
def test_cannot_invoice_without_the_basics(setup, what, expect):
    profile(setup)
    insp = job(setup, bedrooms=9 if what == 'no_fee' else 2)
    if what == 'no_ref':
        insp.reference_number = ''
    if what == 'no_date':
        insp.conduct_date = None
    db.session.commit()
    inv, _, error = invoicing.generate_invoice(insp)
    assert inv is None and expect in error


def test_files_follow_the_clients_format_and_credit_note(setup):
    p = profile(setup, invoice_format='both', credit_note_enabled=True, uplift_pct=10)
    inv, _, _ = invoicing.generate_invoice(job(setup, address='5 Test/Road: Flat 1'))
    names = [f[0] for f in invoicing.files_for(inv, p)]
    assert names == ['Invoice - Inventory & Check In - 5 Test Road Flat 1.pdf',
                     'Invoice - Inventory & Check In - 5 Test Road Flat 1.xlsx',
                     'Credit Note - Inventory & Check In - 5 Test Road Flat 1.pdf']
    p.invoice_format = 'xlsx'
    p.credit_note_enabled = False
    assert [f[0].rsplit('.', 1)[1] for f in invoicing.files_for(inv, p)] == ['xlsx']


def test_pdf_and_xlsx_contain_the_numbers(setup):
    profile(setup, uplift_pct=20)
    inv, _, _ = invoicing.generate_invoice(job(setup, bedrooms=3))          # £150 + 20% = £180
    pdf = invoicing.render_pdf(inv)
    assert pdf.startswith(b'%PDF')
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(invoicing.render_xlsx(inv)))['Invoice']
    assert ws['K3'].value == 'LM100' and ws['L22'].value == 180 and 'Account No: 12345678' in ws['I10'].value


def test_send_uses_client_recipients_files_subject_and_bcc(setup):
    profile(setup, invoice_recipients='a@example.com, b@example.com', invoice_format='pdf', bcc='audit@example.com')
    inv, _, _ = invoicing.generate_invoice(job(setup, address='9 Elm Road'))
    ok, err = invoicing.send_invoice(inv)
    assert ok and err is None and inv.status == 'sent' and inv.sent_at
    mail = setup['sent'][0]
    assert mail['to'] == ['a@example.com', 'b@example.com'] and mail['bcc'] == ['audit@example.com']
    assert mail['subject'] == 'Invoice Attached – 9 Elm Road' and mail['files'] == [invoicing.file_name('pdf', inv)]
    assert 'Please find attached the invoice' in mail['html']
    assert '<b>9 Elm Road</b>' in mail['html']                       # the script bolded the address


def test_custom_wording_is_used_and_escaped(setup):
    profile(setup, invoice_subject='Inv {reference}', invoice_body='Hi <b>{address}</b> total {total}')
    inv, _, _ = invoicing.generate_invoice(job(setup, address='A & B'))
    invoicing.send_invoice(inv)
    assert setup['sent'][0]['subject'] == 'Inv LM100'
    assert 'Hi &lt;b&gt;A &amp; B&lt;/b&gt; total £130.00' in setup['sent'][0]['html']


def test_dry_run_logs_but_leaves_the_invoice_unsent(setup):
    billing.save_settings({'email_dry_run': True})
    profile(setup)
    inv, _, _ = invoicing.generate_invoice(job(setup))
    ok, _ = invoicing.send_invoice(inv)
    assert ok and inv.status == 'generated' and setup['sent'] == []
    assert EmailLog.query.one().status == 'dry_run'


def test_failed_send_stays_unsent_with_the_reason(setup, monkeypatch):
    monkeypatch.setattr(mailer.ResendProvider, 'send', lambda *a, **k: (False, None, 'domain not verified'))
    profile(setup)
    inv, _, _ = invoicing.generate_invoice(job(setup))
    ok, err = invoicing.send_invoice(inv)
    assert not ok and err == 'domain not verified' and inv.status == 'generated'


# ── The daily run ────────────────────────────────────────────────────────────

def test_daily_run_skips_clients_not_switched_on_or_without_a_start_date(setup):
    profile(setup, invoice_enabled=False)
    job(setup, '2026-12-10')
    assert invoicing.run_daily(date(2026, 12, 15)) == {'generated': [], 'sent': [], 'failed': []}
    ClientBillingProfile.query.update({'invoice_enabled': True, 'invoice_start_date': None})
    db.session.commit()
    assert invoicing.run_daily(date(2026, 12, 15))['generated'] == []


def test_jobs_before_the_start_date_are_never_invoiced(setup):
    profile(setup, invoice_start_date=date(2026, 12, 8))
    job(setup, '2026-12-07', 'OLD')
    job(setup, '2026-12-09', 'NEW')
    result = invoicing.run_daily(date(2026, 12, 15))
    assert [r.split()[0] for r in result['generated']] == ['NEW'] and Invoice.query.count() == 1


def test_run_creates_invoices_only_on_the_day_of_the_job_and_sends_them_once(setup):
    profile(setup)
    job(setup, '2026-12-10', 'PAST')
    job(setup, '2026-12-20', 'FUTURE')
    first = invoicing.run_daily(date(2026, 12, 15))
    assert [g.split()[0] for g in first['generated']] == ['PAST'] and [s.split()[0] for s in first['sent']] == ['PAST']
    assert len(setup['sent']) == 1
    assert Invoice.query.filter_by(number='FUTURE').count() == 0          # nothing is made ahead of the day

    again = invoicing.run_daily(date(2026, 12, 15))
    assert again == {'generated': [], 'sent': [], 'failed': []} and len(setup['sent']) == 1   # no repeats

    eve = invoicing.run_daily(date(2026, 12, 19))
    assert eve == {'generated': [], 'sent': [], 'failed': []}
    later = invoicing.run_daily(date(2026, 12, 20))                         # the day itself: made and sent
    assert [g.split()[0] for g in later['generated']] == ['FUTURE'] and [s.split()[0] for s in later['sent']] == ['FUTURE']


def test_manual_send_rule_generates_but_never_auto_sends(setup):
    profile(setup, invoice_send_rule='manual')
    job(setup, '2026-12-10')
    result = invoicing.run_daily(date(2026, 12, 15))
    assert len(result['generated']) == 1 and result['sent'] == [] and setup['sent'] == []


def test_dry_preview_changes_nothing(setup):
    profile(setup)
    job(setup, '2026-12-10')
    result = invoicing.run_daily(date(2026, 12, 15), dry=True)
    assert len(result['generated']) == 1 and Invoice.query.count() == 0 and setup['sent'] == []


def test_one_bad_job_does_not_stop_the_rest(setup):
    profile(setup)
    job(setup, '2026-12-10', 'NOFEE', bedrooms=9)
    job(setup, '2026-12-10', 'GOOD')
    result = invoicing.run_daily(date(2026, 12, 15))
    assert [g.split()[0] for g in result['generated']] == ['GOOD'] and any('NOFEE' in f for f in result['failed'])


def test_drive_save_goes_to_the_clients_folder_when_connected(setup, monkeypatch):
    from services import google_drive
    calls = []
    monkeypatch.setattr(google_drive, 'is_drive_connected', lambda: True)
    monkeypatch.setattr(google_drive, 'upload_file',
                        lambda name, data, mime, folders: (calls.append((name, folders)) or (True, {'file_id': 'F1', 'url': ''})))
    profile(setup, save_to_drive=True, drive_folder_name='Invoice')
    inv, warnings, _ = invoicing.generate_invoice(job(setup))
    assert inv.drive_file_id == 'F1' and warnings == []
    assert calls[0][1] == ['InspectPro Invoices', 'Acme Lettings', 'Invoice']


def test_drive_off_or_disconnected_still_invoices(setup, monkeypatch):
    from services import google_drive
    monkeypatch.setattr(google_drive, 'is_drive_connected', lambda: False)
    profile(setup, save_to_drive=True)
    inv, warnings, error = invoicing.generate_invoice(job(setup))
    assert error is None and warnings == [] and inv.drive_file_id is None


def test_drive_failure_warns_but_keeps_the_invoice(setup, monkeypatch):
    from services import google_drive
    monkeypatch.setattr(google_drive, 'is_drive_connected', lambda: True)
    monkeypatch.setattr(google_drive, 'upload_file', lambda *a: (False, 'quota'))
    profile(setup, save_to_drive=True)
    inv, warnings, error = invoicing.generate_invoice(job(setup))
    assert inv is not None and error is None and warnings == ['Not saved to Drive: quota']


# ── Endpoints ────────────────────────────────────────────────────────────────

def test_endpoints_generate_download_send_and_are_staff_only(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    profile(setup)
    insp = job(setup)
    assert http.post(f'/api/billing/invoices/{insp.id}/generate', headers=setup['h'](setup['clerk'])).status_code == 403
    assert http.post(f'/api/billing/invoices/{insp.id}/send', headers=h).status_code == 400          # not generated yet
    made = http.post(f'/api/billing/invoices/{insp.id}/generate', headers=h).get_json()
    assert made['number'] == 'LM100' and made['total'] == 130
    pdf = http.get(f'/api/billing/invoices/{insp.id}/file', headers=h)
    assert pdf.status_code == 200 and pdf.data.startswith(b'%PDF') and 'attachment' in pdf.headers['Content-Disposition']
    assert http.get(f'/api/billing/invoices/{insp.id}/file?kind=xlsx', headers=h).status_code == 200
    assert http.get(f'/api/billing/invoices/{insp.id}/file?kind=zip', headers=h).status_code == 400
    assert http.post(f'/api/billing/invoices/{insp.id}/send', headers=h).get_json()['status'] == 'sent'
    assert http.post(f'/api/billing/invoices/{insp.id}/mark', headers=h, json={'status': 'void'}).get_json()['status'] == 'void'
    assert http.post(f'/api/billing/invoices/{insp.id}/send', headers=h).status_code == 400


def test_run_endpoint_dry_lists_without_changing(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    profile(setup)
    job(setup, '2026-12-10')
    out = http.post('/api/billing/invoices/run?dry=1', headers=h).get_json()
    assert len(out['generated']) == 1 and Invoice.query.count() == 0


def test_client_and_bold_placeholders_in_custom_wording(setup):
    profile(setup, invoice_body='Dear {client}, **{reference}** is {total}')
    inv, _, _ = invoicing.generate_invoice(job(setup))
    invoicing.send_invoice(inv)
    assert 'Dear Acme Lettings, <b>LM100</b> is £130.00' in setup['sent'][0]['html']


def test_email_defaults_endpoint_lists_wording_and_placeholders(setup):
    out = setup['http'].get('/api/billing/email-defaults', headers=setup['h'](setup['manager'])).get_json()
    assert out['invoice']['subject'] == 'Invoice Attached – {address}' and '{client}' not in out['invoice']['subject']
    assert 'client' in out['invoice']['placeholders'] and 'date' in out['pre_inspection']['placeholders']
    assert setup['http'].get('/api/billing/email-defaults', headers=setup['h'](setup['clerk'])).status_code == 403


def test_credit_note_credits_only_the_uplift(setup):
    from decimal import Decimal
    profile(setup, uplift_pct=10, credit_note_enabled=True)
    inv, _, _ = invoicing.generate_invoice(job(setup))
    assert invoicing.credit_amount(inv) == -(inv.total - inv.net)            # -10% of the fee
    assert invoicing.credit_amount(inv) == (inv.total * Decimal(-10) / Decimal(110)).quantize(Decimal('0.01'))
    assert invoicing.credit_note_number(inv) == f'{inv.number}CR'


def test_no_credit_note_when_there_is_no_uplift(setup):
    profile(setup, uplift_pct=0, credit_note_enabled=True, invoice_format='pdf')
    inv, _, _ = invoicing.generate_invoice(job(setup))
    assert len(invoicing.files_for(inv)) == 1


def test_test_email_goes_only_to_the_given_address_and_creates_no_invoice(setup):
    profile(setup, uplift_pct=10, credit_note_enabled=True, invoice_format='both',
            invoice_recipients='client@example.com', pre_inspection_recipients='client@example.com',
            bcc='bcc@example.com')
    billing.save_settings({'email_dry_run': True})                       # a test ignores dry-run
    out = setup['http'].post(f"/api/billing/profiles/{setup['client'].id}/test-email",
                             json={'to': 'info@example.com'}, headers=setup['h'](setup['manager']))
    assert out.status_code == 200
    kinds = {r['kind']: r for r in out.get_json()['results']}
    assert kinds['invoice']['ok'] and kinds['pre_inspection']['ok']
    assert len(kinds['invoice']['files']) == 3 and kinds['invoice']['subject'].startswith('[TEST]')
    assert Invoice.query.count() == 0
    assert len(setup['sent']) == 2
    for mail in setup['sent']:
        assert mail['to'] == ['info@example.com'] and not mail['bcc'] and mail['subject'].startswith('[TEST]')
    assert {e.kind for e in EmailLog.query.all()} == {'test_invoice', 'test_pre_inspection'}


def test_test_email_validates_address_and_permissions(setup):
    url = f"/api/billing/profiles/{setup['client'].id}/test-email"
    assert setup['http'].post(url, json={'to': 'nope'}, headers=setup['h'](setup['manager'])).status_code == 400
    assert setup['http'].post(url, json={'to': 'a@b.co'}, headers=setup['h'](setup['clerk'])).status_code == 403


def _mediabox(pdf: bytes):
    import re
    m = re.search(rb'/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]', pdf)
    return float(m.group(1)), float(m.group(2))


def _logo_setting():
    import base64
    from PIL import Image
    from models import SystemSetting
    from services import branding
    buf = io.BytesIO()
    Image.new('RGB', (400, 150), (20, 60, 160)).save(buf, 'PNG')
    db.session.add(SystemSetting(key='logo', value='data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()))
    db.session.commit()
    branding._cache.clear()


def test_orientation_default_and_per_client_override(setup):
    p = profile(setup, uplift_pct=10, credit_note_enabled=True, invoice_format='both')
    inv, _, _ = invoicing.generate_invoice(job(setup))
    w, h = _mediabox(invoicing.render_pdf(inv))
    assert h > w                                                   # portrait by default
    billing.save_settings({'invoice_orientation': 'landscape'})
    w, h = _mediabox(invoicing.render_pdf(inv))
    assert w > h                                                   # the global default applies
    p.invoice_orientation = 'portrait'
    db.session.commit()
    w, h = _mediabox(invoicing.render_pdf(inv))
    assert h > w                                                   # the client's own choice wins
    p.invoice_orientation = 'landscape'
    db.session.commit()
    w, h = _mediabox(invoicing.render_credit_note_pdf(inv))
    assert w > h


def test_orientation_is_validated_and_saved(setup):
    profile(setup)
    h = setup['h'](setup['manager'])
    assert setup['http'].put('/api/billing/settings', json={'invoice_orientation': 'diagonal'}, headers=h).status_code == 400
    assert setup['http'].put('/api/billing/settings', json={'invoice_orientation': 'landscape'}, headers=h).get_json()['invoice_orientation'] == 'landscape'
    url = f"/api/billing/profiles/{setup['client'].id}"
    assert setup['http'].put(url, json={'invoice_orientation': 'sideways'}, headers=h).status_code == 400
    out = setup['http'].put(url, json={'invoice_orientation': 'portrait'}, headers=h).get_json()
    assert out['invoice_orientation'] == 'portrait'
    assert setup['http'].put(url, json={'invoice_orientation': ''}, headers=h).get_json()['invoice_orientation'] == ''


def test_logo_appears_on_pdf_and_xlsx_and_files_still_render_without_one(setup):
    profile(setup, invoice_format='both')
    inv, _, _ = invoicing.generate_invoice(job(setup))
    plain_pdf, plain_xlsx = invoicing.render_pdf(inv), invoicing.render_xlsx(inv)
    _logo_setting()
    assert len(invoicing.render_pdf(inv)) > len(plain_pdf)          # an embedded image makes it bigger
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(invoicing.render_xlsx(inv))).active
    assert len(ws._images) == 1 and ws.page_setup.orientation == 'portrait'
    assert len(load_workbook(io.BytesIO(plain_xlsx)).active._images) == 0


def test_invoice_email_is_branded_with_an_inline_logo(setup):
    profile(setup)
    _logo_setting()
    inv, _, _ = invoicing.generate_invoice(job(setup))
    subject, page, inline = invoicing.branded_email(inv, profile_of(setup))
    assert 'cid:company-logo' in page and inline[0][0] == 'company-logo' and 'InspectPro' not in page


def profile_of(world):
    return ClientBillingProfile.query.filter_by(client_id=world['client'].id).first()


def test_delayed_send_rule_holds_the_email_until_n_days_after_the_job(setup):
    profile(setup, invoice_send_rule='after_3')
    job(setup, '2026-12-10')
    early = invoicing.run_daily(date(2026, 12, 12))            # 2 days after: made, not sent
    assert len(early['generated']) == 1 and early['sent'] == [] and setup['sent'] == []
    due = invoicing.run_daily(date(2026, 12, 13))              # 3 days after: sent
    assert len(due['sent']) == 1 and len(setup['sent']) == 1
    assert invoicing.run_daily(date(2026, 12, 14))['sent'] == []   # never twice


def test_delayed_rule_sends_a_new_invoice_straight_away_once_the_delay_has_passed(setup):
    profile(setup, invoice_send_rule='after_7')
    job(setup, '2026-12-01')
    result = invoicing.run_daily(date(2026, 12, 15))           # first seen late: made and sent in one run
    assert len(result['generated']) == 1 and len(result['sent']) == 1


def test_send_delay_values(app):
    from types import SimpleNamespace as P
    assert [invoicing.send_delay(P(invoice_send_rule=r)) for r in ('same_day', 'after_1', 'after_7', 'manual', 'junk')] == [0, 1, 7, None, None]
