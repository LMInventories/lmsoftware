"""Additional fee: an extra charged on one job, folded into the single invoice amount."""
from decimal import Decimal

from models import InspectionBilling, Invoice, db
from services import billing, invoicing

from tests.test_invoicing import job, profile, setup  # noqa: F401  (fixtures and helpers)


def put(setup, insp, amount, user='manager'):
    return setup['http'].put(f'/api/billing/additional-fee/{insp.id}', json={'amount': amount}, headers=setup['h'](setup[user]))


def test_the_extra_is_added_before_the_clients_uplift_and_the_invoice_shows_one_amount(setup):
    profile(setup, uplift_pct=10)
    insp = job(setup, '2026-12-10', 'LM200', bedrooms=1)          # 1 bed Inventory & Check In = 120
    assert put(setup, insp, 80).status_code == 200
    inv, _w, error = invoicing.generate_invoice(insp)
    assert error is None
    assert inv.net == Decimal('200.00') and inv.total == Decimal('220.00')          # (120 + 80) + 10%
    assert inv.job_label == 'Inventory & Check In'                                  # no mention of the extra
    assert invoicing.credit_amount(inv) == Decimal('-20.00')                         # the credit note still returns only the uplift


def test_without_an_extra_nothing_changes(setup):
    profile(setup, uplift_pct=0)
    inv, _w, error = invoicing.generate_invoice(job(setup, '2026-12-10', 'LM201', bedrooms=1))
    assert error is None and inv.total == Decimal('120.00')


def test_it_is_locked_once_an_invoice_exists_and_by_role(setup):
    profile(setup)
    insp = job(setup, '2026-12-10', 'LM202', bedrooms=1)
    assert put(setup, insp, 25, user='clerk').status_code == 403
    invoicing.generate_invoice(insp)
    res = put(setup, insp, 25)
    assert res.status_code == 409 and 'already been generated' in res.get_json()['error']
    got = setup['http'].get(f'/api/billing/additional-fee/{insp.id}', headers=setup['h'](setup['manager'])).get_json()
    assert got['locked'] is True and got['amount'] == 0


def test_validation_and_clearing(setup):
    insp = job(setup, '2026-12-10', 'LM203', bedrooms=1)
    assert put(setup, insp, -5).status_code == 400
    assert put(setup, insp, 'abc').status_code == 400
    assert put(setup, insp, 40).get_json()['amount'] == 40
    assert put(setup, insp, '').get_json()['amount'] == 0
    assert InspectionBilling.query.filter_by(inspection_id=insp.id).one().additional_fee is None


def test_finance_includes_the_extra_but_clerk_pay_uses_the_plain_fee(setup):
    profile(setup)
    insp = job(setup, '2026-12-10', 'LM204', bedrooms=1)
    put(setup, insp, 80)
    h = setup['h'](setup['manager'])
    row = [r for r in setup['http'].get('/api/billing/ledger', headers=h).get_json()['rows'] if r['inspection_id'] == insp.id][0] \
        if 'rows' in setup['http'].get('/api/billing/ledger', headers=h).get_json() else \
        [r for r in setup['http'].get('/api/billing/ledger', headers=h).get_json() if r['inspection_id'] == insp.id][0]
    assert row['fee'] == 200.0 and row['additional_fee'] == 80.0
    # typing 250 in the grid means 250 in total: the plain fee becomes 170, the extra stays 80
    res = setup['http'].put(f'/api/billing/ledger/{insp.id}', json={'fee': 250}, headers=h).get_json()
    assert res['fee'] == 250.0
    assert billing.fee_for_inspection(insp)[0] == Decimal('170.00')


def put_clerk(setup, insp, amount, user='manager'):
    return setup['http'].put(f'/api/billing/additional-clerk-fee/{insp.id}', json={'amount': amount}, headers=setup['h'](setup[user]))


def test_additional_clerk_fee_goes_on_the_clerks_pay_only(setup):
    from models import ClerkTariffRule
    db.session.add(ClerkTariffRule(method='percent', amount=50))
    db.session.commit()
    profile(setup)
    insp = job(setup, '2026-12-10', 'LM205', bedrooms=1)           # fee 120, clerk 50% = 60
    h = setup['h'](setup['manager'])
    rows = lambda: [r for r in setup['http'].get('/api/billing/ledger', headers=h).get_json()
                    if r['inspection_id'] == insp.id] if isinstance(setup['http'].get('/api/billing/ledger', headers=h).get_json(), list) \
        else [r for r in setup['http'].get('/api/billing/ledger', headers=h).get_json()['rows'] if r['inspection_id'] == insp.id]
    assert rows()[0]['clerk_pay'] == 60.0
    assert put_clerk(setup, insp, 15).status_code == 200
    r = rows()[0]
    assert r['clerk_pay'] == 75.0 and r['fee'] == 120.0 and r['additional_clerk_fee'] == 15.0
    inv, _w, error = invoicing.generate_invoice(insp)           # never on the invoice
    assert error is None and inv.total == Decimal('120.00')
    assert put_clerk(setup, insp, 10).status_code == 200         # still editable after the invoice


def test_additional_clerk_fee_is_hidden_from_clerks_and_validated(setup):
    insp = job(setup, '2026-12-10', 'LM206', bedrooms=1)
    assert put_clerk(setup, insp, 10, user='clerk').status_code == 403
    assert setup['http'].get(f'/api/billing/additional-clerk-fee/{insp.id}', headers=setup['h'](setup['clerk'])).status_code == 403
    assert put_clerk(setup, insp, -1).status_code == 400
    assert put_clerk(setup, insp, 'x').status_code == 400
