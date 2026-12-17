"""Report Types: a company's own names for its jobs, feeding fees, the invoice and the PDF title."""
import pytest
from flask_jwt_extended import create_access_token

from models import Inspection, RateCardLine, ReportType, db
from routes.report_types import report_types_bp
from services import billing, report_types
from services.google_sheets import _job_for
from utils import inspection_labels


@pytest.fixture()
def setup(app, world):
    if 'report_types' not in app.blueprints:
        app.register_blueprint(report_types_bp, url_prefix='/api/report-types')

    def headers(user):
        return {'Authorization': f"Bearer {create_access_token(identity=str(user.id))}"}

    return {**world, 'http': app.test_client(), 'headers': headers}


def make(http, h, **kw):
    body = {'name': 'Move-In Inventory', 'base_type': 'check_in', 'pdf_title': 'Move-In Inventory Report', 'invoice_label': 'Move in', **kw}
    return http.post('/api/report-types', json=body, headers=h)


def test_create_list_and_validation(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    assert make(http, h).status_code == 201
    got = http.get('/api/report-types', headers=h).get_json()
    assert [t['name'] for t in got['types']] == ['Move-In Inventory']
    assert {b['value'] for b in got['base_types']} >= {'check_in', 'check_out', 'midterm'}
    assert make(http, h, name='move-in inventory').status_code == 400          # names are unique, ignoring case
    assert make(http, h, name='  ').status_code == 400
    assert make(http, h, name='Odd', base_type='nonsense').status_code == 400


def test_clerks_can_read_but_not_change(setup):
    http, clerk = setup['http'], setup['headers'](setup['clerk'])
    assert http.get('/api/report-types', headers=clerk).status_code == 200
    assert make(http, clerk).status_code == 403


def test_renaming_carries_the_fees_across(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    tid = make(http, h).get_json()['id']
    billing.seed_defaults()
    card = billing.default_card()
    db.session.add(RateCardLine(rate_card_id=card.id, job='Move-In Inventory', size='2', fee=95))
    db.session.commit()
    assert http.put(f'/api/report-types/{tid}', json={'name': 'Move In'}, headers=h).status_code == 200
    assert billing.lookup_fee(billing.default_card(), 'Move In', '2') == 95
    assert billing.lookup_fee(billing.default_card(), 'Move-In Inventory', '2') is None


def test_an_inspection_uses_its_types_name_for_fees_invoice_and_pdf(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    tid = make(http, h).get_json()['id']
    insp = Inspection(property_id=setup['property'].id, inspection_type='check_in', report_type_id=tid)
    db.session.add(insp)
    db.session.commit()
    assert _job_for(insp.inspection_type, insp) == 'Move-In Inventory'          # the fee row
    assert billing.job_label('Move-In Inventory') == 'Move in'                  # the invoice wording
    assert inspection_labels.label_for(insp) == 'Move-In Inventory'              # emails
    assert inspection_labels.report_name_for(insp) == 'Move-In Inventory Report' # PDF and signing page


def test_a_job_without_a_report_type_is_unchanged(setup):
    insp = Inspection(property_id=setup['property'].id, inspection_type='check_out')
    db.session.add(insp)
    db.session.commit()
    assert _job_for('check_out', insp) == 'Check Out'
    assert inspection_labels.label_for(insp) == 'Check Out'
    assert inspection_labels.report_name_for(insp) == 'Check Out Report'
    assert billing.job_label('Midterm') == 'Midterm Inspection'


def test_a_used_type_cannot_be_deleted(setup):
    http, h = setup['http'], setup['headers'](setup['manager'])
    tid = make(http, h).get_json()['id']
    db.session.add(Inspection(property_id=setup['property'].id, inspection_type='check_in', report_type_id=tid))
    db.session.commit()
    assert http.delete(f'/api/report-types/{tid}', headers=h).status_code == 409
    assert http.put(f'/api/report-types/{tid}', json={'active': False}, headers=h).get_json()['active'] is False
    other = make(http, h, name='Unused').get_json()['id']
    assert http.delete(f'/api/report-types/{other}', headers=h).status_code == 200
