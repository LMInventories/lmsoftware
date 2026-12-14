from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from models import db, Inspection, Client, Property, User, InspectionActivity
from datetime import datetime, date
from sqlalchemy import or_, func
from sqlalchemy.orm import joinedload, selectinload, defer
import time

dashboard_bp = Blueprint('dashboard', __name__)

# ── Dashboard response cache ──────────────────────────────────────────────────
# Dashboard data (counts, recent activity, upcoming) changes only when someone
# creates or updates an inspection — not on every page view. Caching per user
# for 5 minutes means:
#   • First load: normal DB query (~200–500ms)
#   • Every subsequent load within 5 min: instant response from memory
# The cache is keyed by user_id so each user sees their own scoped data.
# Note: each gunicorn worker has its own cache dict; data can be up to
# 5 min stale in the rare case two workers are used back-to-back. Acceptable.
_CACHE: dict = {}
_CACHE_TTL = 300  # seconds (5 minutes)


def _cache_get(key: str):
    entry = _CACHE.get(key)
    if entry and time.monotonic() - entry['ts'] < _CACHE_TTL:
        return entry['data']
    return None


def _cache_set(key: str, data):
    _CACHE[key] = {'data': data, 'ts': time.monotonic()}
    # Evict old entries to prevent unbounded growth (keep most recent 500 users)
    if len(_CACHE) > 500:
        oldest = sorted(_CACHE, key=lambda k: _CACHE[k]['ts'])
        for k in oldest[:100]:
            _CACHE.pop(k, None)


def invalidate_dashboard_cache(user_id: int | str | None = None):
    """Call this after any write that changes dashboard data."""
    if user_id is not None:
        _CACHE.pop(f'dash:{user_id}', None)
    else:
        _CACHE.clear()


_EVENT_LABELS = {
    'created': 'Created', 'details_added': 'Details updated', 'fetched': 'Fetched to app',
    'started': 'Started', 'synced': 'Synced', 'completed': 'Completed',
    'email_sent': 'Report emailed', 'email_failed': 'Report email failed',
}


def _action_label(event):
    # An edit's detail says what changed ('Marked Paid'); other events' details
    # are long (recipients, errors), so the headline is enough there.
    if event.event_type == 'details_added' and event.detail:
        return event.detail
    return _EVENT_LABELS.get(event.event_type, 'Updated')


