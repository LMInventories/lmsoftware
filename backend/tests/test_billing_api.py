"""Billing settings and client profile endpoints: admin/manager only, validated, never overwriting."""
import pytest
from flask_jwt_extended import create_access_token

from models import Client, ClientBillingProfile, db
from routes.billing import billing_bp


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(billing_bp, url_prefix='/api/billing')

    def headers(user):
        return {'Authorization': f"Bearer {create_access_token(identity=str(user.id))}"}

    return {**world, 'http': app.test_client(), 'headers': headers}


def test_clerk_cannot_read_or_change_billing(setup):
    http, h = setup['http'], setup['headers'](setup['clerk'])
    assert http.get('/api/billing/settings', headers=h).status_code == 403
    assert http.put('/api/billing/profiles/%d' % setup['client'].id, json={}, headers=h).status_code == 403


def test_profile_is_created_with_invoicing_off_and_drive_on(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    body = http.get('/api/billing/profiles/%d' % setup['client'].id, headers=h).get_json()
    assert body['invoice_enabled'] is False and body['save_to_drive'] is True and body['invoice_format'] == 'pdf'


def test_manager_edits_recipients_uplift_format_and_drive(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    cid = setup['client'].id
    res = http.put(f'/api/billing/profiles/{cid}', headers=h, json={
        'invoice_enabled': True, 'invoice_start_date': '2026-12-01', 'invoice_recipients': 'a@x.com; b@x.com, a@x.com',
        'pre_inspection_recipients': 'lettings@x.com', 'uplift_pct': '20',
        'invoice_format': 'xlsx', 'save_to_drive': False})
    body = res.get_json()
    assert res.status_code == 200
    assert body['invoice_recipients'] == 'a@x.com, b@x.com'
    assert body['pre_inspection_recipients'] == 'lettings@x.com'
    assert body['uplift_pct'] == 20 and body['invoice_format'] == 'xlsx' and body['save_to_drive'] is False


@pytest.mark.parametrize('bad', [
    {'invoice_format': 'docx'}, {'uplift_pct': 150}, {'uplift_pct': 'ten'},
    {'invoice_recipients': 'not-an-email'}, {'invoice_send_rule': 'sometimes'},
    {'pre_inspection_days': -1}, {'rate_card_id': 999},
])
def test_bad_values_are_refused(setup, bad):
    http, h = setup['http'], setup['headers'](setup['manager'])
    assert http.put('/api/billing/profiles/%d' % setup['client'].id, headers=h, json=bad).status_code == 400


def test_cannot_turn_invoicing_on_without_a_recipient(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    cid = setup['client'].id
    assert http.put(f'/api/billing/profiles/{cid}', headers=h, json={'invoice_enabled': True}).status_code == 400
    assert http.put(f'/api/billing/profiles/{cid}', headers=h, json={'invoice_enabled': True, 'invoice_recipients': 'a@x.com'}).status_code == 400   # no start date
    assert http.get(f'/api/billing/profiles/{cid}', headers=h).get_json()['invoice_enabled'] is False


def test_settings_round_trip_and_validation(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    res = http.put('/api/billing/settings', headers=h,
                   json={'payee_name': 'Miss R Lee', 'sort_code': '11-22-33', 'email_dry_run': True})
    assert res.status_code == 200
    assert http.get('/api/billing/settings', headers=h).get_json()['email_dry_run'] is True
    assert http.put('/api/billing/settings', headers=h, json={'due_days_final': 'x'}).status_code == 400


def test_rate_card_edit_replaces_lines(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    assert len(http.get('/api/billing/rate-card', headers=h).get_json()['lines']) > 20
    res = http.put('/api/billing/rate-card', headers=h, json={'lines': [
        {'job': 'Check Out', 'size': '1', 'fee': 115}]})
    assert res.get_json()['lines'] == [{'job': 'Check Out', 'size': '1', 'fee': 115.0}]


SUPPLIED = {'clients': {
    'Spencer James': {'uplift_pct': 20, 'drive_folder_name': 'Invoice', 'invoice_enabled': True,
                      'invoice_recipients': 'a@example.com, accounts@example.com',
                      'pre_inspection_recipients': 'a@example.com'},
    'Yellands': {'invoice_format': 'xlsx', 'invoice_recipients': 'y@example.com'},
    'Easthaus': {'invoice_recipients': 'e@example.com'},
}}


def test_import_fills_known_clients_once_and_never_overwrites(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    db.session.add_all([Client(name='Spencer James', email='s@x.com', company='Spencer James'),
                        Client(name='Jackie', email='j@x.com', company='Yellands Estates')])
    db.session.commit()

    first = http.post('/api/billing/import-script-defaults', headers=h, json=SUPPLIED).get_json()
    assert sorted(first['created']) == ['Spencer James', 'Yellands']
    assert first['no_matching_client'] == ['Easthaus']

    sj = ClientBillingProfile.query.join(Client).filter(Client.company == 'Spencer James').one()
    assert sj.uplift_pct == 20 and sj.drive_folder_name == 'Invoice'
    assert sj.invoice_enabled is False and sj.pre_inspection_enabled is False   # forced off
    assert 'accounts@' in sj.invoice_recipients and 'accounts@' not in sj.pre_inspection_recipients

    sj.uplift_pct = 5
    db.session.commit()
    second = http.post('/api/billing/import-script-defaults', headers=h, json=SUPPLIED).get_json()
    assert second['created'] == [] and sorted(second['already_had_profile']) == ['Spencer James', 'Yellands']
    assert ClientBillingProfile.query.join(Client).filter(Client.company == 'Spencer James').one().uplift_pct == 5


def test_import_refuses_bad_values_and_empty_requests(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    assert http.post('/api/billing/import-script-defaults', headers=h, json={}).status_code == 400
    bad = {'clients': {'Yellands': {'invoice_recipients': 'nope'}}}
    assert http.post('/api/billing/import-script-defaults', headers=h, json=bad).status_code == 400


# ── Finance ledger ───────────────────────────────────────────────────────────

def _job(world, when, kind='check_in', bedrooms=2, ref='LM1', paid=False):
    from datetime import datetime
    from models import Inspection, Property
    prop = Property(client_id=world['client'].id, address=f'{ref} Road', bedrooms=bedrooms)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type=kind, reference_number=ref,
                      conduct_date=datetime.fromisoformat(when), created_at=datetime.fromisoformat(when), invoice_paid=paid)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_ledger_lists_jobs_with_fees_and_skips_non_billable(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    _job(setup, '2026-03-02', ref='A')
    _job(setup, '2026-03-05', kind='heads_up', ref='B')
    _job(setup, '2025-06-01', kind='check_out', bedrooms=1, ref='C')
    rows = http.get('/api/billing/ledger', headers=h).get_json()
    assert [r['reference'] for r in rows] == ['A', 'C']
    assert rows[0]['fee'] == 130 and rows[0]['job'] == 'Inventory & Check In' and rows[0]['fee_source'] == 'rate_card'
    only_2025 = http.get('/api/billing/ledger?year=2025', headers=h).get_json()
    assert [r['reference'] for r in only_2025] == ['C']


def test_ledger_needs_manager_and_validates_filters(setup):
    http = setup['http']
    assert http.get('/api/billing/ledger', headers=setup['headers'](setup['clerk'])).status_code == 403
    assert http.get('/api/billing/ledger?year=abc', headers=setup['headers'](setup['manager'])).status_code == 400


def test_typed_fee_typing_and_paid_are_saved_and_fee_can_revert(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    insp = _job(setup, '2026-03-02', ref='A')
    res = http.put(f'/api/billing/ledger/{insp.id}', headers=h,
                   json={'fee': '99.5', 'typing_fee': 10, 'paid': True}).get_json()
    assert res['fee'] == 99.5 and res['fee_source'] == 'manual' and res['typing_fee'] == 10 and res['paid'] is True
    back = http.put(f'/api/billing/ledger/{insp.id}', headers=h, json={'fee': ''}).get_json()
    assert back['fee'] == 130 and back['fee_source'] == 'rate_card'
    assert http.put(f'/api/billing/ledger/{insp.id}', headers=h, json={'fee': -5}).status_code == 400
    assert http.put(f'/api/billing/ledger/{insp.id}', headers=h, json={'typing_fee': 'x'}).status_code == 400


def test_summary_matches_the_sheet_dashboard_shape(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    _job(setup, '2026-03-02', ref='A', paid=True)
    _job(setup, '2026-04-02', ref='B')
    _job(setup, '2025-06-01', kind='check_out', bedrooms=1, ref='C')
    s = http.get('/api/billing/summary', headers=h).get_json()
    assert s['years'] == [{'year': '2025', 'jobs': 1, 'earnings': 110.0},
                          {'year': '2026', 'jobs': 2, 'earnings': 260.0}]
    assert s['total_earnings'] == 370.0
    assert s['clients'][0]['jobs'] == 3 and s['clients'][0]['avg_per_month'] == 1.0
    assert s['owed'] == {'amount': 240.0, 'jobs': 2}      # B and C are past and unpaid


def test_finance_queries_never_load_the_big_inspection_columns(app, world, monkeypatch):
    """Production's report_data is ~700 MB across the table: the ledger, invoice run and pre-inspection
    run must not select it (that made the Finance page time out)."""
    from sqlalchemy import event
    from models import db
    from services import invoicing, pre_inspection
    from routes import billing as routes_billing
    from datetime import date
    from models import ClientBillingProfile
    db.session.add(ClientBillingProfile(client_id=world['client'].id, invoice_enabled=True, invoice_start_date=date(2026, 1, 1),
                                        invoice_recipients='a@b.co', pre_inspection_enabled=True,
                                        pre_inspection_start_date=date(2026, 1, 1), pre_inspection_recipients='a@b.co'))
    db.session.commit()
    seen = []

    @event.listens_for(db.engine, 'before_cursor_execute')
    def grab(conn, cursor, statement, *a):
        if 'FROM inspections' in statement:
            seen.append(statement)
    try:
        routes_billing._ledger_query(2026).all()
        invoicing.due_actions()
        pre_inspection.due_jobs()
    finally:
        event.remove(db.engine, 'before_cursor_execute', grab)
    assert len(seen) >= 3, 'expected the ledger, invoice and pre-inspection queries to run'
    for statement in seen:
        select_list = statement.split(' FROM ')[0]
        assert 'report_data' not in select_list and 'internal_notes' not in select_list


def test_ledger_and_summary_query_count_does_not_grow_with_the_number_of_jobs(app, world):
    """A query per job made the Finance page take many seconds against the remote database."""
    from datetime import datetime
    from flask_jwt_extended import create_access_token
    from sqlalchemy import event
    from models import Inspection, Property, db
    from routes.billing import billing_bp as bp
    from services import billing as billing_service
    app.register_blueprint(bp, url_prefix='/api/billing') if 'billing' not in app.blueprints else None
    billing_service.seed_defaults()
    http = app.test_client()
    h = {'Authorization': f"Bearer {create_access_token(identity=str(world['manager'].id))}"}

    def add(n, tag):
        for i in range(n):
            prop = Property(client_id=world['client'].id, address=f'{tag}{i} Road', bedrooms=2)
            db.session.add(prop)
            db.session.flush()
            db.session.add(Inspection(property_id=prop.id, inspection_type='check_out', reference_number=f'{tag}{i}',
                                      conduct_date=datetime(2026, 6, 1), created_at=datetime(2026, 6, 1), inspector_id=world['clerk'].id))
        db.session.commit()

    def queries(url):
        seen = []

        @event.listens_for(db.engine, 'before_cursor_execute')
        def grab(conn, cursor, statement, *a):
            seen.append(statement)
        try:
            assert http.get(url, headers=h).status_code == 200
        finally:
            event.remove(db.engine, 'before_cursor_execute', grab)
        return len(seen)

    add(2, 'a')
    few = (queries('/api/billing/ledger?year=2026'), queries('/api/billing/summary'))
    add(12, 'b')
    many = (queries('/api/billing/ledger?year=2026'), queries('/api/billing/summary'))
    assert many == few


def test_a_job_can_be_taken_out_of_finance_as_a_test(app, world):
    from datetime import datetime
    from flask_jwt_extended import create_access_token
    from models import Inspection, Property, db
    from routes.billing import billing_bp as bp
    from services import billing as billing_service
    if 'billing' not in app.blueprints:
        app.register_blueprint(bp, url_prefix='/api/billing')
    billing_service.seed_defaults()
    prop = Property(client_id=world['client'].id, address='1 Test Road', bedrooms=1)
    db.session.add(prop)
    db.session.flush()
    insp = Inspection(property_id=prop.id, inspection_type='check_in', reference_number='INS-T',
                      conduct_date=datetime(2026, 6, 1), created_at=datetime(2026, 6, 1), inspector_id=world['clerk'].id)
    db.session.add(insp)
    db.session.commit()
    http = app.test_client()
    h = {'Authorization': f"Bearer {create_access_token(identity=str(world['manager'].id))}"}
    assert len(http.get('/api/billing/ledger', headers=h).get_json()) == 1
    assert http.put(f'/api/billing/ledger/{insp.id}', json={'excluded': True}, headers=h).status_code == 200
    assert http.get('/api/billing/ledger', headers=h).get_json() == []
    assert http.get('/api/billing/summary', headers=h).get_json()['years'] == []
    http.put(f'/api/billing/ledger/{insp.id}', json={'excluded': False}, headers=h)
    assert len(http.get('/api/billing/ledger', headers=h).get_json()) == 1


def test_client_special_rates_round_trip_and_clear(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    cid = setup['client'].id
    url = f'/api/billing/rate-card/client/{cid}'
    assert http.get(url, headers=h).get_json() == {'client_id': cid, 'lines': [], 'applies_from': None}

    res = http.put(url, headers=h, json={'lines': [{'job': 'Inventory & Check In', 'size': '2', 'fee': '99.5'}],
                                          'applies_from': '2027-01-01'})
    assert res.status_code == 200
    assert res.get_json()['lines'] == [{'job': 'Inventory & Check In', 'size': '2', 'fee': 99.5}]
    assert res.get_json()['applies_from'] == '2027-01-01'
    assert http.get(f'/api/billing/profiles/{cid}', headers=h).get_json()['special_rates_from'] == '2027-01-01'

    # the standard card is never touched by editing a client's rates
    std = http.get('/api/billing/rate-card', headers=h).get_json()['lines']
    assert not any(l['fee'] == 99.5 for l in std)

    cleared = http.put(url, headers=h, json={'lines': []}).get_json()
    assert cleared == {'client_id': cid, 'lines': [], 'applies_from': None}
    assert http.get(f'/api/billing/profiles/{cid}', headers=h).get_json()['rate_card_id'] is None


@pytest.mark.parametrize('bad', [
    {'lines': 'x'}, {'lines': [{'job': 'a', 'size': '1', 'fee': 'ten'}]},
    {'lines': [{'job': 'a', 'size': '1', 'fee': -5}]}, {'lines': [{'job': 'a', 'size': '1', 'fee': 'NaN'}]},
    {'lines': [{'job': 'a', 'size': '1', 'fee': 5}], 'applies_from': 'soon'},
])
def test_bad_special_rates_are_refused(setup, bad):
    http, h = setup['http'], setup['headers'](setup['manager'])
    assert http.put(f"/api/billing/rate-card/client/{setup['client'].id}", headers=h, json=bad).status_code == 400


def test_clerk_cannot_see_special_rates(setup):
    http, h = setup['http'], setup['headers'](setup['clerk'])
    assert http.get(f"/api/billing/rate-card/client/{setup['client'].id}", headers=h).status_code == 403


@pytest.mark.parametrize('rule,ok', [('same_day', True), ('after_1', True), ('after_7', True), ('manual', True),
                                      ('after_0', False), ('after_8', False)])
def test_send_rule_choices(setup, rule, ok):
    http, h = setup['http'], setup['headers'](setup['manager'])
    res = http.put(f"/api/billing/profiles/{setup['client'].id}", headers=h, json={'invoice_send_rule': rule})
    assert (res.status_code == 200) is ok
