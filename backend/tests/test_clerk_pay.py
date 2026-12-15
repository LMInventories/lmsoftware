"""Clerk tariff: which rule wins, how each method pays, and parity with the sheet's "Money owed"."""
from datetime import datetime
from types import SimpleNamespace as NS

import pytest
from flask_jwt_extended import create_access_token

from models import ClerkTariffRule, Inspection, Property, db
from routes.billing import billing_bp
from services import clerk_pay


def rule(id, method='fixed', amount=0, **scope):
    base = dict(user_id=None, role=None, client_id=None, job=None, min_beds=None, max_beds=None)
    return NS(id=id, method=method, amount=amount, **{**base, **scope})


ME = NS(id=7, role='clerk')
BOSS = NS(id=1, role='manager')


def pay(rules, user=ME, client=3, job='Check Out', beds=2, fee=120):
    return clerk_pay.clerk_pay(rules, user, client, job, beds, fee)


def test_methods():
    assert pay([rule(1, 'fixed', 60)]) == 60
    assert pay([rule(1, 'percent', 50)]) == 60
    assert pay([rule(1, 'fee_minus', 5)]) == 115
    assert pay([rule(1, 'fee_minus', 500)]) == 0            # never negative


def test_person_beats_role_beats_blanket():
    rules = [rule(1, 'fixed', 10), rule(2, 'fixed', 20, role='clerk'), rule(3, 'fixed', 30, user_id=7)]
    assert pay(rules) == 30
    assert pay(rules[:2]) == 20
    assert pay(rules[:1]) == 10
    assert pay(rules, user=NS(id=9, role='clerk')) == 20       # someone else: the role rule
    assert pay(rules, user=BOSS) == 10                         # a manager falls to the blanket rule


def test_more_specific_job_and_bedrooms_beat_broader_ones():
    rules = [rule(1, 'fixed', 50), rule(2, 'fixed', 55, job='Check Out'),
             rule(3, 'fixed', 65, job='Check Out', min_beds=2, max_beds=2)]
    assert pay(rules, beds=2) == 65
    assert pay(rules, beds=3) == 55
    assert pay(rules, job='Midterm') == 50


def test_client_rule_and_bedroom_range_edges():
    rules = [rule(1, 'fixed', 50), rule(2, 'fixed', 70, client_id=3), rule(3, 'fixed', 90, min_beds=4)]
    assert pay(rules) == 70
    assert pay(rules, client=99) == 50
    assert pay(rules, client=99, beds=4) == 90 and pay(rules, client=99, beds=3) == 50
    assert pay(rules, client=99, beds=None) == 50              # no bedrooms counts as a studio


def test_newest_rule_breaks_a_tie_and_no_fee_or_rule_gives_none():
    assert pay([rule(1, 'fixed', 10), rule(2, 'fixed', 20)]) == 20
    assert pay([]) is None
    assert pay([rule(1, 'fee_minus', 5)], fee=None) is None


# ── Through the API ──────────────────────────────────────────────────────────

@pytest.fixture()
def setup(app, world):
    app.register_blueprint(billing_bp, url_prefix='/api/billing')
    h = lambda u: {'Authorization': f"Bearer {create_access_token(identity=str(u.id))}"}
    return {**world, 'http': app.test_client(), 'h': h}


