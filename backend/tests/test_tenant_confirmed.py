"""'Check In/Out confirmed with tenant' flag: set via /change or the API, reset when the date moves."""
from datetime import datetime

import pytest
from flask_jwt_extended import create_access_token

from models import Inspection, db
from routes.inspections import inspections_bp
import routes.telegram_change as change


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(inspections_bp, url_prefix='/api/inspections')
    insp = Inspection(property_id=world['property'].id, inspection_type='check_in', status='assigned',
                      inspector_id=world['manager'].id, conduct_date=datetime(2026, 12, 14), pdf_import=False)
    db.session.add(insp)
    db.session.commit()
    h = {'Authorization': f"Bearer {create_access_token(identity=str(world['manager'].id))}"}
    return {**world, 'insp': insp, 'http': app.test_client(), 'h': h}


def test_bot_stages_confirmation(setup):
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, setup['insp'].id, tenant_confirmed=True)
    assert res['status'] == 'awaiting_confirmation' and ctx.pending['payload'] == {'tenant_confirmed': True}


def test_confirmation_needs_a_date_and_a_ci_co(setup):
    insp = setup['insp']
    insp.conduct_date = None
    db.session.commit()
    assert 'error' in change.propose_change(setup['manager'], change.ChangeContext(), insp.id, tenant_confirmed=True)
    insp.conduct_date, insp.inspection_type = datetime(2026, 12, 14), 'midterm'
    db.session.commit()
    assert 'error' in change.propose_change(setup['manager'], change.ChangeContext(), insp.id, tenant_confirmed=True)


def test_put_sets_and_clears_flag(setup):
    url = f"/api/inspections/{setup['insp'].id}"
    assert setup['http'].put(url, json={'tenant_confirmed': True}, headers=setup['h']).status_code == 200
    fresh = db.session.get(Inspection, setup['insp'].id)
    assert fresh.tenant_confirmed and fresh.tenant_confirmed_at
    setup['http'].put(url, json={'tenant_confirmed': False}, headers=setup['h'])
    db.session.refresh(fresh)
    assert not fresh.tenant_confirmed and fresh.tenant_confirmed_at is None


def test_moving_the_date_resets_confirmation_but_resaving_it_does_not(setup):
    url = f"/api/inspections/{setup['insp'].id}"
    setup['http'].put(url, json={'tenant_confirmed': True}, headers=setup['h'])
    setup['http'].put(url, json={'conduct_date': '2026-12-14T00:00:00'}, headers=setup['h'])
    fresh = db.session.get(Inspection, setup['insp'].id)
    assert fresh.tenant_confirmed
    setup['http'].put(url, json={'conduct_date': '2026-12-15T00:00:00'}, headers=setup['h'])
    db.session.refresh(fresh)
    assert not fresh.tenant_confirmed
