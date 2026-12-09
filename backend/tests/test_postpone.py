"""Postponing a scheduled inspection into limbo (no date) via the Telegram /change flow."""
from datetime import datetime

import pytest
from flask_jwt_extended import create_access_token

from models import Inspection, db
from routes.inspections import inspections_bp
import routes.telegram_change as change


@pytest.fixture()
def setup(app, world):
    app.register_blueprint(inspections_bp, url_prefix='/api/inspections')

    def make(status, when=datetime(2026, 12, 14)):
        insp = Inspection(property_id=world['property'].id, inspection_type='check_in', status=status,
                          inspector_id=world['clerk'].id, conduct_date=when,
                          conduct_time_preference='am', reference_number=f'INS-{status}', pdf_import=False)
        db.session.add(insp)
        db.session.commit()
        return insp
    return {**world, 'make': make, 'http': app.test_client()}


def test_scheduled_inspection_can_be_postponed(setup):
    insp = setup['make']('assigned')
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, insp.id, postpone=True)
    assert res['status'] == 'awaiting_confirmation'
    assert ctx.pending['payload'] == {'conduct_date': None, 'conduct_time_preference': None,
                                      'scheduled_date': None}
    assert 'Postponed' in ctx.pending['lines'][0]


def test_confirming_clears_the_date_but_keeps_clerk_and_status(setup):
    insp = setup['make']('assigned')
    ctx = change.ChangeContext()
    change.propose_change(setup['manager'], ctx, insp.id, postpone=True)
    token = create_access_token(identity=str(setup['manager'].id))
    r = setup['http'].put(f'/api/inspections/{insp.id}', json=ctx.pending['payload'],
                          headers={'Authorization': f'Bearer {token}'})
    assert r.status_code == 200
    fresh = db.session.get(Inspection, insp.id)
    assert fresh.conduct_date is None and fresh.conduct_time_preference is None
    assert fresh.inspector_id == setup['clerk'].id and fresh.status == 'assigned'


@pytest.mark.parametrize('status', ['active', 'review', 'processing', 'complete'])
def test_started_or_finished_inspections_cannot_be_postponed(setup, status):
    insp = setup['make'](status)
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, insp.id, postpone=True)
    assert 'error' in res and ctx.pending is None


def test_already_undated_inspection_cannot_be_postponed(setup):
    insp = setup['make']('created', when=None)
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, insp.id, postpone=True)
    assert 'already' in res['error'] and ctx.pending is None


def test_postpone_cannot_be_combined_with_a_new_date(setup):
    insp = setup['make']('assigned')
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, insp.id, postpone=True, conduct_date='2026-12-20')
    assert 'error' in res and ctx.pending is None


def test_postponed_inspection_can_be_rescheduled_later(setup):
    insp = setup['make']('assigned', when=None)
    ctx = change.ChangeContext()
    res = change.propose_change(setup['manager'], ctx, insp.id, conduct_date='2026-12-20')
    assert res['status'] == 'awaiting_confirmation'
    assert ctx.pending['payload']['conduct_date'] == '2026-12-20T00:00:00'
