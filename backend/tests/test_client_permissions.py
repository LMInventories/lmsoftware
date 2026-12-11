"""Client records: only admins and managers change them; a client login sees only its own."""
import pytest
from flask_jwt_extended import create_access_token

from models import Client, User, db
from routes.clients import clients_bp


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(clients_bp, url_prefix='/api/clients')
    other = Client(name='Other Agency', email='other@example.com')
    db.session.add(other)
    db.session.flush()
    client_login = User(name='Acme Login', email='login@acme.example', role='client',
                        client_id=world['client'].id, password_hash='x')
    db.session.add(client_login)
    db.session.commit()

    def headers(user):
        return {'Authorization': f"Bearer {create_access_token(identity=str(user.id))}"}

    return {**world, 'other': other, 'client_login': client_login,
            'http': app.test_client(), 'headers': headers}


@pytest.mark.parametrize('who', ['clerk', 'client_login'])
def test_non_staff_cannot_change_clients(setup, who):
    http, h = setup['http'], setup['headers'](setup[who])
    cid = setup['other'].id
    assert http.post('/api/clients', json={'name': 'New'}, headers=h).status_code == 403
    assert http.put(f'/api/clients/{cid}', json={'name': 'Hacked'}, headers=h).status_code == 403
    assert http.delete(f'/api/clients/{cid}', headers=h).status_code == 403
    assert http.post(f'/api/clients/{cid}/push-credentials', headers=h).status_code == 403
    assert db.session.get(Client, cid).name == 'Other Agency'


def test_manager_can_edit_a_client(setup):
    res = setup['http'].put(f"/api/clients/{setup['other'].id}", json={'phone': '020 0000 0000'},
                            headers=setup['headers'](setup['manager']))
    assert res.status_code == 200
    assert res.get_json()['phone'] == '020 0000 0000'


def test_client_login_sees_only_its_own_client(setup):
    http, h = setup['http'], setup['headers'](setup['client_login'])
    own, other = setup['client'].id, setup['other'].id
    assert [c['id'] for c in http.get('/api/clients', headers=h).get_json()] == [own]
    assert [c['id'] for c in http.get('/api/clients?slim=1', headers=h).get_json()] == [own]
    assert http.get(f'/api/clients/{own}', headers=h).status_code == 200
    assert http.get(f'/api/clients/{other}', headers=h).status_code == 403


def test_staff_still_see_every_client(setup):
    ids = {c['id'] for c in setup['http'].get('/api/clients?slim=1', headers=setup['headers'](setup['clerk'])).get_json()}
    assert {setup['client'].id, setup['other'].id} <= ids
