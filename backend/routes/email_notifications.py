"""
email_notifications.py — Flask blueprint for email notification settings and triggers.

Routes:
  GET  /api/email/settings              → global system settings (clerk summary toggle)
  PUT  /api/email/settings              → save global settings
  GET  /api/email/client/<id>/settings  → per-client notification prefs
  PUT  /api/email/client/<id>/settings  → save per-client notification prefs
  POST /api/email/test                  → send a test email
  POST /api/email/clerk-summary/run     → manually trigger clerk summaries (admin)
  POST /api/email/confirmation/run      → manually trigger confirmation emails (admin)

Scheduler: call schedule_clerk_summaries(app) after create_app() to register the 6pm daily job.
Requires: APScheduler  →  pip install apscheduler
"""

import json
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import Blueprint, jsonify, request
from models import db, User, Client, Inspection, Property, InspectionActivity

email_bp = Blueprint('email', __name__)

# ── Default per-client notification prefs ───────────────────────────────────
DEFAULT_CLIENT_PREFS = {
    'inspection_created':   True,
    'inspection_updated':   True,
    'inspection_completed': True,
    'inspection_reminder':  True,
}

# ── Global system settings (stored as a simple JSON file on disk / env) ─────
# For simplicity we store global settings in a small JSON sidecar. In a larger
# system you'd use a SystemSettings db table.
import os
_SETTINGS_PATH = os.path.join(os.path.dirname(__file__), 'email_global_settings.json')

_CONFIRMATION_DEFAULTS = {
    'confirmation_enabled':  False,
    'confirmation_days':     [1, 2],
    'confirmation_template': '',
}

def _load_global():
    try:
        with open(_SETTINGS_PATH) as f:
            data = json.load(f)
    except Exception:
        data = {}
    merged = {'clerk_summary_enabled': True, 'clerk_summary_time': '18:00'}
    merged.update(_CONFIRMATION_DEFAULTS)
    merged.update(data)
    return merged

def _save_global(data):
    with open(_SETTINGS_PATH, 'w') as f:
        json.dump(data, f, indent=2)


# ── Routes ───────────────────────────────────────────────────────────────────

@email_bp.route('/settings', methods=['GET'])
def get_global_settings():
    return jsonify(_load_global())

@email_bp.route('/settings', methods=['PUT'])
def save_global_settings():
    data = request.get_json() or {}
    current = _load_global()
    current.update({
        'clerk_summary_enabled': bool(data.get('clerk_summary_enabled', current.get('clerk_summary_enabled', True))),
        'clerk_summary_time':    data.get('clerk_summary_time', current.get('clerk_summary_time', '18:00')),
    })
    # Confirmation email settings
    if 'confirmation_enabled' in data:
        current['confirmation_enabled'] = bool(data['confirmation_enabled'])
    if 'confirmation_days' in data:
        days = data['confirmation_days']
        if isinstance(days, list):
            current['confirmation_days'] = [int(d) for d in days if str(d).isdigit() or isinstance(d, int)]
    if 'confirmation_template' in data:
        current['confirmation_template'] = str(data['confirmation_template'])
    _save_global(current)
    return jsonify({'success': True, 'settings': current})


@email_bp.route('/client/<int:client_id>/settings', methods=['GET'])
def get_client_email_settings(client_id):
    client = Client.query.get_or_404(client_id)
    prefs = DEFAULT_CLIENT_PREFS.copy()
    if client.email_notifications:
        try:
            saved = json.loads(client.email_notifications)
            prefs.update(saved)
        except Exception:
            pass
    return jsonify({'client_id': client_id, 'client_name': client.name,
                    'email': client.email, 'prefs': prefs})


@email_bp.route('/client/<int:client_id>/settings', methods=['PUT'])
def save_client_email_settings(client_id):
    client = Client.query.get_or_404(client_id)
    data = request.get_json() or {}
    prefs = DEFAULT_CLIENT_PREFS.copy()
    for key in DEFAULT_CLIENT_PREFS:
        if key in data:
            prefs[key] = bool(data[key])
    client.email_notifications = json.dumps(prefs)
    db.session.commit()
    return jsonify({'success': True, 'client_id': client_id, 'prefs': prefs})


