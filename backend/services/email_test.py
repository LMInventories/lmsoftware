"""Test emails: rehearse a client's real emails without involving the client.

Uses the client's real settings (wording, uplift, file type, credit note, bill-to block, sender) on a
made-up job, and sends ONLY to the address given. It never creates an invoice, never goes to the
client's own addresses or the BCC, ignores the dry-run switch (the whole point is to see a real
delivery), and is logged as kind test_invoice / test_pre_inspection so it never counts as a real send.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from services import billing, branding, email_layout, invoicing, mailer, pre_inspection

SAMPLE_ADDRESS = '1 Sample Street, London, E1 1AA'
SAMPLE_FEE = Decimal('100.00')
KINDS = ('invoice', 'pre_inspection')


def sample_invoice(client, profile, today: Optional[date] = None):
    """An Invoice built in memory only (never added to the session) from the client's real settings."""
    from models import Invoice
    settings = billing.get_settings()
    today = today or date.today()
    uplift = Decimal(str(profile.uplift_pct or 0)) if profile else Decimal(0)
    invoice_date, due_date = billing.invoice_dates(today, settings)
    return Invoice(
        id=0, inspection_id=0, client_id=client.id, number='TEST0001',
        job_label=billing.job_label('Inventory & Check In', settings), address=SAMPLE_ADDRESS,
        net=SAMPLE_FEE, uplift_pct=uplift, total=billing.with_uplift(SAMPLE_FEE, uplift),
        invoice_date=invoice_date, due_date=due_date, status='generated')


def _with_note(page: str, note: str) -> str:
    """Put the "this is a test" note at the top of the message body inside the branded page."""
    marker = 'line-height:1.65;">'
    return page.replace(marker, marker + note, 1) if marker in page else note + page


def _test_subject(subject: str) -> str:
    return f'[TEST] {subject}'


def send_test_invoice(client, profile, to) -> dict:
    invoice = sample_invoice(client, profile)
    subject, body, inline = invoicing.branded_email(invoice, profile)
    files = invoicing.files_for(invoice, profile)
    note = ('<p><i>This is a test from InspectPro using sample job details. It was sent only to this address, '
            'not to the client. The real email will be addressed to the client\'s invoice addresses.</i></p>')
    body = _with_note(body, note)
    ok, err = mailer.send_mail('test_invoice', to, _test_subject(subject), body,
                               [(name, data) for name, data, _m in files],
                               from_addr=(profile.from_override if profile else None) or None, dry_run=False,
                               inline_images=inline)
    return {'kind': 'invoice', 'ok': ok, 'error': err, 'subject': _test_subject(subject),
            'files': [name for name, _d, _m in files]}


def send_test_pre_inspection(client, profile, to) -> dict:
    settings = billing.get_settings()
    when = date.today() + timedelta(days=int((profile.pre_inspection_days if profile else 2) or 2))
    values = {'date': pre_inspection._long_date(when), 'address': SAMPLE_ADDRESS, 'reference': 'TEST0001',
              'client': client.company or client.name or '',
              'company': branding.company_name()}
    subject = (profile.pre_inspection_subject if profile and profile.pre_inspection_subject
               else pre_inspection.DEFAULT_SUBJECT)
    for key, value in values.items():
        subject = subject.replace('{' + key + '}', str(value))
    body, inline = email_layout.wrap(mailer.fill_template(
        (profile.pre_inspection_body if profile and profile.pre_inspection_body else pre_inspection.DEFAULT_BODY), values), subject)
    note = ('<p><i>This is a test from InspectPro using sample job details. It was sent only to this address, '
            'not to the client. The real email will be addressed to the client\'s pre-inspection addresses.</i></p>')
    ok, err = mailer.send_mail('test_pre_inspection', to, _test_subject(subject), _with_note(body, note),
                               from_addr=(profile.from_override if profile else None) or None, dry_run=False,
                               inline_images=inline)
    return {'kind': 'pre_inspection', 'ok': ok, 'error': err, 'subject': _test_subject(subject), 'files': []}


def send_tests(client, to, kinds=KINDS) -> list:
    profile = client.billing_profile
    out = []
    if 'invoice' in kinds:
        out.append(send_test_invoice(client, profile, to))
    if 'pre_inspection' in kinds:
        out.append(send_test_pre_inspection(client, profile, to))
    return out
