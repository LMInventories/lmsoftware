"""The Setup Wizard: hidden on L&M's own server, a self-completing checklist on a company's."""
import json

import pytest
from flask_jwt_extended import create_access_token

from models import Client, Property, SystemSetting, Template, User, db
from routes.setup_wizard import setup_wizard_bp
from services import billing


@pytest.fixture()
def http(app):
    if 'setup_wizard' not in app.blueprints:
        app.register_blueprint(setup_wizard_bp, url_prefix='/api/setup')
    return app.test_client()


def headers(user):
    return {'Authorization': f"Bearer {create_access_token(identity=str(user.id))}"}


def manager():
    m = User(name='Mia', email='mia@example.com', role='manager', password_hash='x')
    db.session.add(m)
    db.session.commit()
    return m


def steps(http, m):
    return {s['id']: s['done'] for s in http.get('/api/setup/status', headers=headers(m)).get_json()['steps']}


def test_not_shown_on_a_server_that_is_not_a_company_server(http):
    body = http.get('/api/setup/status', headers=headers(manager())).get_json()
    assert body['enabled'] is False and body['complete'] is True and body['steps'] == []


def test_clerks_cannot_see_it(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    clerk = User(name='C', email='c@x.com', role='clerk', password_hash='x')
    db.session.add(clerk)
    db.session.commit()
    assert http.get('/api/setup/status', headers=headers(clerk)).status_code == 403


def test_a_new_company_starts_with_nothing_done_then_ticks_itself_off(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    m = manager()
    body = http.get('/api/setup/status', headers=headers(m)).get_json()
    assert body['enabled'] is True and body['done'] == 0 and body['total'] == 9

    db.session.add(SystemSetting(key='company_name', value='Acme Inventories'))
    db.session.add(User(name='Real', email='real@acme-inventories.co.uk', role='clerk', password_hash='x'))
    db.session.add(Template(name='Check In', inspection_type='check_in'))
    client = Client(name='Acme Lettings', email='a@acme.example')
    db.session.add(client)
    db.session.flush()
    db.session.add(Property(client_id=client.id, address='1 High St', bedrooms=1, bathrooms=1))
    db.session.commit()
    got = steps(http, m)
    assert got['company'] and got['template'] and got['client'] and got['property'] and got['team']
    assert not got['billing'] and not got['fees'] and not got['inspection']


def test_placeholder_accounts_do_not_count_as_a_team(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    admin = User(name='Admin', email='admin@example.com', role='admin', password_hash='x')
    ai = User(name='AI Typist', email='ai.typist@system.local', role='typist', password_hash='x', is_ai=True)
    db.session.add_all([admin, ai])
    db.session.commit()
    assert steps(http, admin)['team'] is False


def test_billing_and_fees_steps(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    m = manager()
    billing.seed_defaults()
    got = steps(http, m)
    assert got['fees'] is False and got['billing'] is False     # a company server starts with no fees or bank details
    billing.save_settings({'payee_name': 'Acme', 'sort_code': '00-00-00', 'account_number': '12345678'})
    from models import RateCardLine
    db.session.add(RateCardLine(rate_card_id=billing.default_card().id, job='Check In', size='Studio', fee=50))
    db.session.commit()
    got = steps(http, m)
    assert got['billing'] is True and got['fees'] is True


def test_finishing_every_step_completes_it_for_good(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    m = manager()
    from routes import setup_wizard
    monkeypatch.setattr(setup_wizard, 'compute_steps', lambda: [{'id': 'x', 'title': 'x', 'help': '', 'done': True}])
    body = http.get('/api/setup/status', headers=headers(m)).get_json()
    assert body['complete'] is True and body['enabled'] is False
    monkeypatch.setattr(setup_wizard, 'compute_steps', lambda: [{'id': 'x', 'title': 'x', 'help': '', 'done': False}])
    assert http.get('/api/setup/status', headers=headers(m)).get_json()['complete'] is True     # stays done


def test_report_types_step(http, monkeypatch):
    monkeypatch.setenv('INSTANCE_PROFILE', 'customer')
    m = manager()
    assert steps(http, m)['report_types'] is False
    from models import ReportType
    rt = ReportType(name='Move-In Inventory', base_type='check_in', active=False)
    db.session.add(rt)
    db.session.commit()
    assert steps(http, m)['report_types'] is False          # switched off does not count
    rt.active = True
    db.session.commit()
    assert steps(http, m)['report_types'] is True