def _job(world, when, who, bedrooms=2, kind='check_in', paid=False, ref='X'):
    prop = Property(client_id=world['client'].id, address=f'{ref} Road', bedrooms=bedrooms)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=kind, reference_number=ref, inspector_id=who.id,
                      conduct_date=datetime.fromisoformat(when), created_at=datetime.fromisoformat(when), invoice_paid=paid)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_no_rules_means_no_pay_until_rates_are_set(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    _job(setup, '2026-01-05', setup['clerk'], ref='A')
    assert http.get('/api/billing/tariff', headers=h).get_json()['rules'] == []
    s = http.get('/api/billing/summary', headers=h).get_json()
    sam = next(c for c in s['clerks'] if c['clerk'] == 'Sam')
    assert sam['owed'] == 0 and sam['no_rate'] == 1
    assert http.get('/api/billing/ledger', headers=h).get_json()[0]['clerk_pay'] is None


def test_blanket_rate_sets_owed_and_office_share(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    for i in range(3):
        _job(setup, f'2026-01-0{5 + i}', setup['clerk'], ref=f'U{i}')           # 3 x £130 unpaid
    _job(setup, '2026-01-09', setup['clerk'], paid=True, ref='P')                # paid: not owed
    http.post('/api/billing/tariff', headers=h, json={'method': 'percent', 'amount': 50})
    s = http.get('/api/billing/summary', headers=h).get_json()
    sam = next(c for c in s['clerks'] if c['clerk'] == 'Sam')
    assert sam['owed'] == 3 * 65 and sam['jobs'] == 3 and sam['no_rate'] == 0
    assert s['office_fees_owed'] == 3 * 65


def test_individual_and_blanket_schemes_change_the_owed_total(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    _job(setup, '2026-01-05', setup['clerk'], ref='A')                          # £130 check in, 2 bed
    _job(setup, '2026-01-06', setup['manager'], ref='B')
    http.post('/api/billing/tariff', headers=h, json={'method': 'fee_minus', 'amount': 5})   # blanket rule
    http.post('/api/billing/tariff', headers=h, json={'user_id': setup['clerk'].id, 'method': 'fixed', 'amount': 65,
                                                       'job': 'Inventory & Check In', 'min_beds': 2, 'max_beds': 2})
    s = http.get('/api/billing/summary', headers=h).get_json()
    by = {c['clerk']: c for c in s['clerks']}
    assert by['Sam']['owed'] == 65 and by['Sam']['office_fee'] == 65
    assert by['Mia']['owed'] == 125                                      # managers get the blanket rule
    rows = http.get('/api/billing/ledger', headers=h).get_json()
    assert {r['reference']: r['clerk_pay'] for r in rows} == {'A': 65, 'B': 125}


def test_tariff_endpoints_are_staff_only_and_validated(setup):
    http, mh, ch = setup['http'], setup['h'](setup['manager']), setup['h'](setup['clerk'])
    assert http.get('/api/billing/tariff', headers=ch).status_code == 403
    assert http.post('/api/billing/tariff', headers=ch, json={'method': 'fixed', 'amount': 1}).status_code == 403
    listing = http.get('/api/billing/tariff', headers=mh).get_json()
    assert listing['rules'] == [] and listing['methods']
    assert {p['role'] for p in listing['people']} == {'manager', 'clerk'}
    for bad in [{'method': 'bonus', 'amount': 1}, {'method': 'percent', 'amount': 150}, {'method': 'fixed', 'amount': -1},
                {'method': 'fixed', 'amount': 'x'}, {'method': 'fixed', 'amount': 1, 'role': 'wizard'},
                {'method': 'fixed', 'amount': 1, 'min_beds': 3, 'max_beds': 1}, {'method': 'fixed', 'amount': 1, 'user_id': 999}]:
        assert http.post('/api/billing/tariff', headers=mh, json=bad).status_code == 400, bad


def test_rule_can_be_edited_and_deleted(setup):
    http, h = setup['http'], setup['h'](setup['manager'])
    made = http.post('/api/billing/tariff', headers=h, json={'role': 'clerk', 'method': 'percent', 'amount': 50}).get_json()
    changed = http.put(f"/api/billing/tariff/{made['id']}", headers=h,
                       json={'role': 'clerk', 'method': 'percent', 'amount': 45, 'job': 'Check Out'}).get_json()
    assert changed['amount'] == 45 and changed['job'] == 'Check Out'
    assert http.delete(f"/api/billing/tariff/{made['id']}", headers=h).get_json() == {'deleted': True}
    assert ClerkTariffRule.query.get(made['id']) is None
