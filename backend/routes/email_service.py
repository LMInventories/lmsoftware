"""
email_service.py — Core HTTP email sender (Resend API) and all email templates for InspectPro.

Templates:
  - send_inspection_notification()  → client notification emails
  - send_clerk_daily_summary()       → 6pm clerk work summary
  - send_report_complete()           → report complete with PDF attachment (reports@ address)

Env vars required on Railway:
  RESEND_API_KEY     re_xxxxxxxxxxxx  (from resend.com dashboard)
  SMTP_FROM          no-reply@lminventories.co.uk  (verified sender on Resend)
  SMTP_FROM_REPORTS  no-reply@lminventories.co.uk  (can be the same address)
  APP_BASE_URL       https://app.lminventories.co.uk   (used in email links)
"""

import os
import base64
from datetime import datetime
import resend

# ── Config ──────────────────────────────────────────────────────────────────
RESEND_API_KEY     = os.environ.get('RESEND_API_KEY', '')
SMTP_FROM          = os.environ.get('SMTP_FROM',          'no-reply@lminventories.co.uk')
SMTP_FROM_REPORTS  = os.environ.get('SMTP_FROM_REPORTS',  'no-reply@lminventories.co.uk')
SMTP_FROM_NAME     = os.environ.get('SMTP_FROM_NAME',     'L&M Inventories')
SMTP_REPLY_TO      = os.environ.get('SMTP_REPLY_TO',      'info@lminventories.co.uk')
APP_BASE_URL       = os.environ.get('APP_BASE_URL', 'https://app.lminventories.co.uk/')

resend.api_key = RESEND_API_KEY


def _with_name(addr):
    """Wrap an email address with the sender display name: 'Name <addr>'."""
    if SMTP_FROM_NAME:
        return f'{SMTP_FROM_NAME} <{addr}>'
    return addr


# ── Low-level sender ─────────────────────────────────────────────────────────

def _send(from_addr, to_addrs, subject, html_body, attachments=None):
    """
    Send an email via Resend SDK (avoids Railway's outbound SMTP port block).
    to_addrs: list of strings or a comma-separated string.
    attachments: list of (filename, bytes) tuples.
    Returns (True, None) on success, (False, error_message) on failure.
    """
    if not RESEND_API_KEY:
        return False, 'RESEND_API_KEY not configured'

    # Normalise: accept a bare string, a list of strings, or a list where an
    # element is itself a comma-separated string (e.g. ['a@b.com, c@d.com']).
    if isinstance(to_addrs, str):
        to_addrs = [to_addrs]
    flat = []
    for addr in to_addrs:
        for a in str(addr).split(','):
            a = a.strip()
            if a:
                flat.append(a)
    to_addrs = flat
    if not to_addrs:
        return False, 'No recipients'

    params: resend.Emails.SendParams = {
        'from':     _with_name(from_addr),
        'to':       to_addrs,
        'subject':  subject,
        'html':     html_body,
        'reply_to': SMTP_REPLY_TO,
    }

    if attachments:
        params['attachments'] = [
            {
                'filename': fname,
                'content':  base64.b64encode(fdata).decode('utf-8'),
            }
            for fname, fdata in attachments
        ]

    try:
        print(f'[resend] sending to {to_addrs}')
        result = resend.Emails.send(params)
        print(f'[resend] sent OK — id: {result.get("id")}')
        return True, None
    except Exception as e:
        print(f'[resend] ERROR: {e}')
        return False, str(e)


# ── Shared HTML chrome ───────────────────────────────────────────────────────

def _wrap(content_html, title='InspectPro'):
    """
    Outlook-safe HTML wrapper using table-based layout with inline styles.
    Outlook (desktop + mobile) ignores <style> blocks and most CSS classes.
    All layout and typography must be inline on the elements themselves.
    """
    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<meta http-equiv="X-UA-Compatible" content="IE=edge"/>