@email_bp.route('/test', methods=['POST'])
def send_test_email():
    from routes.email_service import _send, _wrap
    data = request.get_json() or {}
    to   = data.get('to', '')
    if not to:
        return jsonify({'success': False, 'error': 'No recipient provided'}), 400
    body = _wrap('<h2>Test Email</h2><p>If you received this, InspectPro email is configured correctly.</p>', 'Test Email')
    ok, err = _send(
        os.environ.get('SMTP_FROM', 'no-reply@lminventories.co.uk'),
        to, 'InspectPro — Test Email', body
    )
    return jsonify({'success': ok, 'error': err})


@email_bp.route('/clerk-summary/run', methods=['POST'])
def run_clerk_summaries_now():
    """Manually trigger clerk summaries — useful for testing."""
    count, errors = _send_all_clerk_summaries()
    return jsonify({'success': True, 'sent': count, 'errors': errors})


@email_bp.route('/confirmation/run', methods=['POST'])
def run_confirmation_emails_now():
    """Manually trigger confirmation emails — useful for testing."""
    settings = _load_global()
    if not settings.get('confirmation_enabled', False):
        return jsonify({'success': False, 'error': 'Confirmation emails are disabled'}), 400
    count, errors = _send_all_pending_confirmations(settings)
    return jsonify({'success': True, 'sent': count, 'errors': errors})


# ── Notification trigger (called from inspections routes) ────────────────────

def trigger_inspection_notification(event, inspection):
    """
    Call this from your inspections blueprint after create/update/complete.
    event: 'created' | 'updated' | 'completed' | 'reminder'
    """
    try:
        from routes.email_service import send_inspection_notification
        client   = inspection.client if hasattr(inspection, 'client') else \
                   db.session.get(Client, inspection.property.client_id) if inspection.property else None
        prop     = inspection.property
        if not client or not client.email:
            return

        # Check per-client prefs
        prefs = DEFAULT_CLIENT_PREFS.copy()
        if client.email_notifications:
            try:
                prefs.update(json.loads(client.email_notifications))
            except Exception:
                pass

        key_map = {
            'created': 'inspection_created', 'updated': 'inspection_updated',
            'completed': 'inspection_completed', 'reminder': 'inspection_reminder',
        }
        if not prefs.get(key_map.get(event, ''), True):
            return  # disabled for this client

        send_inspection_notification(event, inspection, client, prop)
    except Exception as e:
        print(f'[email] notification error ({event}): {e}')


# ── Welcome email triggers ────────────────────────────────────────────────────

def trigger_welcome_user(user, plain_password):
    """Call from users route immediately after creating a new user."""
    try:
        from routes.email_service import send_welcome_user
        send_welcome_user(user, plain_password)
    except Exception as e:
        print(f'[email] welcome user error: {e}')


def trigger_welcome_client(client, plain_password):
    """Call from clients route immediately after creating a new client."""
    try:
        from routes.email_service import send_welcome_client
        send_welcome_client(client, plain_password)
    except Exception as e:
        print(f'[email] welcome client error: {e}')


def trigger_typist_assignment(inspection):
    """
    Call from inspections route when status changes to 'processing'.
    Notifies the assigned typist that the report is ready for them.
    """
    try:
        from routes.email_service import send_typist_assignment
        typist = inspection.typist if getattr(inspection, 'typist', None) else                  db.session.get(User, inspection.typist_id) if inspection.typist_id else None
        if not typist or not typist.email:
            return
        prop   = inspection.property
        client = prop.client if prop else None
        send_typist_assignment(typist, inspection, prop, client)
    except Exception as e:
        print(f'[email] typist assignment error: {e}')



# ── Confirmation email logic ─────────────────────────────────────────────────

