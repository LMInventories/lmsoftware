"""
services/pre_inspection.py
──────────────────────────
The "Upcoming Property Inspection – Confirmation Required" email the Apps Script sent two days
before a job, now driven by each client's billing profile (who gets it, how many days ahead, the
wording) and recorded in email_log so a job is never emailed twice.

A job is emailed when all of these hold:
  • its client's profile has pre-inspection emails ON, with recipients and a start date;
  • the job is exactly `pre_inspection_days` days away (as the script did);
  • that sending day is on or after the profile's start date (so nothing the old automation
    already sent goes out again);
  • the job is not cancelled, complete, a heads-up or an imported PDF;
  • no pre-inspection email has already been sent for it.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from services import billing, branding, email_layout, mailer

DEFAULT_SUBJECT = 'Upcoming Property Inspection – Confirmation Required'
DEFAULT_BODY = ('Good morning,\n\nThis is a quick confirmation regarding the inspection scheduled for {date} at:\n\n'
                '• {address}\n\nPlease confirm:\n• Key arrangements unchanged\n• No contractors/works\n'
                '• Property accessible\n\nKind regards,\n{company}')

_SKIP_STATUS = ('cancelled', 'complete')


def _long_date(day: date) -> str:
    return f'{day.strftime("%A")} {day.day} {day.strftime("%B %Y")}'


def already_sent(inspection_id: int) -> bool:
    from models import EmailLog
    return EmailLog.query.filter_by(kind='pre_inspection', inspection_id=inspection_id, status='sent').first() is not None


def due_jobs(today: Optional[date] = None) -> list:
    """[(inspection, profile)] to email today. Writes nothing."""
    from models import ClientBillingProfile, Inspection, Property
    today = today or date.today()
    out = []
    for profile in ClientBillingProfile.query.filter_by(pre_inspection_enabled=True).all():
        if profile.pre_inspection_start_date is None or today < profile.pre_inspection_start_date:
            continue
        if not mailer.split_addresses(profile.pre_inspection_recipients):
            continue
        target = today + timedelta(days=int(profile.pre_inspection_days or 0))
        jobs = (billing.light(Inspection.query).join(Property, Inspection.property_id == Property.id)
                .filter(Property.client_id == profile.client_id, Inspection.pdf_import.is_(False),
                        Inspection.inspection_type != 'heads_up', Inspection.status.notin_(_SKIP_STATUS))
                .all())
        for insp in jobs:
            when = (insp.conduct_date or insp.scheduled_date)
            if when is None or when.date() != target or billing.is_backdated(insp) or already_sent(insp.id):
                continue
            out.append((insp, profile))
    return out


def send_one(inspection, profile) -> tuple[bool, Optional[str]]:
    settings = billing.get_settings()
    when = (inspection.conduct_date or inspection.scheduled_date).date()
    values = {'date': _long_date(when), 'address': inspection.property.address or '',
              'reference': inspection.reference_number or '',
              'client': (inspection.property.client.company or inspection.property.client.name or '') if inspection.property.client else '',
              'company': branding.company_name()}
    subject = profile.pre_inspection_subject or DEFAULT_SUBJECT
    for key, value in values.items():
        subject = subject.replace('{' + key + '}', str(value))
    body, inline = email_layout.wrap(mailer.fill_template(profile.pre_inspection_body or DEFAULT_BODY, values), subject)
    bcc = profile.bcc or settings.get('default_bcc') or None
    return mailer.send_mail('pre_inspection', profile.pre_inspection_recipients, subject, body,
                            from_addr=profile.from_override or None, bcc=bcc, inspection_id=inspection.id,
                            dry_run=bool(settings.get('email_dry_run')) or None,
                            inline_images=inline)


def run_daily(today: Optional[date] = None, dry: bool = False) -> dict:
    """Send what is due. One failure never stops the rest. dry=True lists without sending or logging."""
    result = {'sent': [], 'failed': []}
    for insp, profile in due_jobs(today):
        label = f'{insp.reference_number or insp.id} {insp.property.address}'
        if dry:
            result['sent'].append(label)
            continue
        try:
            ok, err = send_one(insp, profile)
            (result['sent'] if ok else result['failed']).append(label if ok else f'{label}: {err}')
        except Exception as exc:
            from models import db
            db.session.rollback()
            result['failed'].append(f'{label}: {exc}')
    return result
