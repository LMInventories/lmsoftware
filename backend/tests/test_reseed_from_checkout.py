"""Completing a Check Out refreshes a not-yet-started Check In booked from it."""
import json

from models import Inspection, db
from routes.inspections import _seed_pending_dependants


def _mk(world, itype, status, source=None, rd=None):
    insp = Inspection(property_id=world['property'].id, inspection_type=itype, status=status,
                      source_inspection_id=source.id if source else None,
                      report_data=json.dumps(rd) if rd is not None else None, pdf_import=False)
    db.session.add(insp)
    db.session.commit()
    return insp


def test_check_out_completion_reseeds_unstarted_check_in(app, world):
    old = {'1': {'10': {'condition': 'Good'}}}
    co = _mk(world, 'check_out', 'complete', rd={'1': {'10': {'inventoryCondition': 'Good', 'checkOutCondition': 'Scuffed'}}})
    ci = _mk(world, 'check_in', 'assigned', source=co, rd=old)
    _seed_pending_dependants(co)
    db.session.commit()
    db.session.refresh(ci)
    assert ci.report_data != json.dumps(old)
    assert 'scuffed' in ci.report_data.lower()


def test_started_check_in_is_left_alone(app, world):
    co = _mk(world, 'check_out', 'complete', rd={'1': {'10': {'checkOutCondition': 'Scuffed'}}})
    ci = _mk(world, 'check_in', 'active', source=co, rd={'1': {'10': {'condition': 'Mine'}}})
    _seed_pending_dependants(co)
    db.session.commit()
    db.session.refresh(ci)
    assert 'Mine' in ci.report_data and 'Scuffed' not in ci.report_data


def test_check_in_source_still_only_seeds_empty_dependants(app, world):
    ci = _mk(world, 'check_in', 'complete', rd={'1': {'10': {'condition': 'Good'}}})
    has_data = _mk(world, 'check_out', 'assigned', source=ci, rd={'1': {'10': {'x': 'keep'}}})
    empty = _mk(world, 'check_out', 'assigned', source=ci)
    _seed_pending_dependants(ci)
    db.session.commit()
    db.session.refresh(has_data); db.session.refresh(empty)
    assert 'keep' in has_data.report_data
    assert empty.report_data
