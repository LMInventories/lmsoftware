"""
services/activity_log.py — records InspectionActivity rows for the per-inspection
Activity Log card. See models.InspectionActivity for the event_type values and
routes/inspections.py for where each one gets triggered.

Event types:
  created       — inspection record created (office/admin)
  details_added — inspection metadata edited from the web app (not a mobile sync)
  fetched       — clerk downloaded the inspection to their phone for offline work
  started       — clerk moved the inspection to 'active' (on-site work begun)
  synced        — clerk's phone pushed report data back to the server
  completed     — inspection moved to 'complete'
  email_sent    — the report PDF was successfully emailed (auto-completion or Share PDF)
  email_failed  — a report PDF send attempt failed; see routes/email_notifications.py's
                  daily failure-alert job, which queries this event type
"""
from datetime import datetime, timezone, timedelta
from models import db, InspectionActivity

# Some event types (details_added in particular) can fire on every autosave from
# the web app — throttle those so rapid edits collapse into one timeline entry
# instead of flooding the log. Deliberate user actions (created/fetched/started/
# synced/completed) are never throttled — each is already a discrete action.
_THROTTLED_EVENTS = {'details_added'}
_THROTTLE_WINDOW = timedelta(minutes=5)


# Fields a PUT can change -> how the change reads in the Activity log and on the
# Dashboard. Flags and status have their own wording in describe_changes().
_FIELD_LABELS = {
    'typist_id':             'Typist changed',
    'conduct_time_preference': 'Time changed',
    'tenant_name':           'Tenant details updated',
    'tenant_email':          'Tenant details updated',
    'landlord_email':        'Landlord email updated',
    'client_email_override': 'Report recipient updated',
    'deposit_amount':        'Deposit details updated',
    'deposit_scheme':        'Deposit details updated',
    'deposit_ref':           'Deposit details updated',
    'key_location':          'Key details updated',
    'key_return':            'Key details updated',
    'internal_notes':        'Notes updated',
    'reference_number':      'Reference updated',
    'typist_mode':           'Report mode changed',
    'template_id':           'Template changed',
    'source_inspection_id':  'Linked report changed',
    'scheduled_date':        'Scheduled date changed',
    'report_data':           'Report edited',
}
_FLAG_LABELS = {
    'invoice_paid':     ('Marked Paid', 'Marked Unpaid'),
    'confirmed':        ('Booking confirmed', 'Booking unconfirmed'),
    'tenant_confirmed': ('Confirmed with tenant', 'Tenant confirmation removed'),
}
_STATUS_LABELS = {
    'created': 'Moved to Created', 'assigned': 'Moved to Assigned', 'active': 'Started',
    'processing': 'Sent to processing', 'review': 'Sent for review', 'complete': 'Completed',
}
_TRACKED_FIELDS = (*_FLAG_LABELS, *_FIELD_LABELS, 'status', 'inspector_id', 'conduct_date')


def snapshot(inspection):
    """The tracked values before an edit, for describe_changes()."""
    return {f: getattr(inspection, f) for f in _TRACKED_FIELDS}


def describe_changes(before, inspection):
    """What actually changed, e.g. 'Marked Paid'. Empty string if nothing did."""
    after = snapshot(inspection)
    changed = {f for f in _TRACKED_FIELDS
               if (before[f] if before[f] != '' else None) != (after[f] if after[f] != '' else None)}
    parts = [on if after[f] else off for f, (on, off) in _FLAG_LABELS.items() if f in changed]
    if 'inspector_id' in changed:
        parts.append('Clerk assigned' if after['inspector_id'] else 'Clerk removed')
    # Assigning or removing a clerk moves the status by itself - don't say it twice.
    if 'status' in changed and not ('inspector_id' in changed and after['status'] in ('created', 'assigned')):
        parts.append(_STATUS_LABELS.get(after['status'], 'Status changed'))
    if 'conduct_date' in changed:
        parts.append('Date changed' if after['conduct_date'] else 'Postponed')
    parts += [label for f, label in _FIELD_LABELS.items() if f in changed]
    return ', '.join(dict.fromkeys(parts))[:255]


def log_activity(inspection_id, event_type, user_id=None, detail=None):
    """
    Record one InspectionActivity row. Never raises — activity logging is a
    nice-to-have timeline, not something that should ever break the request
    it's attached to.
    """
    try:
        if event_type in _THROTTLED_EVENTS:
            recent = (InspectionActivity.query
                      .filter_by(inspection_id=inspection_id, event_type=event_type)
                      .order_by(InspectionActivity.created_at.desc())
                      .first())
            # Only repeats of the same change collapse - 'Marked Paid' straight
            # after a notes edit still gets its own entry.
            if recent and recent.created_at and recent.detail == detail:
                recent_at = recent.created_at
                if recent_at.tzinfo is None:
                    recent_at = recent_at.replace(tzinfo=timezone.utc)
                if recent_at > datetime.now(timezone.utc) - _THROTTLE_WINDOW:
                    return
        db.session.add(InspectionActivity(
            inspection_id=inspection_id,
            event_type=event_type,
            user_id=user_id,
            detail=detail,
        ))
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f'[activity_log] failed to log {event_type!r} for inspection {inspection_id}: {e}')