<meta name="x-apple-disable-message-reformatting"/>
<title>{title}</title>
<!--[if mso]>
<noscript><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml></noscript>
<![endif]-->
<style>
  body, table, td {{ font-family: Arial, Helvetica, sans-serif !important; }}
  img {{ border: 0; height: auto; line-height: 100%; outline: none; text-decoration: none; }}
  table {{ border-collapse: collapse !important; }}
  body {{ margin: 0 !important; padding: 0 !important; background-color: #f1f5f9; }}
  @media only screen and (max-width: 620px) {{
    .email-container {{ width: 100% !important; }}
    .fluid {{ max-width: 100% !important; height: auto !important; }}
    td.body-pad {{ padding: 20px !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;">
<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="background-color:#f1f5f9;">
  <tr>
    <td style="padding:24px 16px;">
      <!-- Email container -->
      <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="620" class="email-container" style="margin:0 auto;background-color:#ffffff;border-radius:8px;overflow:hidden;">

        <!-- Header -->
        <tr>
          <td style="background-color:#ffffff;padding:20px 32px;border-bottom:2px solid #1e3a8a;text-align:center;">
            <img src="https://app.lminventories.co.uk/ip-logo.png" alt="InspectPro" width="260" style="display:inline-block;height:auto;border:0;" />
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td class="body-pad" style="padding:28px 32px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;line-height:1.6;">
            {content_html}
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="padding:16px 32px;background-color:#f8fafc;border-top:1px solid #e2e8f0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;">
            This email was sent automatically by InspectPro &middot; Property Reporting<br/>
            Please do not reply to this email.
          </td>
        </tr>

      </table>
    </td>
  </tr>
</table>
</body>
</html>"""


# ── Inspection type display name ─────────────────────────────────────────────

from utils.inspection_labels import (type_label as _type_label, report_name as _report_name, type_phrase as _type_phrase,
                                     label_for as _label_for, report_name_for as _report_name_for, phrase_for as _phrase_for)


def _fmt_date(d):
    if not d:
        return '—'
    try:
        if isinstance(d, str):
            d = datetime.fromisoformat(d)
        return d.strftime('%-d %B %Y')
    except Exception:
        return str(d)


def _fmt_time(t):
    """Parse conduct_time_preference into a display string."""
    if not t:
        return 'Anytime'
    t = str(t).strip().lower()
    if t in ('', 'anytime'):
        return 'Anytime'
    if t == 'am':
        return 'AM'
    if t == 'pm':
        return 'PM'
    if t.startswith('specific:'):
        # format: specific:HH_MM
        try:
            _, time_part = t.split(':', 1)
            hour, minute = time_part.split('_')
            return f"{int(hour):02d}:{minute}"
        except Exception:
            return t
    return t


def _sort_key(t):
    """Return a numeric sort key for ordering inspections by time preference.
    Order: specific AM → AM → specific PM → PM → Anytime
    """
    if not t:
        return (4, 0)
    t = str(t).strip().lower()
    if t.startswith('specific:'):
        try:
            _, time_part = t.split(':', 1)
            hour, minute = time_part.split('_')
            total_mins = int(hour) * 60 + int(minute)
            # AM specifics (before 12:00) → bucket 0, PM specifics → bucket 2
            return (0, total_mins) if int(hour) < 12 else (2, total_mins)
        except Exception:
            return (2, 0)
    if t == 'am':
        return (1, 0)
    if t == 'pm':
        return (3, 0)
    return (4, 0)  # anytime last


# Job size → on-site duration. 1-2 bedrooms is a 1 hour job, 3+ bedrooms is 2 hours.
def _schedule_duration_mins(bedrooms):
    return 120 if (bedrooms is not None and bedrooms >= 3) else 60

# Check In / Inventory: the booked "specific" time is the check-in time itself
# — the clerk must be on-site earlier, for however long the job takes based on
# bedroom count. Check Out (and everything else): the booked time is the
# clerk's arrival time, and the job runs forward from there.
_ARRIVE_BEFORE_TYPES = ('check_in', 'inventory')

def _schedule_window(inspection, bedrooms):
    """
    Compute the clerk's schedule window for a booking made with a specific
    (exact) time. Returns (arrival_str, checkin_str) where checkin_str is
    None unless the job is Check In / Inventory (arrive-before jobs) — or
    None (not a tuple) if no specific time was booked (Anytime/AM/PM), since
    there is nothing to compute a window from.
    """
    t = getattr(inspection, 'conduct_time_preference', None)
    if not t or not str(t).strip().lower().startswith('specific:'):
        return None
    try:
        _, time_part = str(t).strip().lower().split(':', 1)
        hour, minute = time_part.split('_')
        specific_mins = int(hour) * 60 + int(minute)
    except Exception:
        return None

    duration_mins = _schedule_duration_mins(bedrooms)

    def fmt(mins):
        mins %= 1440
        return f'{mins // 60:02d}:{mins % 60:02d}'

    insp_type = (getattr(inspection, 'inspection_type', '') or '').lower()
    if insp_type in _ARRIVE_BEFORE_TYPES:
        return fmt(specific_mins - duration_mins), fmt(specific_mins)
    return fmt(specific_mins), None


def _schedule_sort_key(inspection, bedrooms):
    """Sort clerk schedules by arrival time (not the booked time), so an
    arrive-before job that starts earlier than its check-in time sorts
    correctly against the rest of the day."""
    window = _schedule_window(inspection, bedrooms)
    if window:
        arrival, _ = window
        hour, minute = arrival.split(':')
        total = int(hour) * 60 + int(minute)
        return (0, total) if int(hour) < 12 else (2, total)
    return _sort_key(getattr(inspection, 'conduct_time_preference', None))


# ── Outlook-safe inline HTML helpers ────────────────────────────────────────

def _pill(text, color='#1e40af', bg='#dbeafe'):
    return (f'<span style="display:inline-block;padding:3px 10px;border-radius:4px;'
            f'font-size:12px;font-weight:bold;color:{color};background-color:{bg};'
            f'font-family:Arial,Helvetica,sans-serif;">{text}</span>')

PILL_COLORS = {
    'blue':   ('#1e40af', '#dbeafe'),
    'green':  ('#166534', '#dcfce7'),
    'amber':  ('#92400e', '#fef3c7'),
    'purple': ('#5b21b6', '#ede9fe'),
}

def _info_table_open():
    return ('''<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" """
            """style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;margin:16px 0;">\n''')

def _info_table_close():
    return '</table>\n'

def _info_row(label, value, last=False):
    border = '' if last else 'border-bottom:1px solid #f1f5f9;'
    return (f'''<tr>
  <td style="{border}padding:8px 16px;font-family:Arial,Helvetica,sans-serif;font-size:13px;"""
          """color:#94a3b8;font-weight:bold;width:130px;vertical-align:top;">{label}</td>
  <td style="{border}padding:8px 16px;font-family:Arial,Helvetica,sans-serif;font-size:13px;"""
          """color:#1e293b;vertical-align:top;">{value}</td>
</tr>\n''')

def _section_heading(text):
    return (f'''<p style="margin:20px 0 6px;font-family:Arial,Helvetica,sans-serif;"""
            """font-size:15px;font-weight:bold;color:#1e293b;">{text}</p>\n''')

def _btn(text, url):
    return (f'''<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:16px 0;">
  <tr>
    <td style="background-color:#1e3a8a;border-radius:6px;padding:11px 22px;">
      <a href="{url}" style="font-family:Arial,Helvetica,sans-serif;font-size:14px;"""
            """font-weight:bold;color:#ffffff;text-decoration:none;">{text}</a>
    </td>
  </tr>
</table>\n''')


# ── 1. Client notification email ─────────────────────────────────────────────

def send_inspection_notification(event, inspection, client, property_obj):
    """
    Send a notification email to a client about an inspection event.
    event: 'created' | 'updated' | 'completed' | 'reminder'
    """
    prop_addr  = getattr(property_obj, 'address', '') or '—'
    beds       = getattr(property_obj, 'bedrooms', None)
    baths      = getattr(property_obj, 'bathrooms', None)
    beds_str   = f"{beds} bed" if beds else ''
    baths_str  = f"{baths} bath" if baths else ''
    prop_detail = ', '.join(filter(None, [beds_str, baths_str]))

    insp_type  = _label_for(inspection)
    insp_date  = _fmt_date(getattr(inspection, 'conduct_date', None) or getattr(inspection, 'scheduled_date', None))
    insp_time  = _fmt_time(getattr(inspection, 'conduct_time_preference', None))
    clerk_name = inspection.inspector.name if getattr(inspection, 'inspector', None) else '—'

    event_config = {
        'created':   ('🆕 New Inspection Booked',   'pill-blue',   'New inspection scheduled'),
        'updated':   ('✏️ Inspection Updated',       'pill-amber',  'Inspection details have changed'),
        'completed': ('✅ Inspection Complete',       'pill-green',  'Inspection has been completed'),
        'reminder':  ('⏰ Inspection Reminder',       'pill-purple', 'Reminder: inspection tomorrow'),
    }
    subject, pill_class, headline = event_config.get(event, ('Inspection Update', 'pill-blue', 'Inspection update'))

    pill_c, pill_bg = PILL_COLORS.get(pill_class.replace('pill-', ''), ('#1e40af', '#dbeafe'))
    intro = 'Here is a summary of the upcoming inspection.' if event != 'completed' else 'The inspection has been completed. A full report will follow shortly.'
    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">{headline}</p>'''
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Dear {client.name},</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">{intro}</p>'''
        + _info_table_open()
        + _info_row('Property', prop_addr + (' \u00b7 ' + prop_detail if prop_detail else ''))
        + _info_row('Type', _pill(insp_type, pill_c, pill_bg))
        + _info_row('Date', insp_date + (' at ' + insp_time if insp_time else ''))
        + _info_row('Inspector', clerk_name, last=True)
        + _info_table_close()
        + '''<p style="margin:12px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">If you have any questions, please contact us directly.</p>'''
    )

    # Determine recipient — use per-inspection override if set, otherwise client email
    override = getattr(inspection, 'client_email_override', None)
    recipients = override if override else getattr(client, 'email', '')

    return _send(SMTP_FROM, recipients, subject, _wrap(body, subject))


# ── 1b. Client booking notification to admin ────────────────────────────────

ADMIN_NOTIFY_EMAIL = 'info@lminventories.co.uk'

def send_client_booking_to_admin(inspection, client, property_obj):
    """Notify info@lminventories.co.uk when a client books a new inspection."""
    prop_addr   = getattr(property_obj, 'address', '') or '—'
    insp_type   = _label_for(inspection)
    insp_date   = _fmt_date(getattr(inspection, 'conduct_date', None))
    ref         = getattr(inspection, 'reference_number', '') or '—'
    client_name = getattr(client, 'name', '—')
    client_email = getattr(client, 'email', '—')
    pill_c, pill_bg = PILL_COLORS['blue']

    subject = f'New Booking Request — {ref}'
    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">New Booking Request</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">A client has submitted a new inspection booking request.</p>'''
        + _info_table_open()
        + _info_row('Reference', ref)
        + _info_row('Client', f'{client_name} &lt;{client_email}&gt;')
        + _info_row('Property', prop_addr)
        + _info_row('Type', _pill(insp_type, pill_c, pill_bg))
        + _info_row('Date', insp_date or 'Not specified', last=True)
        + _info_table_close()
        + f'''<p style="margin:12px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Log in to the portal to assign a clerk and confirm the booking.</p>'''
    )
    return _send(SMTP_FROM, ADMIN_NOTIFY_EMAIL, subject, _wrap(body, subject))


# ── 1b. Daily report-email failure alert ────────────────────────────────────

def send_email_failure_alert(failures):
    """
    Notify info@lminventories.co.uk once a day if any report emails (automatic
    completion or manual Share PDF) failed to send. Called by the 17:00
    Europe/London scheduled job in routes/email_notifications.py, only when at
    least one failure was logged that day — see that module for the query.

    failures: list of dicts — {inspection_id, property_address, recipients,
              error, time} — time is a pre-formatted display string.
    """
    count = len(failures)
    subject = f'{count} Report Email Failure{"s" if count != 1 else ""} Today'

    rows_html = ''
    for f in failures:
        link = f"{APP_BASE_URL}/inspections/{f['inspection_id']}"
        rows_html += (
            _info_table_open()
            + _info_row('Property', f"<a href=\"{link}\" style=\"color:#1e40af;\">{f['property_address']}</a>")
            + _info_row('Recipients', f['recipients'] or '—')
            + _info_row('Time', f['time'])
            + _info_row('Error', f['error'] or 'Unknown error', last=True)
            + _info_table_close()
        )

    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#dc2626;">{count} Report Email Failure{'s' if count != 1 else ''} Today</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">The following report email{'s' if count != 1 else ''} failed to send today. The client{'s' if count != 1 else ''} may not have received their report — please check and resend via Share PDF if needed.</p>'''
        + rows_html
    )
    return _send(SMTP_FROM, ADMIN_NOTIFY_EMAIL, subject, _wrap(body, subject))


# ── 1c. Booking confirmation to client ──────────────────────────────────────

def send_booking_confirmation_to_client(inspection, client, property_obj):
    """Send a booking confirmation email to the client once an admin confirms."""
    prop_addr   = getattr(property_obj, 'address', '') or '—'
    beds        = getattr(property_obj, 'bedrooms', None)
    baths       = getattr(property_obj, 'bathrooms', None)
    prop_detail = ', '.join(filter(None, [f'{beds} bed' if beds else '', f'{baths} bath' if baths else '']))
    insp_type   = _label_for(inspection)
    insp_date   = _fmt_date(getattr(inspection, 'conduct_date', None))
    insp_time   = _fmt_time(getattr(inspection, 'conduct_time_preference', None))
    clerk_name  = inspection.inspector.name if getattr(inspection, 'inspector', None) else '—'
    ref         = getattr(inspection, 'reference_number', '') or '—'
    pill_c, pill_bg = PILL_COLORS['green']

    subject = f'Inspection Booking Confirmed — {ref}'
    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Booking Confirmed</p>'''
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Dear {client.name},</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Your inspection booking has been confirmed. Here are the details:</p>'''
        + _info_table_open()
        + _info_row('Reference', ref)
        + _info_row('Property', prop_addr + (' · ' + prop_detail if prop_detail else ''))
        + _info_row('Type', _pill(insp_type, pill_c, pill_bg))
        + _info_row('Date', (insp_date or 'TBC') + (' at ' + insp_time if insp_time else ''))
        + _info_row('Inspector', clerk_name, last=True)
        + _info_table_close()
        + '''<p style="margin:12px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">If you have any questions, please don\'t hesitate to contact us.</p>'''
    )

    override = getattr(inspection, 'client_email_override', None)
    recipients = override if override else getattr(client, 'email', '')
    return _send(SMTP_FROM, recipients, subject, _wrap(body, subject))


# ── 2. Clerk daily summary ───────────────────────────────────────────────────

def _admin_tasks_html(admin_tasks, sheet_date):
    """The small "Admin tasks" block under the job list: jobs whose access (agent, landlord, tenant or keys) isn't confirmed yet."""
    if not admin_tasks:
        return ''
    items = ''
    for insp, prop in admin_tasks:
        kind = {'check_out': 'Check Out', 'inventory': 'Inventory'}.get(getattr(insp, 'inspection_type', ''), 'Check In')
        when = getattr(insp, 'conduct_date', None)
        days = (when.date() - sheet_date).days if when and sheet_date else None
        rel = {0: 'same day', 1: '+1 day'}.get(days, f'+{days} days') if days is not None else ''
        addr = (getattr(prop, 'address', '') or '—') if prop else '—'
        items += (
            '<tr><td style="padding:6px 0;border-top:1px solid #e2e8f0;font-family:Arial,Helvetica,sans-serif;'
            'font-size:13px;color:#334155;">'
            f'<strong>Confirm access for {kind}</strong> &mdash; {addr}<br/>'
            f'<span style="color:#64748b;">{_fmt_date(when)}{" (" + rel + ")" if rel else ""}</span>'
            '</td></tr>\n'
        )
    return (
        '<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" '
        'style="margin:24px 0 0;border:1px solid #e2e8f0;border-radius:6px;background-color:#ffffff;">'
        '<tr><td style="padding:10px 14px;">'
        '<p style="margin:0 0 4px;font-family:Arial,Helvetica,sans-serif;font-size:14px;font-weight:bold;color:#1e293b;">Admin tasks</p>'
        '<p style="margin:0 0 6px;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#64748b;">'
        'Jobs in your name in the next 7 days where access isn\'t confirmed yet.</p>'
        f'<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%">{items}</table>'
        '</td></tr></table>\n'
    )


def send_clerk_daily_summary(clerk, inspections_tomorrow, heads_up_property_ids=None, admin_tasks=None,
                             sheet_date=None):
    """
    Send a clerk their work summary for the following day.
    inspections_tomorrow: list of (inspection, property, client) tuples, sorted by time.
    heads_up_property_ids: ids of properties with a Heads Up Report that day; these
    are not separate jobs — the matching inspection just gets a "+ Heads Up Report" tag.
    """
    heads_up_property_ids = heads_up_property_ids or set()
    inspections_tomorrow = [t for t in inspections_tomorrow
                            if getattr(t[0], 'inspection_type', None) != 'heads_up']
    if not getattr(clerk, 'email', ''):
        return False, 'Clerk has no email address'

    date_str = '—'
    inspections_tomorrow = sorted(
        inspections_tomorrow,
        key=lambda x: _schedule_sort_key(x[0], getattr(x[1], 'bedrooms', None) if x[1] else None)
    )
    if inspections_tomorrow:
        d = getattr(inspections_tomorrow[0][0], 'conduct_date', None) or \
            getattr(inspections_tomorrow[0][0], 'scheduled_date', None)
        date_str = _fmt_date(d)
        sheet_day = d.date() if d else None
    else:
        # No jobs that day (admin-tasks-only sheet): the caller says which day the sheet is for.
        sheet_day = sheet_date
        if sheet_date:
            date_str = _fmt_date(datetime.combine(sheet_date, datetime.min.time()))

    count = len(inspections_tomorrow)
    rows_html = ''

    for inspection, prop, client in inspections_tomorrow:
        prop_addr  = getattr(prop, 'address', '—') if prop else '—'
        beds       = getattr(prop, 'bedrooms', None)
        baths      = getattr(prop, 'bathrooms', None)
        prop_detail = ', '.join(filter(None, [f"{beds} bed" if beds else '', f"{baths} bath" if baths else '']))
        insp_type  = _label_for(inspection)

        window = _schedule_window(inspection, beds)
        checkin_time = None
        if window:
            arrival_time, checkin_time = window
            insp_time = f'{arrival_time} - {checkin_time}' if checkin_time else arrival_time
        else:
            insp_time = _fmt_time(getattr(inspection, 'conduct_time_preference', None))
        client_name = getattr(client, 'name', '—') if client else '—'
        client_addr = getattr(client, 'address', '') if client else ''
        key_loc    = getattr(inspection, 'key_location', '') or '—'
        key_ret    = getattr(inspection, 'key_return', '') or '—'
        notes      = getattr(inspection, 'internal_notes', '') or ''

        # Meter locations from the property
        meter_elec  = getattr(prop, 'meter_electricity', '') or ''
        meter_gas   = getattr(prop, 'meter_gas', '') or ''
        meter_heat  = getattr(prop, 'meter_heat', '') or ''
        meter_water = getattr(prop, 'meter_water', '') or ''
        meter_parts = []
        if meter_elec:  meter_parts.append(f'<strong>Electricity:</strong> {meter_elec}')
        if meter_gas:   meter_parts.append(f'<strong>Gas:</strong> {meter_gas}')
        if meter_heat:  meter_parts.append(f'<strong>Heat:</strong> {meter_heat}')
        if meter_water: meter_parts.append(f'<strong>Water:</strong> {meter_water}')
        meter_html = '<br/>'.join(meter_parts) if meter_parts else ''

        hu_tag = ''
        if getattr(inspection, 'property_id', None) in heads_up_property_ids:
            hu_tag = ' <span style="font-family:Arial,Helvetica,sans-serif;font-size:13px;font-weight:bold;color:#475569;">+ Heads Up Report</span>'

        # Build row list so we can mark the last one correctly
        card_rows = [
            ('Property',        prop_addr),
            ('Bedrooms / Baths', prop_detail if prop_detail else '—'),
        ]
        if checkin_time:
            card_rows.append(('Arrival Time',  arrival_time))
            card_rows.append(('Check-In Time', checkin_time))
        card_rows.append(('Client', client_name))
        if client_addr:
            card_rows.append(('Client Address', client_addr))
        card_rows.append(('Key Collect', key_loc))
        card_rows.append(('Key Return',  key_ret))
        if meter_html:
            card_rows.append(('Meter Locations', meter_html))
        if notes:
            card_rows.append(('Internal Notes', f'<span style="color:#92400e;font-weight:bold;">{notes}</span>'))

        rows_html += (
            '''<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;margin:0 0 20px;">\n'''
            + f'''<tr><td colspan="2" style="padding:12px 16px 10px;border-bottom:1px solid #e2e8f0;">'''
            + f'''<p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:20px;font-weight:bold;color:#1e293b;">{insp_time}</p>'''
            + f'''<p style="margin:4px 0 0;">{_pill(insp_type)}{hu_tag}</p>'''
            + '</td></tr>\n'
            + ''.join(_info_row(lbl, val, last=(i == len(card_rows) - 1)) for i, (lbl, val) in enumerate(card_rows))
            + '</table>\n'
        )

    no_jobs = ''

    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Your Work Summary for {date_str}</p>'''
        f'''<p style="margin:0 0 6px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Hi {clerk.name},</p>'''
        + (f'''<p style="margin:0 0 20px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Here is your schedule for tomorrow &mdash; <strong>{count} inspection{'s' if count != 1 else ''}</strong>.</p>'''
           if count else
           '''<p style="margin:0 0 20px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">You have no inspections tomorrow, but there are jobs below still needing access confirmed.</p>''')
        + rows_html
        + no_jobs
        + _admin_tasks_html(admin_tasks, sheet_day)
        + '''<p style="margin:16px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">If anything looks incorrect, please contact the office.</p>'''
    )

    if count:
        subject = f'Your Schedule for {date_str} — {count} inspection{"s" if count != 1 else ""}'
    else:
        subject = f'Admin tasks for {date_str} — {len(admin_tasks or [])} to confirm access'
    return _send(SMTP_FROM, clerk.email, subject, _wrap(body, subject))


# ── 3. Welcome emails (new user / new client) ───────────────────────────────

ROLE_LABELS = {
    'admin':   'Administrator',
    'manager': 'Manager',
    'clerk':   'Clerk / Inspector',
    'typist':  'Typist',
}

def send_welcome_user(user, plain_password):
    """
    Send a welcome email to a newly created user (any role).
    plain_password: the password as typed before hashing — only available at creation time.
    """
    if not getattr(user, 'email', ''):
        return False, 'No email address'

    role_label  = ROLE_LABELS.get(user.role, user.role.title())
    login_url   = f"{APP_BASE_URL}/login"

    role_notes = {
        'admin':   'As an administrator you have full access to all areas of InspectPro, including settings, templates, clients, and user management.',
        'manager': 'As a manager you can create and manage inspections, assign clerks and typists, and review completed reports.',
        'clerk':   'As a clerk you will be assigned inspections to carry out on-site. You can access your schedule and complete inspection reports via the InspectPro app.',
        'typist':  'As a typist you will be notified when inspection reports are ready for you to complete. Log in to the InspectPro portal to work on assigned reports.',
    }.get(user.role, '')

    body = (
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Welcome to InspectPro, {user.name}!</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Your account has been set up. Your login details are below &mdash; please change your password the first time you log in.</p>'''
        + _info_table_open()
        + _info_row('Name',     user.name)
        + _info_row('Email',    user.email)
        + _info_row('Password', f'<span style="font-family:Courier New,Courier,monospace;font-size:14px;letter-spacing:1px;color:#1e293b;">{plain_password}</span>')
        + _info_row('Role',     _pill(role_label), last=True)
        + _info_table_close()
        + f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">{role_notes}</p>'''
        + '''<p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:15px;font-weight:bold;color:#1e293b;">How to change your password</p>'''
        + f'''<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="margin:0 0 16px;">
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">1. &nbsp;Log in at <a href="{login_url}" style="color:#1e3a8a;">{login_url}</a></td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">2. &nbsp;Click your name icon in the bottom-left corner</td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">3. &nbsp;Select <strong>Change Password</strong></td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">4. &nbsp;Enter your current password, then choose a new one</td></tr>
</table>'''
        + _btn('Log In Now', login_url)
        + '''<p style="margin:16px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;">If you did not expect this email, please contact us immediately.</p>'''
    )

    subject = f'Welcome to InspectPro — Your {role_label} Account'
    return _send(SMTP_FROM, user.email, subject, _wrap(body, subject))


def send_welcome_client(client, plain_password):
    """
    Send a welcome email to a newly created client contact.
    plain_password: the password as typed before hashing.
    """
    if not getattr(client, 'email', ''):
        return False, 'No email address'

    login_url = f"{APP_BASE_URL}/login"

    account_name = client.company or 'Your account'
    body = (
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Welcome to InspectPro, {client.name}!</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">{account_name} has been set up on InspectPro &mdash; your property inspection management platform. Your login details are below. Please change your password the first time you log in.</p>'''
        + _info_table_open()
        + _info_row('Name',     client.name)
        + _info_row('Email',    client.email)
        + _info_row('Password', f'<span style="font-family:Courier New,Courier,monospace;font-size:14px;letter-spacing:1px;color:#1e293b;">{plain_password}</span>', last=True)
        + _info_table_close()
        + '''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Through InspectPro you will receive automated email notifications when inspections are scheduled, updated, or completed. Full reports will be sent to you on completion.</p>'''
        + '''<p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:15px;font-weight:bold;color:#1e293b;">How to change your password</p>'''
        + f'''<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="margin:0 0 16px;">
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">1. &nbsp;Log in at <a href="{login_url}" style="color:#1e3a8a;">{login_url}</a></td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">2. &nbsp;Click your name icon in the bottom-left corner</td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">3. &nbsp;Select <strong>Change Password</strong></td></tr>
  <tr><td style="padding:4px 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">4. &nbsp;Enter your current password, then choose a new one</td></tr>
</table>'''
        + _btn('Log In Now', login_url)
        + '''<p style="margin:16px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;">If you did not expect this email, please contact us.</p>'''
    )

    subject = f'Welcome to InspectPro — {client.company or client.name}'
    return _send(SMTP_FROM, client.email, subject, _wrap(body, subject))


# ── 4. Password reset ────────────────────────────────────────────────────────

def send_password_reset(user, reset_url, to_email=None):
    """
    Send a password reset link to the user.
    reset_url: full URL including token, e.g. https://app.lminventories.co.uk/reset-password?token=abc123
    to_email: override the send address (used when the user typed a specific address
              from a comma-separated email field, so we send only to that address).
    """
    recipient = to_email or getattr(user, 'email', '')
    if not recipient:
        return False, 'No email address'

    body = (
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Reset your InspectPro password</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Hi {user.name}, we received a request to reset your password. Click the button below to choose a new one. This link expires in 1 hour.</p>'''
        + _btn('Reset Password', reset_url)
        + '''<p style="margin:16px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;">If you didn\'t request a password reset, you can safely ignore this email — your password won\'t change.</p>'''
    )

    subject = 'InspectPro — Reset your password'
    return _send(SMTP_FROM, recipient, subject, _wrap(body, subject))


def send_welcome_invite(user, set_password_url):
    """The first admin of a new company: a one-time link to choose their password (valid 7 days)."""
    body = (
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Welcome to InspectPro</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Hi {user.name}, your InspectPro account is ready. Click the button below to choose your password and sign in. This link works once and expires in 7 days.</p>'''
        + _btn('Choose your password', set_password_url)
    )
    subject = 'Welcome to InspectPro — set your password'
    return _send(SMTP_FROM, user.email, subject, _wrap(body, subject))


# ── 5. Typist assigned to inspection (processing stage) ──────────────────────

def send_typist_assignment(typist, inspection, property_obj, client):
    """
    Notify a typist that an inspection has entered Processing and is ready for them.
    """
    if not getattr(typist, 'email', ''):
        return False, 'Typist has no email address'

    prop_addr   = getattr(property_obj, 'address', '—') if property_obj else '—'
    beds        = getattr(property_obj, 'bedrooms', None)
    baths       = getattr(property_obj, 'bathrooms', None)
    prop_detail = ', '.join(filter(None, [f"{beds} bed" if beds else '', f"{baths} bath" if baths else '']))
    insp_type   = _label_for(inspection)
    insp_date   = _fmt_date(getattr(inspection, 'conduct_date', None) or getattr(inspection, 'scheduled_date', None))
    clerk_name  = inspection.inspector.name if getattr(inspection, 'inspector', None) else '—'
    client_name = getattr(client, 'name', '—') if client else '—'
    login_url   = f"{APP_BASE_URL}/login"

    prop_full = prop_addr + (' \u00b7 ' + prop_detail if prop_detail else '')
    body = (
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Report Ready for Typing</p>'''
        f'''<p style="margin:0 0 6px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Hi {typist.name},</p>'''
        '''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">An inspection has been completed and is now in the <strong>Processing</strong> stage &mdash; ready for you to type up. Audio recordings and photos are available in the app.</p>'''
        + _info_table_open()
        + _info_row('Property',    prop_full)
        + _info_row('Report Type', _pill(insp_type, *PILL_COLORS['purple']))
        + _info_row('Date',        insp_date)
        + _info_row('Inspector',   clerk_name)
        + _info_row('Client',      client_name, last=True)
        + _info_table_close()
        + '''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Log in to InspectPro to open the report and begin typing. The inspection will be listed under your assigned reports.</p>'''
        + _btn('Open InspectPro', login_url)
        + '''<p style="margin:16px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;">Once you have completed the report, mark it as <strong>Review</strong> so it can be checked before sending.</p>'''
    )

    subject = f'Report Ready: {insp_type} — {prop_addr}'
    return _send(SMTP_FROM, typist.email, subject, _wrap(body, subject))


# ── 3. Report complete (with PDF) ────────────────────────────────────────────

def send_report_complete(inspection, client, property_obj, pdf_bytes=None, recipients=None,
                         pdf_download_url=None, notes=None):
    """
    Send report-complete email from reports@ address, optionally with PDF attached.

    pdf_bytes:        raw bytes of the PDF, or None to send without attachment.
    recipients:       explicit deduplicated list of email strings built by
                      pdf_generator._get_report_recipients(). Falls back to
                      client_email_override / client.email if omitted.
    pdf_download_url: when set the PDF is NOT attached; instead a prominent
                      "Download Report" button is shown pointing to this URL.
                      Used when the PDF exceeds the email attachment size limit.
    notes:            optional free-text note added by the sender via the
                      Share PDF modal — rendered as a Notes section in the email.
                      Omitted entirely if blank/None.
    """
    import html as _html

    prop_addr  = getattr(property_obj, 'address', '') or '—'
    insp_type  = _label_for(inspection)
    insp_date  = _fmt_date(getattr(inspection, 'conduct_date', None) or getattr(inspection, 'scheduled_date', None))
    clerk_name = inspection.inspector.name if getattr(inspection, 'inspector', None) else '—'

    safe_addr = prop_addr.replace(',', '').replace(' ', '_')[:40]
    pdf_name  = f"InspectPro_{insp_type}_{safe_addr}_{insp_date.replace(' ', '_')}.pdf"

    if pdf_download_url:
        # Large PDF — link instead of attachment
        intro_text = 'the completed inspection report for the property below. The report is available via the download link.'
        download_btn = (
            f'<p style="margin:20px 0 0;text-align:center;">'
            f'<a href="{pdf_download_url}" '
            f'style="display:inline-block;padding:12px 28px;background-color:#1e3a8a;color:#ffffff;'
            f'font-family:Arial,Helvetica,sans-serif;font-size:15px;font-weight:bold;'
            f'text-decoration:none;border-radius:6px;">Download Report (PDF)</a></p>'
            f'<p style="margin:10px 0 0;text-align:center;font-family:Arial,Helvetica,sans-serif;'
            f'font-size:11px;color:#94a3b8;">This link expires in 7 days.</p>'
        )
    else:
        intro_text   = ('attached ' if pdf_bytes else '') + 'the completed inspection report for the property below.'
        download_btn = ''

    # Notes section — only rendered when the sender included notes
    notes_html = ''
    if notes and notes.strip():
        escaped = _html.escape(notes.strip()).replace('\n', '<br/>')
        notes_html = (
            '<table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%"'
            ' style="background-color:#fffbeb;border:1px solid #fcd34d;border-radius:6px;margin:16px 0;">'
            '<tr><td style="padding:6px 16px 4px;font-family:Arial,Helvetica,sans-serif;'
            'font-size:11px;font-weight:bold;color:#92400e;text-transform:uppercase;'
            'letter-spacing:0.05em;">Notes</td></tr>'
            '<tr><td style="padding:4px 16px 12px;font-family:Arial,Helvetica,sans-serif;'
            f'font-size:14px;color:#1e293b;line-height:1.6;">{escaped}</td></tr>'
            '</table>'
        )

    body = (
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:17px;font-weight:bold;color:#1e293b;">Inspection Report: {insp_type}</p>'''
        f'''<p style="margin:0 0 12px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Dear {client.name},</p>'''
        f'''<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Please find {intro_text}</p>'''
        + _info_table_open()
        + _info_row('Property',    prop_addr)
        + _info_row('Report Type', _pill(insp_type, *PILL_COLORS['green']))
        + _info_row('Date',        insp_date)
        + _info_row('Inspector',   clerk_name, last=True)
        + _info_table_close()
        + download_btn
        + notes_html
        + '''<p style="margin:12px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;">Please review the report and contact us if you have any questions or concerns.</p>'''
    )

    subject = f'Inspection Report: {insp_type} — {prop_addr}'

    # Use explicit deduplicated list if provided; otherwise fall back to old logic
    if recipients:
        to_addrs = recipients
    else:
        override  = getattr(inspection, 'client_email_override', None)
        to_addrs  = override if override else (getattr(client, 'email', '') if client else '')

    if not to_addrs:
        return False, 'No recipient email'

    atts = []
    if pdf_bytes and not pdf_download_url:
        atts.append((pdf_name, pdf_bytes))

    return _send(SMTP_FROM_REPORTS, to_addrs, subject, _wrap(body, subject),
                 attachments=atts if atts else None)


# ── 6. Confirmation email (key-holder reminder N days before inspection) ─────

DEFAULT_CONFIRMATION_TEMPLATE = """Dear {recipient_name},

This is a confirmation that a {inspection_type} inspection is scheduled at {property_address} on {date}{time_str}.

Key collection: {key_location}

{inspector_line}Please ensure access is available at the time of the inspection. If you need to rearrange or have any questions, please contact us as soon as possible.

Kind regards,
InspectPro
"""


def send_confirmation_email(
    recipient_email,
    recipient_name,
    inspection,
    property_obj,
    days_before,
    template=None,
):
    """
    Send a key-holder confirmation email N days before an inspection.
    recipient_email : resolved from key_location (tenant / client / etc.)
    recipient_name  : display name for greeting
    days_before     : used in subject line (Tomorrow / in 2 days / etc.)
    template        : plain-text body from settings; supports {placeholders}.
    """
    prop_addr   = getattr(property_obj, 'address', '') or '\u2014'
    insp_type   = _label_for(inspection)
    insp_date   = _fmt_date(
        getattr(inspection, 'conduct_date', None) or
        getattr(inspection, 'scheduled_date', None)
    )
    insp_time   = _fmt_time(getattr(inspection, 'conduct_time_preference', None))
    time_str    = f' at {insp_time}' if insp_time else ''
    key_loc     = getattr(inspection, 'key_location', '') or 'as previously arranged'
    clerk       = inspection.inspector if getattr(inspection, 'inspector', None) else None
    clerk_name  = clerk.name if clerk else None
    inspector_line = f'Your inspector will be {clerk_name}. ' if clerk_name else ''

    if days_before == 1:
        day_label = 'Tomorrow'
    elif days_before == 7:
        day_label = 'in 1 week'
    else:
        day_label = f'in {days_before} days'

    subject = f'Inspection Confirmation \u2014 {prop_addr} ({day_label})'

    tmpl = (template or '').strip() or DEFAULT_CONFIRMATION_TEMPLATE

    plain_body = tmpl.format(
        recipient_name   = recipient_name,
        property_address = prop_addr,
        inspection_type  = _phrase_for(inspection),
        date             = insp_date,
        time             = insp_time or 'TBC',
        time_str         = time_str,
        key_location     = key_loc,
        inspector_name   = clerk_name or 'TBC',
        inspector_line   = inspector_line,
        days_before      = days_before,
        day_label        = day_label,
    )

    paragraphs_html = ''.join(
        f'<p style="margin:0 0 14px;font-family:Arial,Helvetica,sans-serif;'
        f'font-size:14px;color:#475569;line-height:1.6;">{line}</p>'
        for line in plain_body.strip().split('\n')
        if line.strip()
    )

    body = (
        f'<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;'
        f'font-size:17px;font-weight:bold;color:#1e293b;">'
        f'Inspection Confirmation \u2014 {day_label.capitalize()}</p>'
        + _info_table_open()
        + _info_row('Property', prop_addr)
        + _info_row('Type',     _pill(insp_type, '#1e40af', '#dbeafe'))
        + _info_row('Date',     insp_date + time_str)
        + _info_row('Keys',     key_loc, last=True)
        + _info_table_close()
        + f'<div style="margin-top:20px;">{paragraphs_html}</div>'
    )

    return _send(SMTP_FROM, recipient_email, subject, _wrap(body, subject))


# ── Signing link email ────────────────────────────────────────────────────────

def send_signing_link_email(inspection, role, signer_name, recipient_email, signing_url):
    """
    Send a signing-link email to a tenant or landlord/agent.
    inspection  — Inspection ORM object
    role        — 'tenant' | 'landlord_agent'
    signer_name — display name for the recipient
    signing_url — full tokenised URL to the signing page
    """
    address     = inspection.property.address if inspection.property else '—'
    type_label  = _label_for(inspection)
    conduct_str = _fmt_date(inspection.conduct_date)

    role_label = 'Tenant' if role == 'tenant' else 'Landlord / Agent'
    subject    = f'Please Sign: {_report_name_for(inspection)} — {address}'

    body = f"""
<p style="margin:0 0 20px;font-family:Arial,Helvetica,sans-serif;font-size:16px;color:#1e293b;">
  Dear {signer_name},
</p>
<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;line-height:1.6;">
  A {_report_name_for(inspection).lower()} has been completed for the property below. Please review the
  declaration and add your signature using the button below.
</p>
{_info_table_open()}
{_info_row('Property', address)}
{_info_row('Report Type', type_label)}
{_info_row('Inspection Date', conduct_str)}
{_info_row('Signing As', role_label, last=True)}
{_info_table_close()}
<p style="margin:28px 0 10px;font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#64748b;line-height:1.6;">
  By signing this document you confirm that you have had the opportunity to review the report and
  agree that it accurately represents the condition of the property at the time of inspection.
</p>
<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:8px 0 24px;">
  <tr>
    <td style="border-radius:8px;background-color:#1e3a8a;">
      <a href="{signing_url}"
         style="display:inline-block;padding:14px 32px;font-family:Arial,Helvetica,sans-serif;
                font-size:15px;font-weight:bold;color:#ffffff;text-decoration:none;
                border-radius:8px;">
        ✍️&nbsp; Sign Document
      </a>
    </td>
  </tr>
</table>
<p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;line-height:1.6;">
  This link is valid for 30 days. If you did not expect this email, please contact your letting agent.
  <br>Do not share this link with anyone else.
</p>
"""
    return _send(SMTP_FROM, recipient_email, subject, _wrap(body, subject))


# ── Signing link email ────────────────────────────────────────────────────────

def send_signing_link_email(inspection, role, signer_name, recipient_email, signing_url):
    """
    Send a signing-link email to a tenant or landlord/agent.
    inspection  — Inspection ORM object
    role        — 'tenant' | 'landlord_agent'
    signer_name — display name for the recipient
    signing_url — full tokenised URL to the signing page
    """
    address     = inspection.property.address if inspection.property else '\u2014'
    type_label  = _label_for(inspection)
    conduct_str = _fmt_date(inspection.conduct_date)

    role_label = 'Tenant' if role == 'tenant' else 'Landlord / Agent'
    subject    = f'Please Sign: {_report_name_for(inspection)} \u2014 {address}'

    body = f"""
<p style="margin:0 0 20px;font-family:Arial,Helvetica,sans-serif;font-size:16px;color:#1e293b;">
  Dear {signer_name},
</p>
<p style="margin:0 0 16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#475569;line-height:1.6;">
  A {_report_name_for(inspection).lower()} has been completed for the property below. Please review the
  declaration and add your signature using the button below.
</p>
{_info_table_open()}
{_info_row('Property', address)}
{_info_row('Report Type', type_label)}
{_info_row('Inspection Date', conduct_str)}
{_info_row('Signing As', role_label, last=True)}
{_info_table_close()}
<p style="margin:28px 0 10px;font-family:Arial,Helvetica,sans-serif;font-size:13px;color:#64748b;line-height:1.6;">
  By signing this document you confirm that you have had the opportunity to review the report and
  agree that it accurately represents the condition of the property at the time of inspection.
</p>
<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:8px 0 24px;">
  <tr>
    <td style="border-radius:8px;background-color:#1e3a8a;">
      <a href="{signing_url}"
         style="display:inline-block;padding:14px 32px;font-family:Arial,Helvetica,sans-serif;
                font-size:15px;font-weight:bold;color:#ffffff;text-decoration:none;
                border-radius:8px;">
        \u270d\ufe0f&nbsp; Sign Document
      </a>
    </td>
  </tr>
</table>
</table>
<p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#94a3b8;line-height:1.6;">
  This link is valid for 30 days. If you did not expect this email, please contact your letting agent.
  <br>Do not share this link with anyone else.
</p>
"""
    return _send(SMTP_FROM, recipient_email, subject, _wrap(body, subject))


# ── S