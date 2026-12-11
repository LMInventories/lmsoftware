"""PUT /api/inspections/<id> returns the full record only when asked (?return=detail)."""
from datetime import datetime

import pytest
from flask_jwt_extended import create_access_token

from models import Inspection, db
from routes.inspections import inspections_bp


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(inspections_bp, url_prefix='/api/inspections')
    insp = Inspection(property_id=world['property'].id, inspection_type='check_in', status='assigned',
                      inspector_id=world['manager'].id, conduct_date=datetime(2026, 12, 14), pdf_import=False)
    db.session.add(insp)
    db.session.commit()
    h = {'Authorization': f"Bearer {create_access_token(identity=str(world['manager'].id))}"}
    return {**world, 'insp': insp, 'http': app.test_client(), 'h': h}


def test_default_response_stays_small(setup):
    res = setup['http'].put(f"/api/inspections/{setup['insp'].id}",
                            json={'key_location': 'Agent office'}, headers=setup['h'])
    assert res.status_code == 200
    body = res.get_json()
    assert set(body) >= {'message', 'updated_at'}
    assert 'id' not in body and 'report_data' not in body


def test_detail_response_has_the_updated_record(setup):
    res = setup['http'].put(f"/api/inspections/{setup['insp'].id}?return=detail",
                            json={'key_location': 'Agent office', 'tenant_confirmed': True},
                            headers=setup['h'])
    assert res.status_code == 200
    body = res.get_json()
    assert body['message'] == 'Inspection updated' and body['updated_at']
    assert body['id'] == setup['insp'].id
    assert body['key_location'] == 'Agent office'
    # Server-set fields come back too, so the page needs no follow-up GET.
    assert body['tenant_confirmed'] is True and body['tenant_confirmed_at']
    assert body['property']['id'] == setup['property'].id
    assert body['inspector']['id'] == setup['manager'].id


def test_report_mode_inherits_until_chosen(setup):
    url = f"/api/inspections/{setup['insp'].id}?return=detail"
    setup['manager'].typist_mode = 'ai_room'
    db.session.commit()
    body = setup['http'].put(url, json={'key_location': 'x'}, headers=setup['h']).get_json()
    # Nothing chosen for this inspection: inherits, and the clerk's own mode is exposed.
    assert body['typist_mode_override'] is None
    assert body['inspector']['typist_mode'] == 'ai_room'
    body = setup['http'].put(url, json={'typist_mode': 'human'}, headers=setup['h']).get_json()
    assert body['typist_mode_override'] == 'human'
    body = setup['http'].put(url, json={'typist_mode': None}, headers=setup['h']).get_json()
    assert body['typist_mode_override'] is None
