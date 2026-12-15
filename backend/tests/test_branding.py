"""Company branding: email layout, inline logo, and that report emails keep InspectPro's branding."""
import base64
import io

import pytest
from PIL import Image

from models import SystemSetting, db
from services import branding, email_layout, mailer


def _png(w=600, h=300, colour=(200, 30, 30, 255)):
    buf = io.BytesIO()
    Image.new('RGBA', (w, h), colour).save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


def _set(**kw):
    for k, v in kw.items():
        row = SystemSetting.query.filter_by(key=k).first() or SystemSetting(key=k)
        row.value = v
        db.session.add(row)
    db.session.commit()
    branding._cache.clear()


def test_branding_reads_general_settings_and_shrinks_the_logo(app):
    _set(logo=_png(), company_name='Acme Inventories', address_line1='1 High St', city='London', postcode='E1 1AA',
         email='hello@acme.test', phone='020 0000 0000', website='www.acme.test')
    b = branding.get_branding()
    assert b['name'] == 'Acme Inventories' and b['address_lines'] == ['1 High St', 'London E1 1AA']
    img = Image.open(io.BytesIO(b['logo']))
    assert img.format == 'PNG' and img.width <= 480 and b['logo_size'] == (img.width, img.height)


def test_billing_company_name_overrides_only_the_name(app):
    from services import billing
    _set(company_name='General Name')
    billing.save_settings({'company_name': 'Billing Name'})
    assert branding.get_branding()['name'] == 'Billing Name'


def test_layout_has_logo_cid_company_footer_and_no_inspectpro_footer(app):
    _set(logo=_png(), company_name='Acme Inventories', email='hello@acme.test', website='www.acme.test')
    page, inline = email_layout.wrap('<p>Hello</p>', 'Subject')
    assert 'cid:company-logo' in page and '<p>Hello</p>' in page
    assert 'Acme Inventories' in page and 'hello@acme.test' in page and 'https://www.acme.test' in page
    assert 'InspectPro' not in page
    assert inline[0][0] == 'company-logo' and inline[0][1][:4] == b'\x89PNG'


def test_layout_falls_back_to_the_company_name_without_a_logo(app):
    _set(logo='', company_name='Acme Inventories')
    page, inline = email_layout.wrap('<p>Hi</p>')
    assert inline == [] and 'cid:' not in page and 'Acme Inventories' in page


def test_a_broken_logo_never_breaks_the_email(app):
    _set(logo='data:image/png;base64,AAAA', company_name='Acme')
    page, inline = email_layout.wrap('<p>Hi</p>')
    assert inline == [] and 'Acme' in page


def test_inline_image_is_sent_with_a_content_id(app, monkeypatch):
    captured = {}

    class FakeEmails:
        @staticmethod
        def send(params):
            captured.update(params)
            return {'id': 'x'}
    import resend
    monkeypatch.setattr(resend, 'Emails', FakeEmails)
    monkeypatch.setenv('RESEND_API_KEY', 'k')
    ok, _, err = mailer.ResendProvider().send('a <a@b.co>', ['c@d.co'], 's', '<p>h</p>', [('f.pdf', b'x')],
                                              inline_images=[('company-logo', b'png', 'logo.png')])
    assert ok and err is None
    names = {a['filename']: a for a in captured['attachments']}
    assert names['logo.png']['content_id'] == 'company-logo' and 'content_id' not in names['f.pdf']


def test_report_emails_keep_inspectpro_branding():
    from routes import email_service
    page = email_service._wrap('<p>x</p>', 'T')
    assert 'ip-logo.png' in page and 'sent automatically by InspectPro' in page