def _resolve_confirmation_recipient(inspection):
    """
    Return (email, name) for whoever holds the keys for this inspection.
    Driven by inspection.key_location (structured dropdown value).
    Falls back to client email if no specific holder found.
    """
    key_location = getattr(inspection, 'key_location', None) or ''
    prop = inspection.property
    client = prop.client if prop else None

    if key_location == 'With Tenant':
        email = getattr(inspection, 'tenant_email', None) or ''
        name  = getattr(inspection, 'tenant_name',  None) or 'Tenant'
        if email:
            return email, name

    if key_location in ('With Landlord',):
        # Future: landlord has separate email field. For now fall through to client.
        pass

    if key_location == 'With Agent':
        # Agent = client (the letting agent who booked)
        if client and client.email:
            return client.email, client.name or 'Agent'

    # Default: client email covers 'With Agent', 'At Property', 'At Concierge',
    # 'In Key Safe', 'With Landlord' (until landlord field exists), and unknown values.
    if client and client.email:
        return client.email, client.name or 'Client'

    return None, None


def _send_all_pending_confirmations(settings=None):
    """
    For each enabled lead-day, find inspections scheduled exactly that many days
    from today and send a confirmation email to the key holder.
    Skips inspections with status cancelled or complete.
    """
    from routes.email_service import send_confirmation_email
    if settings is None:
        settings = _load_global()

    days_list = settings.get('confirmation_days', [1, 2])
    template  = settings.get('confirmation_template', '') or None
    today     = date.today()
    sent      = 0
    errors    = []

    for days_before in days_list:
        target_date = today + timedelta(days=int(days_before))

        inspections = (
            Inspection.query
            .filter(
                db.func.date(
                    db.func.coalesce(Inspection.conduct_date, Inspection.scheduled_date)
                ) == target_date,
                Inspection.status.notin_(['cancelled', 'complete'])
            )
            .all()
        )

        for insp in inspections:
            prop = insp.property
            recipient_email, recipient_name = _resolve_confirmation_recipient(insp)
            if not recipient_email:
                continue
            try:
                ok, err = send_confirmation_email(
                    recipient_email, recipient_name, insp, prop,
                    days_before=days_before, template=template
                )
                if ok:
                    sent += 1
                else:
                    errors.append(f'Insp #{insp.id} ({days_before}d): {err}')
            except Exception as e:
                errors.append(f'Insp #{insp.id} ({days_before}d): {e}')

    return sent, errors


# ── Report email failure alert ───────────────────────────────────────────────

def _check_and_alert_email_failures():
    """
    Check for any 'email_failed' activity events logged today (Europe/London
    calendar day) and, if there are any, send one summary alert to the office.
    Does nothing if there were no failures — this must never send a "0
    failures" email. Called by the 17:00 Europe/London scheduled job.
    """
    from routes.email_service import send_email_failure_alert

    london = ZoneInfo('Europe/London')
    now_london = datetime.now(london)
    day_start_london = now_london.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc = day_start_london.astimezone(timezone.utc).replace(tzinfo=None)
    day_end_utc   = (day_start_london + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)

    rows = (
        InspectionActivity.query
        .filter(
            InspectionActivity.event_type == 'email_failed',
            InspectionActivity.created_at >= day_start_utc,
            InspectionActivity.created_at <  day_end_utc,
        )
        .order_by(InspectionActivity.created_at.asc())
        .all()
    )
    if not rows:
        return 0, None

    failures = []
    for row in rows:
        insp = row.inspection
        prop = insp.property if insp else None
        # detail is formatted as "Failed to send to <recipients>: <error>" for
        # a real send failure, or "Failed to send: <reason>" for a pre-send
        # failure (no recipients resolved, PDF generation crashed) — the
        # "to <recipients>" segment is only present in the first form, so only
        # strip/split when that exact prefix matches; otherwise show the whole
        # message as the error and leave recipients blank.
        detail = row.detail or ''
        _prefix = 'Failed to send to '
        if detail.startswith(_prefix):
            recipients, _, error = detail[len(_prefix):].partition(': ')
        else:
            recipients, error = '', detail
        if not error:
            error = detail or 'Unknown error'
        failures.append({
            'inspection_id':    row.inspection_id,
            'property_address': (prop.address if prop else None) or f'Inspection #{row.inspection_id}',
            'recipients':       recipients,
            'error':            error,
            'time':             row.created_at.replace(tzinfo=timezone.utc).astimezone(london).strftime('%H:%M') if row.created_at else '—',
        })

    ok, err = send_email_failure_alert(failures)
    if not ok:
        print(f'[email] failure-alert send itself failed (non-fatal): {err}')
    return len(failures), err if not ok else None