@dashboard_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_dashboard_stats():
    user_id = get_jwt_identity()
    current_user = db.session.get(User, int(user_id))
    role = current_user.role if current_user else None

    # Return cached response if fresh
    cache_key = f'dash:{user_id}'
    cached = _cache_get(cache_key)
    if cached is not None:
        return jsonify(cached)

    def _base_inspection_query():
        """Return an Inspection query pre-filtered for the current user's role."""
        q = Inspection.query
        if role == 'clerk':
            q = q.filter(Inspection.inspector_id == current_user.id)
        elif role == 'typist':
            q = q.filter(Inspection.typist_id == current_user.id)
        elif role == 'client':
            # Join through Property to filter by client_id
            q = (q.join(Property, Inspection.property_id == Property.id)
                  .filter(Property.client_id == current_user.client_id))
        return q

    # ── Status counts — one aggregation query instead of 6 separate COUNTs ──
    # with_entities() replaces the SELECT * with SELECT status, COUNT(id)
    # while keeping all the same WHERE / JOIN filters from _base_inspection_query().
    status_rows = (
        _base_inspection_query()
        .with_entities(Inspection.status, func.count(Inspection.id))
        .group_by(Inspection.status)
        .all()
    )
    sc = {s: c for s, c in status_rows}  # e.g. {'created': 3, 'active': 12, ...}

    def _real_inspection_count(q):
        # Total Inspections tile: check ins and check outs only - no PDF imports (digitised
        # historical records), heads up reports or other report types
        return (q.filter(Inspection.pdf_import.is_(False))
                 .filter(Inspection.inspection_type.in_(['check_in', 'check_out']))
                 .count())

    # ── Totals — scoped to role ──────────────────────────────────────────────
    if role in ('admin', 'manager'):
        total_clients     = Client.query.count()
        total_properties  = Property.query.count()
        total_users       = User.query.count()
        total_inspections = _real_inspection_count(Inspection.query)
    elif role == 'client':
        total_clients     = 1
        total_properties  = Property.query.filter_by(client_id=current_user.client_id).count()
        total_users       = None
        total_inspections = _real_inspection_count(_base_inspection_query())
    else:
        # clerk / typist — show their own inspection count only
        total_clients     = None
        total_properties  = None
        total_users       = None
        total_inspections = _real_inspection_count(_base_inspection_query())

    # Shared eager-load options for the list queries below.
    # selectinload avoids a conflict with the Property JOIN the 'client' role
    # filter adds. defer() strips large TEXT blobs from the SELECT — report_data
    # alone can be MB per row and is never needed by the dashboard serialiser.
    _eager = [
        defer(Inspection.report_data),
        selectinload(Inspection.property).options(
            defer(Property.overview_photo),
            selectinload(Property.client).options(
                defer(Client.logo),
                defer(Client.logo_inverted),
                defer(Client.report_disclaimer),
                defer(Client.email_notifications),
            ),
        ),
        selectinload(Inspection.inspector),
        selectinload(Inspection.typist),
    ]

    # ── Activity: last 20 inspections acted on, role-filtered ────────────────
    # What was done is shown to admins/managers only, matching the per-inspection
    # Activity log. Everyone else sees the status, ordered by last update.
    show_actions = role in ('admin', 'manager')
    activity_q = _base_inspection_query().options(*_eager)
    if show_actions:
        # Order by the last logged action, not updated_at: background jobs
        # (Drive upload, calendar sync) touch updated_at without anyone acting.
        last = (db.session.query(InspectionActivity.inspection_id.label('inspection_id'),
                                 func.max(InspectionActivity.created_at).label('at'))
                .group_by(InspectionActivity.inspection_id)
                .subquery())
        activity_q = (activity_q.outerjoin(last, last.c.inspection_id == Inspection.id)
                      .order_by(func.coalesce(last.c.at, Inspection.updated_at).desc()))
    else:
        activity_q = activity_q.order_by(Inspection.updated_at.desc())
    activity_q = activity_q.limit(20).all()

    latest = {}  # inspection_id -> its newest event
    if show_actions and activity_q:
        events = (InspectionActivity.query
                  .filter(InspectionActivity.inspection_id.in_([i.id for i in activity_q]))
                  .order_by(InspectionActivity.created_at.desc(), InspectionActivity.id.desc()))
        for e in events:
            latest.setdefault(e.inspection_id, e)

    activity_list = []
    for i in activity_q:
        event = latest.get(i.id)
        at = event.created_at if event else (i.updated_at or i.created_at)
        activity_list.append({
            'id':             i.id,
            'label':          i.property.address if i.property else 'Unknown',
            'sub':            (i.property.client.name if i.property and i.property.client else None),
            'status':         i.status,
            'action':         _action_label(event) if event else None,
            'time':           at.isoformat() if at else None,
            'inspection_type': i.inspection_type,
        })

    # ── Upcoming: role-filtered, conduct_date >= today ───────────────────────
    today = datetime.combine(date.today(), datetime.min.time())
    upcoming_q = (
        _base_inspection_query()
        .options(*_eager)
        .filter(Inspection.conduct_date >= today)
        .filter(Inspection.status.notin_(['complete']))
        # Heads Up reports stay in the inspections list and calendar, not on the dashboard
        .filter(or_(Inspection.inspection_type != 'heads_up', Inspection.inspection_type.is_(None)))
        .order_by(Inspection.conduct_date.asc())
        .limit(30)
        .all()
    )

    upcoming_list = []
    for i in upcoming_q:
        upcoming_list.append({
            'id':                      i.id,
            'property_address':        i.property.address if i.property else 'Unknown',
            'client_name':             (i.property.client.name if i.property and i.property.client else None),
            'client_id':               (i.property.client_id if i.property else None),
            'inspection_type':         i.inspection_type,
            'status':                  i.status,
            'conduct_date':            i.conduct_date.isoformat() if i.conduct_date else None,
            'conduct_time_preference': i.conduct_time_preference,
            'inspector_name':          i.inspector.name if i.inspector else None,
            'typist_name':             i.typist.name if i.typist else None,
            'created_at':              i.created_at.isoformat() if i.created_at else None,
        })

    payload = {
        'status_counts': {
            'created':    sc.get('created',    0),
            'assigned':   sc.get('assigned',   0),
            'active':     sc.get('active',     0),
            'processing': sc.get('processing', 0),
            'review':     sc.get('review',     0),
            'complete':   sc.get('complete',   0),
        },
        'totals': {
            'clients':     total_clients,
            'properties':  total_properties,
            'users':       total_users,
            'inspections': total_inspections,
        },
        'activity': activity_list,
        'upcoming': upcoming_list,
    }
    _cache_set(cache_key, payload)
    return jsonify(payload)
