"""The Dashboard activity feed says what was last done to each inspection, newest first."""
from datetime import datetime

import pytest
from flask_jwt_extended import create_access_token

from models import Inspection, InspectionActivity, db
from routes.dashboard import dashboard_bp, invalidate_dashboard_cache
from routes.inspections import inspections_bp


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(inspections_bp, url_prefix='/api/inspections')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')
    older, newer = [
        Inspection(property_id=world['property'].id, inspection_type='check_in', status='complete',
                   inspector_id=world['clerk'].id, conduct_date=datetime(2026, 12, 1), pdf_import=False,
                   updated_at=datetime(2026, 12, day))
        for day in (1, 2)
    ]
    db.session.add_all([older, newer])
    db.session.commit()
    invalidate_dashboard_cache()
    http = app.test_client()

    def headers(who):
        return {'Authorization': f"Bearer {create_access_token(identity=str(world[who].id))}"}

    def put(body, insp=older):
        assert http.put(f'/api/inspections/{insp.id}', json=body, headers=headers('manager')).status_code == 200

    def feed(who='manager'):
        return http.get('/api/dashboard/stats', headers=headers(who)).get_json()['activity']

    return {'older': older, 'newer': newer, 'put': put, 'feed': feed}


def test_marking_paid_moves_it_to_the_top_and_says_so(setup):
    assert setup['feed']()[0]['id'] == setup['newer'].id
    setup['put']({'invoice_paid': True})
    top = setup['feed']()[0]
    assert (top['id'], top['action'], top['status']) == (setup['older'].id, 'Marked Paid', 'complete')


def test_a_quick_second_change_is_not_throttled_away(setup):
    setup['put']({'internal_notes': 'Keys at office'})
    setup['put']({'invoice_paid': True})
    assert setup['feed']()[0]['action'] == 'Marked Paid'


def test_saving_without_changing_anything_logs_nothing(setup):
    setup['put']({'invoice_paid': False, 'internal_notes': ''})
    assert InspectionActivity.query.count() == 0


def test_clients_and_clerks_are_not_told_what_was_done(setup):
    setup['put']({'invoice_paid': True})
    assert all(row['action'] is None for row in setup['feed']('clerk'))