# ── Clerk daily summary logic ────────────────────────────────────────────────

ADMIN_TASK_ROLES = ('admin', 'manager')
ADMIN_TASK_WINDOW_DAYS = 7
_ADMIN_TASK_TYPES = ('check_in', 'inventory', 'check_out')


def _admin_tasks_for(user, sheet_date):
    """
    Check In/Outs this admin/manager still has to arrange with the tenant: their own
    not-yet-started jobs from the sheet's date up to 7 days later (inclusive) that haven't
    been marked "confirmed with tenant". Returns [(inspection, property)], soonest first.
    """
    start = datetime.combine(sheet_date, datetime.min.time())
    end = start + timedelta(days=ADMIN_TASK_WINDOW_DAYS + 1)
    rows = (
        Inspection.query
        .filter(
            Inspection.inspector_id == user.id,
            Inspection.conduct_date >= start,
            Inspection.conduct_date < end,
            Inspection.inspection_type.in_(_ADMIN_TASK_TYPES),
            Inspection.status.in_(['created', 'assigned']),
            Inspection.tenant_confirmed.is_(False),
            Inspection.pdf_import.is_(False),
        )
        .order_by(Inspection.conduct_date.asc(), Inspection.id.asc())
        .all()
    )
    return [(i, i.property) for i in rows]


def _send_all_clerk_summaries():
    """Send every assignee (any role) their next-day schedule."""
    from routes.email_service import send_clerk_daily_summary
    tomorrow = date.today() + timedelta(days=1)
    # Anyone with a job assigned tomorrow gets a schedule — clerks, managers, admins, whoever.
    # Admins/managers also get one on days with no jobs if they still have a Check In/Out to
    # arrange with the tenant (the "Admin tasks" reminder), until it's marked confirmed.
    clerks   = User.query.filter(User.id.in_(
        db.session.query(Inspection.inspector_id).filter(
            Inspection.inspector_id.isnot(None),
            db.func.date(db.func.coalesce(Inspection.conduct_date, Inspection.scheduled_date)) == tomorrow,
            Inspection.status.notin_(['cancelled']),
        )
    )).all()
    seen = {c.id for c in clerks}
    clerks += [u for u in User.query.filter(User.role.in_(ADMIN_TASK_ROLES)).all() if u.id not in seen]
    sent     = 0
    errors   = []

    # Heads Up Reports are never their own job: they ride along with the full
    # inspection at the same property on the same day, shown as "+ Heads Up Report".
    day_expr = db.func.date(db.func.coalesce(Inspection.conduct_date, Inspection.scheduled_date))
    heads_up_property_ids = {
        pid for (pid,) in db.session.query(Inspection.property_id).filter(
            Inspection.inspection_type == 'heads_up',
            day_expr == tomorrow,
            Inspection.status.notin_(['cancelled']),
        ).all()
    }

    for clerk in clerks:
        if not clerk.email:
            continue
        # Find inspections assigned to this clerk tomorrow
        inspections = (
            Inspection.query
            .filter(
                Inspection.inspector_id == clerk.id,
                day_expr == tomorrow,
                Inspection.status.notin_(['cancelled']),
                db.or_(Inspection.inspection_type != 'heads_up', Inspection.inspection_type.is_(None)),
            )
            .order_by(Inspection.conduct_time_preference)
            .all()
        )
        admin_tasks = _admin_tasks_for(clerk, tomorrow) if clerk.role in ADMIN_TASK_ROLES else []
        if not inspections and not admin_tasks:
            continue  # nothing tomorrow and nothing to arrange — don't send an empty email

        tuples = []
        for insp in inspections:
            prop   = insp.property
            client = prop.client if prop else None
            tuples.append((insp, prop, client))

        ok, err = send_clerk_daily_summary(clerk, tuples, heads_up_property_ids=heads_up_property_ids,
                                           admin_tasks=admin_tasks, sheet_date=tomorrow)
        if ok:
            sent += 1
        else:
            errors.append(f'{clerk.name}: {err}')

    return sent, errors


# ── Transient template cleanup ───────────────────────────────────────────────

