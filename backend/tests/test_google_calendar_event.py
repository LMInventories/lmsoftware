"""The Google Calendar event body built for an inspection (no network / DB needed)."""
from datetime import date
from types import SimpleNamespace as NS

from services.google_calendar import _build_event


def _insp(client_address='3 High Street\nLondon E18 1AA', client=True, **kw):
    prop = NS(address='10a Eastwood Road, E18 1BW', bedrooms=2, bathrooms=1,
              client=NS(address=client_address) if client else None)
    base = dict(property=prop, inspection_type='check_in', reference_number='INS-321',
                inspector=NS(name='Robyn Lee', email='r@example.com'), tenant_name=None,
                conduct_time_preference='specific:11_00', key_location=None, key_return=None,
                conduct_date=date(2026, 12, 11))
    base.update(kw)
    return NS(**base)


def test_client_address_line_is_added_after_bed_bath():
    desc = _build_event(_insp())['description'].split('\n')
    assert desc == ['Ref: INS-321', '2 bed / 1 bath', 'Client Address: 3 High Street, London E18 1AA',
                    'Clerk: Robyn Lee', 'Arrival Time: 10:00', 'Check-In Time: 11:00']


def test_no_client_address_line_when_client_missing_or_blank():
    for insp in (_insp(client=False), _insp(client_address=None), _insp(client_address='  \n ')):
        assert 'Client Address' not in _build_event(insp)['description']


def test_title_still_uses_the_property_address():
    assert _build_event(_insp())['summary'] == 'Check In — 10a Eastwood Road, E18 1BW'


def test_check_out_shows_arrival_only():
    desc = _build_event(_insp(inspection_type='check_out'))['description']
    assert 'Arrival Time: 11:00' in desc and 'Check-In Time' not in desc


def test_am_pm_anytime_shown_as_arrival_time():
    for pref, shown in (('am', 'AM'), ('pm', 'PM'), ('anytime', 'Anytime')):
        desc = _build_event(_insp(conduct_time_preference=pref))['description']
        assert f'Arrival Time: {shown}' in desc and 'Time preference' not in desc
