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
                job_text='Inventory CI', job='Inventory & Check In', size='2', fee=Decimal('130.00'), typing=None, paid=False, app_id=None)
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
                      conduct_date=datetime(2026, 6, 1), inspector_id=setup['clerk'].id)
    db.session.add(insp)
    db.session.commit()
    # one row matched by App ID, one by address + job + date; the sheet says paid, typing 4.50 and a special fee
    setup['rows'] += [row(tab='2026', client='Acme', date=date(2026, 6, 1), reference='N1', address='9 New Road', job='Check Out',
                          job_text='CO', app_id=insp.id, paid=True, typing=Decimal('4.50'), fee=Decimal('99.00'))]
    out = history_import.run(dry=False)
    assert out['new_history_jobs'] == 0 and out['matched_inspectpro_jobs'] == 1
    assert out['reconciled'] == {'fee': 1, 'typing_fee': 1, 'paid': 1}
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