def purge_orphaned_transient_templates(min_age_days: int = 7) -> int:
    """
    Delete is_transient templates that are no longer referenced by any inspection.

    Transient templates are auto-generated when a PDF is imported.  They are
    kept only so that the inspection can render its report structure; once the
    inspection is deleted (or the template was created but never attached) the
    template is dead weight.

    Safety guards:
    • Only templates older than *min_age_days* (default 7) are touched.
    • A template still referenced by at least one Inspection is never removed,
      even if it is marked is_transient.

    Returns the number of templates deleted.
    """
    from datetime import timezone, timedelta
    from models import db, Template, Inspection
    from sqlalchemy import exists

    cutoff = datetime.now(timezone.utc) - timedelta(days=min_age_days)

    # Subquery: template IDs still used by at least one inspection
    referenced = db.session.query(Inspection.template_id).filter(
        Inspection.template_id.isnot(None)
    ).subquery()

    orphans = (
        db.session.query(Template)
        .filter(
            Template.is_transient == True,
            Template.created_at < cutoff,
            ~Template.id.in_(referenced),
        )
        .all()
    )

    count = len(orphans)
    for t in orphans:
        db.session.delete(t)
    if count:
        db.session.commit()
        print(f'[cleanup] purged {count} orphaned transient template(s)')
    return count


# ── APScheduler registration ──────────────────────────────────────────────────

