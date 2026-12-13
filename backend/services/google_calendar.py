"""
services/google_calendar.py
────────────────────────────
Create, update, and delete Google Calendar events for inspections.

Triggered automatically from routes/inspections.py on create/update/delete
when Google Calendar is connected and the inspection has a conduct_date.

Usage:
    from services.google_calendar import push_calendar_event, delete_calendar_event, is_calendar_connected
    if is_calendar_connected() and inspection.conduct_date:
        ok, result = push_calendar_event(inspection)
"""

from __future__ import annotations

import os
import json
import urllib.request
import urllib.parse
import urllib.error
from datetime import timedelta

# "primary" is the connected account's own calendar. Set GOOGLE_CALENDAR_ID to
# write events to a different calendar that account can edit.
_CALENDAR_ID = os.environ.get('GOOGLE_CALENDAR_ID', 'primary')
_CALENDAR_EVENTS_URL = f'https://www.googleapis.com/calendar/v3/calendars/{urllib.parse.quote(_CALENDAR_ID, safe="")}/events'


def is_calendar_connected() -> bool:
    """True if Google is connected and Calendar access is available."""
    try:
        from routes.google import is_connected, _load_tokens
        if not is_connected():
            return False
        tokens = _load_tokens()
        return 'calendar' in tokens.get('google_scopes', '')
    except Exception:
        return False


def _api_request(method: str, url: str, access_token: str,
                 body: bytes | None = None) -> dict:
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Accept':        'application/json',
    }
    if body is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def _build_event(inspection) -> dict:
    """Build the Calendar event body from an inspection."""
    prop    = inspection.property
    address = (prop.address if prop else 'Unknown Property').strip()
    from utils.inspection_labels import type_label
    insp_type = type_label(inspection.inspection_type)

    summary = f'{insp_type} — {address}'

    lines = []
    if inspection.reference_number:
        lines.append(f'Ref: {inspection.reference_number}')

    bed  = prop.bedrooms  if prop else None
    bath = prop.bathrooms if prop else None
    if bed or bath:
        parts = []
        if bed:
            parts.append(f'{bed} bed')
        if bath:
            parts.append(f'{bath} bath')
        lines.append(' / '.join(parts))

    # The agency the property belongs to (Client.address - not the property
    # address, which is already in the event title). Multi-line addresses are
    # collapsed onto one line; omitted entirely when there is none.
    client = getattr(prop, 'client', None) if prop else None
    client_address = ', '.join(
        part.strip() for part in (getattr(client, 'address', None) or '').replace('\r', '').split('\n')
        if part.strip()
    )
    if client_address:
        lines.append(f'Client Address: {client_address}')

    if inspection.inspector and inspection.inspector.name:
        lines.append(f'Clerk: {inspection.inspector.name}')
    if inspection.tenant_name:
        lines.append(f'Tenant: {inspection.tenant_name}')
    # Same arrival / check-in split the clerk schedule emails use: for Check In
    # and Inventory the booked time is the check-in itself and the clerk arrives
    # earlier; for everything else (Check Out, etc.) the booked time is arrival.
    if inspection.conduct_time_preference:
        from routes.email_service import _schedule_window, _fmt_time
        window = _schedule_window(inspection, bed)
        if window:
            arrival, checkin = window
            lines.append(f'Arrival Time: {arrival}')
            if checkin:
                lines.append(f'Check-In Time: {checkin}')
        else:
            lines.append(f'Arrival Time: {_fmt_time(inspection.conduct_time_preference)}')
    if inspection.key_location:
        lines.append(f'Key location: {inspection.key_location}')
    if inspection.key_return:
        lines.append(f'Key return: {inspection.key_return}')

    description = '\n'.join(lines)

    # All-day event — conduct_date has no precise time stored
    date_str     = inspection.conduct_date.strftime('%Y-%m-%d')
    end_date_str = (inspection.conduct_date + timedelta(days=1)).strftime('%Y-%m-%d')

    event: dict = {
        'summary':               summary,
        'description':           description,
        'start':                 {'date': date_str},
        'end':                   {'date': end_date_str},
        'guestsCanModify':       False,
        'guestsCanSeeOtherGuests': False,
    }

    # Add the assigned clerk as a silent attendee so the event appears in
    # their calendar without sending any invitation email.
    # sendUpdates=none on the API call is what suppresses the email;
    # the attendee entry is what makes the event visible on their calendar.
    # Admins see all events as the organiser; clerks only see their own
    # because they're only added as attendee on inspections assigned to them.
    if inspection.inspector and inspection.inspector.email:
        event['attendees'] = [{'email': inspection.inspector.email}]

    return event


def push_calendar_event(inspection) -> tuple[bool, str]:
    """
    Create or update the Google Calendar event for an inspection.

    If inspection.calendar_event_id is already set, updates the existing
    event. Otherwise creates a new one and persists the returned ID.

    Returns (True, event_id) on success or (False, error_message) on failure.
    """
    from routes.google import get_valid_access_token
    from models import db

    if not inspection.conduct_date:
        return False, 'no conduct_date set'

    access_token = get_valid_access_token()
    if not access_token:
        return False, 'Google not connected or token refresh failed'

    try:
        body_bytes  = json.dumps(_build_event(inspection)).encode()
        was_update  = bool(inspection.calendar_event_id)

        if was_update:
            url    = (f'{_CALENDAR_EVENTS_URL}/{urllib.parse.quote(inspection.calendar_event_id, safe="")}'
                      f'?sendUpdates=none')
            result = _api_request('PUT', url, access_token, body=body_bytes)
        else:
            result = _api_request('POST', f'{_CALENDAR_EVENTS_URL}?sendUpdates=none',
                                  access_token, body=body_bytes)

        event_id = result.get('id', inspection.calendar_event_id or '')

        if event_id and event_id != inspection.calendar_event_id:
            inspection.calendar_event_id = event_id
            db.session.commit()

        action = 'updated' if was_update else 'created'
        print(f'[calendar] event {action} — id={event_id}')
        return True, event_id

    except urllib.error.HTTPError as e:
        err_body = ''
        try:
            err_body = e.read().decode('utf-8')[:300]
        except Exception:
            pass

        if e.code == 404 and inspection.calendar_event_id:
            # Event was deleted from Calendar externally — clear the stale ID
            # and retry as a create
            print(f'[calendar] event {inspection.calendar_event_id} not found; re-creating')
            inspection.calendar_event_id = None
            db.session.commit()
            return push_calendar_event(inspection)

        msg = f'Calendar API HTTP {e.code}: {err_body}'
        print(f'[calendar] push error: {msg}')
        return False, msg

    except Exception as e:
        print(f'[calendar] push error: {e}')
        return False, str(e)


def delete_calendar_event(event_id: str) -> bool:
    """
    Delete a Google Calendar event by ID.
    Returns True on success (including 404 — already gone).
    """
    from routes.google import get_valid_access_token

    access_token = get_valid_access_token()
    if not access_token:
        return False

    try:
        url = f'{_CALENDAR_EVENTS_URL}/{urllib.parse.quote(event_id, safe="")}?sendUpdates=none'
        req = urllib.request.Request(
            url,
            headers={'Authorization': f'Bearer {access_token}'},
            method='DELETE',
        )
        urllib.request.urlopen(req, timeout=30)
        print(f'[calendar] event deleted — id={event_id}')
        return True

    except urllib.error.HTTPError as e:
        if e.code == 404:
            return True  # already gone
        print(f'[calendar] delete error: HTTP {e.code}')
        return False

    except Exception as e:
        print(f'[calendar] delete error: {e}')
        return False
