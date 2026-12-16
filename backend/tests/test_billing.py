"""Fee, uplift, rate card and mailer behaviour: the rules the sheet and Apps Script used to hold."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from models import db, Client, Property, Inspection, InspectionBilling, ClientBillingProfile, EmailLog
from services import billing, mailer


def _job(bedrooms=2, inspection_type='check_in', client_name='Yellands', profile=None):
    client = Client(name=client_name, email='c@example.com', company=client_name)
    db.session.add(client)
    db.session.flush()
    if profile is not None:
        db.session.add(ClientBillingProfile(client_id=client.id, **profile))
    prop = Property(client_id=client.id, address='1 Test St', bedrooms=bedrooms)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=inspection_type)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_uplift_matches_script_rules(app):
    assert billing.with_uplift(130, 10) == Decimal('143.00')    # Hunters Camberwell
    assert billing.with_uplift(150, 20) == Decimal('180.00')    # Spencer James
    assert billing.with_uplift(120, 0) == Decimal('120.00')


def test_size_key_treats_missing_bedrooms_as_studio():
    assert billing.size_key(None) == 'Studio'
    assert billing.size_key(0) == 'Studio'
    assert billing.size_key(3) == '3'


def test_invoice_dates_default_to_plus_1_and_plus_8():
    assert billing.invoice_dates(date(2026, 12, 14), billing._DEFAULT_SETTINGS) == \
        (date(2026, 12, 15), date(2026, 12, 22))


def test_fee_comes_from_default_rate_card(app):
    billing.seed_defaults()
    assert billing.fee_for_inspection(_job(2, 'check_in')) == (Decimal('130.00'), 'rate_card')
    assert billing.fee_for_inspection(_job(1, 'check_out')) == (Decimal('110.00'), 'rate_card')
    assert billing.fee_for_inspection(_job(None, 'check_in')) == (Decimal('120.00'), 'rate_card')   # studio


def test_unknown_size_needs_a_person(app):
    billing.seed_defaults()
    fee, source = billing.fee_for_inspection(_job(9, 'check_in'))
    assert fee is None and source == 'none'


def test_typed_in_fee_wins(app):
    billing.seed_defaults()
    insp = _job(2, 'check_in')
    db.session.add(InspectionBilling(inspection_id=insp.id, fee=99, fee_source='manual'))
    db.session.commit()
    assert billing.fee_for_inspection(insp) == (Decimal('99.00'), 'manual')


def test_seed_is_safe_to_repeat(app):
    assert billing.seed_defaults() == {'rate_card': True, 'settings': True}
    assert billing.seed_defaults() == {'rate_card': False, 'settings': False}


def test_settings_only_accept_known_keys(app):
    billing.seed_defaults()
    saved = billing.save_settings({'sort_code': '11-22-33', 'nonsense': 1})
    assert saved['sort_code'] == '11-22-33' and 'nonsense' not in saved
    assert billing.get_settings()['sort_code'] == '11-22-33'


def test_new_profile_defaults_keep_invoicing_off_and_drive_on(app):
    insp = _job()
    profile = billing.get_profile(insp.property.client_id)
    assert profile.invoice_enabled is False
    assert profile.save_to_drive is True
    assert profile.invoice_format == 'pdf'


def test_split_addresses_handles_the_script_style_lists():
    assert mailer.split_addresses('a@x.com, b@x.com ;a@x.com') == ['a@x.com', 'b@x.com']
    assert mailer.invalid_addresses('a@x.com, nope') == ['nope']


def test_dry_run_logs_and_does_not_send(app, monkeypatch):
    monkeypatch.setattr(mailer.ResendProvider, 'send', lambda *a, **k: (_ for _ in ()).throw(AssertionError('sent')))
    ok, err = mailer.send_mail('invoice', 'a@x.com', 'Hi', '<p>x</p>', dry_run=True)
    assert (ok, err) == (True, None)
    assert EmailLog.query.one().status == 'dry_run'


def test_failed_send_is_logged_with_reason(app, monkeypatch):
    monkeypatch.setattr(mailer.ResendProvider, 'send', lambda *a, **k: (False, None, 'boom'))
    billing.seed_defaults()
    ok, err = mailer.send_mail('invoice', 'a@x.com', 'Hi', '<p>x</p>')
    assert (ok, err) == (False, 'boom')
    row = EmailLog.query.one()
    assert row.status == 'failed' and row.error == 'boom'


def test_bad_address_is_rejected_before_sending(app):
    billing.seed_defaults()
    ok, err = mailer.send_mail('invoice', 'not-an-email', 'Hi', '<p>x</p>')
    assert ok is False and 'Invalid address' in err


def _special(client_id, lines, applies_from=None):
    from models import RateCard, RateCardLine
    card = RateCard(name='special', kind='customer', is_default=False)
    db.session.add(card)
    db.session.flush()
    for job, size, fee in lines:
        db.session.add(RateCardLine(rate_card_id=card.id, job=job, size=size, fee=fee))
    profile = billing.get_profile(client_id)
    profile.rate_card_id = card.id
    profile.special_rates_from = applies_from
    db.session.commit()


def test_special_rate_beats_standard_and_other_lines_fall_back(app):
    billing.seed_defaults()
    insp = _job(2, 'check_in')
    _special(insp.property.client_id, [('Inventory & Check In', '2', 100)])
    assert billing.fee_for_inspection(insp) == (Decimal('100.00'), 'rate_card')
    other = _job(1, 'check_out', client_name='Other')
    assert billing.fee_for_inspection(other) == (Decimal('110.00'), 'rate_card')   # untouched client
    _special(insp.property.client_id, [('Inventory & Check In', '3', 150)])
    assert billing.fee_for_inspection(insp) == (Decimal('130.00'), 'rate_card')    # no 2-bed special line: standard


def test_special_rates_ignore_jobs_before_the_start_day(app):
    billing.seed_defaults()
    insp = _job(2, 'check_in')
    insp.conduct_date = date(2026, 12, 1)
    db.session.commit()
    _special(insp.property.client_id, [('Inventory & Check In', '2', 100)], applies_from=date(2026, 12, 10))
    assert billing.fee_for_inspection(insp) == (Decimal('130.00'), 'rate_card')
    insp.conduct_date = date(2026, 12, 10)
    db.session.commit()
    assert billing.fee_for_inspection(insp) == (Decimal('100.00'), 'rate_card')