def schedule_clerk_summaries(app):
    """
    Register the daily jobs: clerk summaries and confirmation emails.
    Call this once after create_app():
        from email_notifications import schedule_clerk_summaries
        schedule_clerk_summaries(app)
    """
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger

        scheduler = BackgroundScheduler(timezone='Europe/London')

        def _paused():
            """True while the InspectPro Platform has this company suspended: no automatic emails then."""
            with app.app_context():
                from services import platform as _plat
                return _plat.suspended()

        def clerk_job():
            if _paused():
                return
            settings = _load_global()
            if not settings.get('clerk_summary_enabled', True):
                return
            with app.app_context():
                sent, errors = _send_all_clerk_summaries()
                print(f'[email] clerk summaries: {sent} sent, errors: {errors}')

        # Parse HH:MM from settings at startup; default 18:00
        settings = _load_global()
        t = settings.get('clerk_summary_time', '18:00').split(':')
        hour, minute = int(t[0]), int(t[1]) if len(t) > 1 else 0

        scheduler.add_job(clerk_job, CronTrigger(hour=hour, minute=minute, timezone='Europe/London'))

        # Confirmation emails fire at 8am daily
        def confirmation_job():
            if _paused():
                return
            conf_settings = _load_global()
            if not conf_settings.get('confirmation_enabled', False):
                return
            with app.app_context():
                sent, errors = _send_all_pending_confirmations(conf_settings)
                print(f'[email] confirmation emails: {sent} sent, errors: {errors}')

        scheduler.add_job(confirmation_job, CronTrigger(hour=8, minute=0, timezone='Europe/London'))

        # Report email failure alert fires at 5pm daily — only sends if there
        # were any 'email_failed' activity events logged that day.
        def email_failure_alert_job():
            with app.app_context():
                count, err = _check_and_alert_email_failures()
                if count:
                    print(f'[email] failure alert: {count} failure(s) today, alert sent (err={err})')

        scheduler.add_job(email_failure_alert_job, CronTrigger(hour=17, minute=0, timezone='Europe/London'))

        # Daily invoice run: generates and sends invoices for clients switched on in Settings > Billing.
        # Does nothing for a client until invoicing is on and a start date is set.
        def invoice_job():
            if _paused():
                return
            with app.app_context():
                try:
                    from services import billing, invoicing
                    billing.seed_defaults()
                    result = invoicing.run_daily()
                    print(f'[invoices] generated {len(result["generated"])}, sent {len(result["sent"])}, '
                          f'failed {len(result["failed"])} {result["failed"] or ""}')
                except Exception as e:
                    print(f'[invoices] daily run error: {e}')

        try:
            from services import billing as _billing
            with app.app_context():
                _run = str(_billing.get_settings().get('invoice_run_time') or '18:30').split(':')
            inv_hour, inv_minute = int(_run[0]), int(_run[1]) if len(_run) > 1 else 0
        except Exception:
            inv_hour, inv_minute = 18, 30
        scheduler.add_job(invoice_job, CronTrigger(hour=inv_hour, minute=inv_minute, timezone='Europe/London'))

        # Per-client pre-inspection emails (replaces the Apps Script's sendPreInspectionEmails).
        # Does nothing for a client until its pre-inspection emails are on and a start date is set.
        def pre_inspection_job():
            if _paused():
                return
            with app.app_context():
                try:
                    from services import pre_inspection
                    result = pre_inspection.run_daily()
                    print(f'[pre-inspection] sent {len(result["sent"])}, failed {len(result["failed"])} {result["failed"] or ""}')
                except Exception as e:
                    print(f'[pre-inspection] daily run error: {e}')

        try:
            from services import billing as _b2
            with app.app_context():
                _pre = str(_b2.get_settings().get('pre_inspection_run_time') or '08:00').split(':')
            pre_hour, pre_minute = int(_pre[0]), int(_pre[1]) if len(_pre) > 1 else 0
        except Exception:
            pre_hour, pre_minute = 8, 0
        scheduler.add_job(pre_inspection_job, CronTrigger(hour=pre_hour, minute=pre_minute, timezone='Europe/London'))

        # ── Keep-alive ping ───────────────────────────────────────────────────
        # Railway (and similar PaaS platforms) will sleep the container after
        # ~15 minutes of inactivity on lower-tier plans. The first request after
        # sleep triggers a cold start that can take 10-30 seconds — exactly the
        # "takes forever to load" symptom. Pinging /health every 8 minutes keeps
        # the process warm at all times.
        import requests as _req
        import os as _os

        def _keepalive_job():
            url = _os.environ.get('RAILWAY_PUBLIC_DOMAIN', '')
            if not url:
                return   # skip in local dev / environments without a public URL
            if not url.startswith('http'):
                url = 'https://' + url
            try:
                _req.get(f'{url}/health', timeout=10)
            except Exception:
                pass  # silent — this is best-effort only

        from apscheduler.triggers.interval import IntervalTrigger
        scheduler.add_job(_keepalive_job, IntervalTrigger(minutes=8))

        # ── Transient template purge ──────────────────────────────────────────
        # Runs at 03:00 each night. Deletes orphaned PDF-import templates that
        # are no longer attached to any inspection and are at least 7 days old.
        def _cleanup_job():
            with app.app_context():
                try:
                    purge_orphaned_transient_templates()
                except Exception as e:
                    print(f'[cleanup] transient template purge error: {e}')

        scheduler.add_job(_cleanup_job, CronTrigger(hour=3, minute=0, timezone='Europe/London'))

        # Link to the InspectPro Platform. Does nothing unless PLATFORM_URL and PLATFORM_SECRET are set.
        from services import platform as _platform_link
        if _platform_link.is_linked():
            from datetime import date as _date, datetime as _dt, timedelta as _td, timezone as _tz

            def _platform_sync_job():
                # fetch the latest settings (suspension, plan, rates), then report today's usage so the dashboard is live
                with app.app_context():
                    _platform_link.refresh()
                    _platform_link.push_usage(_dt.now(_tz.utc).date())

            def _platform_usage_job():
                with app.app_context():
                    _platform_link.push_usage(_dt.now(_tz.utc).date() - _td(days=1))     # yesterday, now complete

            scheduler.add_job(_platform_sync_job, IntervalTrigger(minutes=5), next_run_time=_dt.now(_tz.utc))
            scheduler.add_job(_platform_usage_job, CronTrigger(hour=1, minute=10, timezone='Europe/London'))
            print('[platform] linked to the InspectPro Platform: syncing every 5 minutes')

        scheduler.start()
        print(f'[email] clerk summary scheduler started — fires at {hour:02d}:{minute:02d} Europe/London')
        print(f'[email] confirmation email scheduler started — fires at 08:00 Europe/London')
        print('[email] report email failure alert scheduled — fires at 17:00 Europe/London')
        print('[email] keep-alive ping scheduled every 8 minutes')
        print('[cleanup] transient template purge scheduled — fires at 03:00 Europe/London')
        return scheduler
    except ImportError:
        print('[email] APScheduler not installed — scheduled emails disabled. Run: pip install apscheduler')
        return None
