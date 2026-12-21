"""A Check Out slotted in before a later unstarted Check In: that Check In re-points to it."""
import json
from datetime import datetime

from flask_jwt_extended import create_access_token

from models import Inspection, db
from routes.inspections import _relink_later_dependants


def _mk(world, itype, status, when, source=None, rd=None):
    insp = Inspection(property_id=world['property'].id, inspection_type=itype, status=status,
                      conduct_date=datetime.fromisoformat(when),
                      source_inspection_id=source.id if source else None,
                      report_data=json.dumps(rd) if rd is not None else None, pdf_import=False)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_later_unstarted_check_in_follows_the_new_check_out(app, world):
    old = _mk(world, 'check_in', 'complete', '2025-01-05', rd={'1': {'10': {'condition': 'Good'}}})
    later = _mk(world, 'check_in', 'assigned', '2028-02-12', source=old)
    co = _mk(world, 'check_out', 'assigned', '2027-01-09', source=old)
    assert _relink_later_dependants(co) == [later]
    db.session.commit()
    db.session.refresh(later)
    assert later.source_inspection_id == co.id


def test_only_unstarted_later_check_ins_that_followed_the_same_report_move(app, world):
    old = _mk(world, 'check_in', 'complete', '2025-01-05', rd={'1': {}})
    started = _mk(world, 'check_in', 'active', '2028-02-12', source=old)
    earlier = _mk(world, 'check_in', 'assigned', '2026-06-01', source=old)
    other = _mk(world, 'check_in', 'assigned', '2028-03-01', source=_mk(world, 'check_in', 'complete', '2024-01-01', rd={'1': {}}))
    co = _mk(world, 'check_out', 'assigned', '2027-01-09', source=old)
    assert _relink_later_dependants(co) == []
    for i in (started, earlier, other):
        db.session.refresh(i)
    assert (started.source_inspection_id, earlier.source_inspection_id) == (old.id, old.id)


def test_only_the_next_one_moves_and_other_types_do_nothing(app, world):
    old = _mk(world, 'check_in', 'complete', '2025-01-05', rd={'1': {}})
    first = _mk(world, 'check_in', 'assigned', '2028-02-12', source=old)
    second = _mk(world, 'check_in', 'assigned', '2029-02-12', source=old)
    co = _mk(world, 'check_out', 'assigned', '2027-01-09', source=old)
    assert _relink_later_dependants(co) == [first]
    ci = _mk(world, 'check_in', 'assigned', '2027-01-09', source=old)
    assert _relink_later_dependants(ci) == []


def test_creating_a_check_out_through_the_api_relinks(app, world):
    from routes.inspections import inspections_bp
    if 'inspections' not in app.blueprints:
        app.register_blueprint(inspections_bp, url_prefix='/api/inspections')
    old = _mk(world, 'check_in', 'complete', '2025-01-05', rd={'1': {'10': {'condition': 'Good'}}})
    later = _mk(world, 'check_in', 'assigned', '2028-02-12', source=old)
    h = {'Authorization': f"Bearer {create_access_token(identity=str(world['manager'].id))}"}
    res = app.test_client().post('/api/inspections', headers=h, json={
        'property_id': world['property'].id, 'inspection_type': 'check_out',
        'source_inspection_id': old.id, 'conduct_date': '2027-01-09T00:00:00'})
    assert res.status_code in (200, 201), res.get_data(as_text=True)
    new_id = res.get_json().get('id') or res.get_json().get('inspection', {}).get('id')
    db.session.refresh(later)
    assert later.source_inspection_id == new_id
