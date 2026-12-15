"""History import: sheet rows become financial history without duplicating jobs InspectPro already has."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from flask_jwt_extended import create_access_token

from models import HistoricalJob, Inspection, InspectionBilling, Property, db
from routes.billing import billing_bp
from services import billing, history_import


def row(**kw):
    base = dict(tab='2025', row=2, client='Acme', clerk='Sam', date=date(2025, 11, 3), reference='A1', address='1 Old Street',
                job_text='Inventory CI', job='Inventory & Check In', size='2', fee=Decimal('130.00'), typing=None, paid=False, app_id=None, invoiced=False)
    return {**base, **kw}


@pytest.fixture()
def setup(app, world, monkeypatch):
    app.register_blueprint(billing_bp, url_prefix='/api/billing')
    billing.seed_defaults()
    rows = []
    monkeypatch.setattr(history_import, 'read_sheet', lambda: (rows, None))
    h = lambda u: {'Authorization': f"Bearer {create_access_token(identity=str(u.id))}"}
    return {**world, 'http': app.test_client(), 'h': h, 'rows': rows}


def test_job_wording_and_value_parsing():
    assert history_import.normalise_job('CO PDF') == 'Check Out'
    assert history_import.normalise_job('Inventory CI') == 'Inventory & Check In'
    assert history_import.normalise_job('Something New') == 'Something New'
    assert history_import._date(45964) == date(2025, 11, 3) and history_import._date('03/11/2025') == date(2025, 11, 3)
    assert history_import._money('£1,234.50') == Decimal('1234.50') and history_import._money('#N/A') is None
    assert history_import._paid(True) and history_import._paid('Yes') and not history_import._paid('')


def test_dry_run_reports_and_writes_nothing(setup):
    setup['rows'].append(row())
    out = history_import.run(dry=True)
    assert out['new_history_jobs'] == 1 and out['dry_run'] and HistoricalJob.query.count() == 0
    assert out['new_by_year'] == {'2025': {'jobs': 1, 'fees': 130.0}}


def test_import_stores_history_and_is_safe_to_run_again(setup):
    setup['rows'] += [row(), row(row=3, reference='A2', address='2 Old Street', paid=True, typing=Decimal('5.40'))]
    assert history_import.run(dry=False)['new_history_jobs'] == 2
    again = history_import.run(dry=False)
    assert again['new_history_jobs'] == 0 and again['already_imported'] == 2 and HistoricalJob.query.count() == 2
    paid = HistoricalJob.query.filter_by(reference='A2').one()
    assert paid.paid and paid.typing_fee == Decimal('5.40') and paid.job == 'Inventory & Check In'


def test_identical_rows_are_both_kept_but_not_duplicated_on_rerun(setup):
    setup['rows'] += [row(), row(row=4)]
    history_import.run(dry=False)
    history_import.run(dry=False)
    assert HistoricalJob.query.count() == 2


def test_jobs_inspectpro_already_has_are_not_duplicated_but_money_is_brought_across(setup):
    prop = Property(client_id=setup['client'].id, address='9 New Road', bedrooms=2)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type='check_out', reference_number='N1',
                      conduct_date=datetime(2026, 6, 1), created_at=datetime(2026, 6, 1), inspector_id=setup['clerk'].id)
    db.session.add(insp)
    db.session.commit()
    # one row matched by App ID, one by address + job + date; the sheet says paid, typing 4.50 and a special fee
    setup['rows'] += [row(tab='2026', client='Acme', date=date(2026, 6, 1), reference='N1', address='9 New Road', job='Check Out',
                          job_text='CO', app_id=insp.id, paid=True, typing=Decimal('4.50'), fee=Decimal('99.00'))]
    out = history_import.run(dry=False)
    assert out['new_history_jobs'] == 0 and out['matched_inspectpro_jobs'] == 1
    assert out['reconciled'] == {'fee': 1, 'typing_fee': 1, 'paid': 1, 'invoice_sent': 0}
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).one()
    assert bill.typing_fee == Decimal('4.50') and bill.fee == Decimal('99.00') and bill.fee_source == 'manual'
    assert Inspection.query.get(insp.id).invoice_paid is True
    # fallback match (no App ID) also recognised
    setup['rows'][0]['app_id'] = None
    assert history_import.run(dry=True)['matched_inspectpro_jobs'] == 1


def test_clients_and_clerks_are_matched_and_unmatched_ones_reported(setup):
    setup['client'].company = 'Acme'
    db.session.commit()
    setup['rows'] += [row(client='Acme', clerk=setup['clerk'].name.split()[0]), row(row=3, reference='A9', client='Nobody Ltd', clerk='Zed')]
    out = history_import.run(dry=False)
    assert out['unmatched_clients'] == {'Nobody Ltd': 1} and out['unmatched_clerks'] == {'Zed': 1}
    first = HistoricalJob.query.filter_by(reference='A1').one()
    assert first.client_id == setup['client'].id and first.clerk_id == setup['clerk'].id


def test_ledger_and_summary_include_history_and_it_can_be_edited(setup):
    setup['rows'] += [row(fee=None, paid=False), row(row=3, reference='A2', address='2 Old Street', fee=Decimal('200'), paid=True, date=date(2026, 1, 5), tab='2026')]
    history_import.run(dry=False)
    h = setup['h'](setup['manager'])
    ledger = setup['http'].get('/api/billing/ledger', headers=h).get_json()
    assert [r['reference'] for r in ledger] == ['A2', 'A1'] and all(r['source'] == 'history' for r in ledger)
    no_fee = [r for r in ledger if r['reference'] == 'A1'][0]
    assert no_fee['fee'] == 130.0 and no_fee['fee_source'] == 'rate_card'               # worked out from the rate card
    assert [r['reference'] for r in setup['http'].get('/api/billing/ledger?year=2025', headers=h).get_json()] == ['A1']
    summary = setup['http'].get('/api/billing/summary', headers=h).get_json()
    assert {y['year']: y['jobs'] for y in summary['years']} == {'2025': 1, '2026': 1}
    assert summary['owed']['jobs'] == 1                                                  # only the unpaid one
    hid = no_fee['history_id']
    edited = setup['http'].put(f'/api/billing/history/{hid}', json={'paid': True, 'typing_fee': '5'}, headers=h).get_json()
    assert edited['paid'] is True and edited['typing_fee'] == 5.0
    assert setup['http'].put(f'/api/billing/history/{hid}', json={'fee': 'abc'}, headers=h).status_code == 400
    assert setup['http'].get('/api/billing/summary', headers=h).get_json()['owed']['jobs'] == 0


def test_import_endpoint_is_staff_only_and_reports_sheet_errors(setup, monkeypatch):
    assert setup['http'].post('/api/billing/history/import?dry=1', headers=setup['h'](setup['clerk'])).status_code == 403
    monkeypatch.setattr(history_import, 'read_sheet', lambda: (None, 'Google is not connected'))
    out = setup['http'].post('/api/billing/history/import', headers=setup['h'](setup['manager']))
    assert out.status_code == 502 and out.get_json()['error'] == 'Google is not connected'


def _job(setup, ref, address, when, kind='check_in', created=None):
    prop = Property(client_id=setup['client'].id, address=address, bedrooms=2)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=kind, reference_number=ref, conduct_date=when,
                      created_at=created or when, inspector_id=setup['clerk'].id)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_backdated_records_are_not_finance_jobs_and_never_absorb_a_sheet_row(setup):
    old = _job(setup, 'INS-9', '5 Old Lane', datetime(2024, 7, 31), created=datetime(2026, 7, 15))
    ok = _job(setup, 'INS-10', '6 New Lane', datetime(2026, 7, 14), created=datetime(2026, 7, 15))
    assert billing.is_backdated(old) and not billing.is_backdated(ok)
    h = setup['h'](setup['manager'])
    refs = [r['reference'] for r in setup['http'].get('/api/billing/ledger', headers=h).get_json()]
    assert refs == ['INS-10']
    years = [y['year'] for y in setup['http'].get('/api/billing/summary', headers=h).get_json()['years']]
    assert years == ['2026']


def test_rows_without_an_app_id_are_matched_by_reference_and_date_whatever_the_address_says(setup):
    insp = _job(setup, '11561', '40 Sunderland Pt, E16', datetime(2026, 5, 2), kind='check_out')
    setup['rows'].append(row(tab='2026', reference='11561', date=date(2026, 5, 2), address='40 Sunderland Point, 1 Hull Place, London, E16 2SN',
                             job='Check Out', job_text='Check Out', paid=True, fee=Decimal('120')))
    out = history_import.run(dry=False)
    assert out['new_history_jobs'] == 0 and out['matched_inspectpro_jobs'] == 1 and out['reconciled']['paid'] == 1
    assert db.session.get(Inspection, insp.id).invoice_paid is True


def test_a_job_is_claimed_by_one_row_only_and_a_few_days_drift_is_tolerated(setup):
    _job(setup, '13871', '25 Thomas Frye Court', datetime(2026, 7, 11))
    setup['rows'] += [row(tab='2026', reference='13871', date=date(2026, 7, 7), address='x', paid=True),
                      row(tab='2026', row=3, reference='13871', date=date(2026, 7, 8), address='y', paid=True)]
    out = history_import.run(dry=False)
    assert out['matched_inspectpro_jobs'] == 1 and out['new_history_jobs'] == 1


def test_earlier_wrong_history_copies_of_real_jobs_are_removed_on_the_next_run(setup):
    setup['rows'].append(row(tab='2026', reference='11553', date=date(2026, 5, 1), address='27 Felixstowe Court', paid=True))
    assert history_import.run(dry=False)['new_history_jobs'] == 1          # InspectPro has no such job yet: kept as history
    _job(setup, '11553', '27 Felixstowe Ct', datetime(2026, 5, 1))         # ...now it does (e.g. the match was missed before)
    out = history_import.run(dry=False)
    assert out['duplicates_removed'] == 1 and HistoricalJob.query.count() == 0 and out['reconciled']['paid'] == 1


def test_same_address_and_day_under_a_different_reference_is_the_same_job(setup):
    insp = _job(setup, 'INS-12', 'Flat 1 Brook House, 418a Hale End Road', datetime(2026, 4, 18))
    setup['rows'].append(row(tab='2026', reference='LM00072', date=date(2026, 4, 18), address='Flat 1 Brook House, 418a Hale End Road',
                             paid=True, invoiced=True))
    out = history_import.run(dry=False)
    assert out['new_history_jobs'] == 0 and out['matched_inspectpro_jobs'] == 1
    assert out['reconciled']['invoice_sent'] == 1
    assert InspectionBilling.query.filter_by(inspection_id=insp.id).one().invoice_sent is True


def test_invoice_sent_is_carried_for_history_and_can_be_toggled(setup):
    setup['rows'].append(row(invoiced=True))
    history_import.run(dry=False)
    h = setup['h'](setup['manager'])
    only = setup['http'].get('/api/billing/ledger', headers=h).get_json()[0]
    assert only['invoice_sent'] is True
    off = setup['http'].put(f"/api/billing/history/{only['history_id']}", json={'invoice_sent': False}, headers=h).get_json()
    assert off['invoice_sent'] is False


def test_jobs_still_to_happen_are_listed_but_not_counted_as_earnings(setup):
    from datetime import timedelta
    setup['rows'] += [row(), row(row=3, reference='F1', address='3 Future Street', date=date.today() + timedelta(days=9))]
    history_import.run(dry=False)
    h = setup['h'](setup['manager'])
    assert len(setup['http'].get('/api/billing/ledger', headers=h).get_json()) == 2
    years = setup['http'].get('/api/billing/summary', headers=h).get_json()['years']
    assert [(y['year'], y['jobs']) for y in years] == [('2025', 1)]


def test_address_with_a_postcode_added_is_still_the_same_place(setup):
    _job(setup, 'INS-12', 'Flat 1 Brook House, 418a Hale End Road', datetime(2026, 4, 18))
    setup['rows'].append(row(tab='2026', reference='LM00072', date=date(2026, 4, 18), address='Flat 1 Brook House, 418a Hale End Road, E4 9PB'))
    assert history_import.run(dry=True)['matched_inspectpro_jobs'] == 1
    assert history_import._same_place('1 high st', '10 high st') is False


def test_a_history_copy_whose_sheet_reference_was_later_edited_is_still_removed_once_the_job_exists(setup):
    setup['rows'].append(row(tab='2026', reference='LM00072', date=date(2026, 4, 18), address='Flat 1 Brook House, 418a Hale End Road, E4 9PB'))
    assert history_import.run(dry=False)['new_history_jobs'] == 1
    _job(setup, 'INS-12', 'Flat 1 Brook House, 418a Hale End Road', datetime(2026, 4, 18))
    setup['rows'][0]['reference'] = 'INS-12'                      # the sheet's reference was changed to the app's
    out = history_import.run(dry=False)
    assert out['duplicates_removed'] == 1 and HistoricalJob.query.count() == 0 and out['matched_inspectpro_jobs'] == 1


def test_a_history_row_with_no_matching_job_is_never_removed(setup):
    setup['rows'].append(row())
    history_import.run(dry=False)
    setup['rows'][0]['reference'] = 'RENAMED'
    out = history_import.run(dry=False)
    assert out['duplicates_removed'] == 0 and HistoricalJob.query.filter_by(reference='A1').count() == 1


def test_invoice_sent_is_read_from_the_email_column_not_the_generated_one():
    assert history_import._emailed('Invoice Email Sent') is True
    assert history_import._emailed('') is False and history_import._emailed(None) is False
    assert history_import._emailed('FALSE') is False


def test_a_wrongly_sent_mark_is_cleared_for_app_jobs_and_history_rows(setup):
    insp = _job(setup, 'INS-306', '28 Claremont Court', datetime(2026, 12, 1))
    db.session.add(InspectionBilling(inspection_id=insp.id, invoice_sent=True))      # set earlier from the "generated" column
    db.session.commit()
    setup['rows'] += [row(tab='2026', reference='INS-306', date=date(2026, 12, 1), address='28 Claremont Court', invoiced=False),
                      row(row=3, reference='H1', address='3 Old Street', invoiced=True)]
    first = history_import.run(dry=False)
    assert first['reconciled']['invoice_sent'] == 1                                  # the wrong tick on INS-306 is cleared
    wrong = HistoricalJob.query.filter_by(reference='H1').one()
    wrong.invoice_sent = False                                                       # a history row recorded the other way round
    db.session.commit()
    out = history_import.run(dry=False)
    assert InspectionBilling.query.filter_by(inspection_id=insp.id).one().invoice_sent is False
    assert HistoricalJob.query.filter_by(reference='H1').one().invoice_sent is True
    assert out['history_invoice_sent_corrected'] == 1


def test_an_invoice_the_app_itself_emailed_is_never_unmarked_by_the_sheet(setup):
    from models import Invoice
    insp = _job(setup, 'INS-400', '9 New Street', datetime(2026, 12, 2))
    db.session.add(Invoice(inspection_id=insp.id, number='INS-400', status='sent', total=Decimal('120'), net=Decimal('120'),
                           invoice_date=date(2026, 12, 2)))
    db.session.add(InspectionBilling(inspection_id=insp.id, invoice_sent=True))
    db.session.commit()
    setup['rows'].append(row(tab='2026', reference='INS-400', date=date(2026, 12, 2), address='9 New Street', invoiced=False))
    out = history_import.run(dry=False)
    assert out['reconciled']['invoice_sent'] == 0
    assert InspectionBilling.query.filter_by(inspection_id=insp.id).one().invoice_sent is True


def test_addresses_that_differ_by_an_inserted_town_are_the_same_place():
    a = history_import._norm_address('Flat 1 Brook House, 418a Hale End Road, E4 9PB')
    b = history_import._norm_address('Flat 1 Brook House, 418a Hale End Road, London, E4 9PB')
    assert history_import._same_place(a, b)
    assert not history_import._same_place(history_import._norm_address('Flat 1 Brook House, 418a Hale End Road, E4 9PB'),
                                          history_import._norm_address('Flat 2 Brook House, 418a Hale End Road, E4 9PB'))
