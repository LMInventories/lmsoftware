"""
services/mailer.py
──────────────────
The one place client email leaves InspectPro.

    send_mail(kind='invoice', to='a@x.com, b@x.com', subject=..., html=...,
              attachments=[('Invoice.pdf', b'...')], inspection_id=12)

Every send is written to `email_log` (replacing the spreadsheet's "sent" flag
columns), honours the global dry-run setting (replacing the sheet's TEST MODE),
and goes through a provider chosen in settings. Resend is the only provider
today; Gmail or Microsoft can be added as another class in PROVIDERS without
touching any caller.
"""
from __future__ import annotations

import base64
import os
import re
from typing import Optional

_ADDRESS = re.compile(r'^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$')


def split_addresses(value) -> list[str]:
    """Addresses from a string or list: split on commas, semicolons and whitespace, drop blanks and duplicates."""
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    found, seen = [], set()
    for item in items:
        for part in re.split(r'[,;\s]+', str(item)):
            part = part.strip()
            if part and part.lower() not in seen:
                seen.add(part.lower())
                found.append(part)
    return found


def invalid_addresses(value) -> list[str]:
    return [a for a in split_addresses(value) if not _ADDRESS.match(a)]


def fill_template(template: str, values: dict) -> str:
    """HTML for an email body: the text is escaped, {placeholders} are replaced with escaped values
    (unknown ones are left as typed), **text** becomes bold and line breaks become <br>."""
    import html
    out = html.escape(template)
    for key, value in values.items():
        out = out.replace('{' + key + '}', html.escape(str(value)))
    out = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', out)          # **bold**
    return out.replace('\n', '<br>')


# ── Providers ────────────────────────────────────────────────────────────────

class ResendProvider:
    name = 'resend'

    def send(self, from_addr, to, subject, html, attachments, bcc=None, reply_to=None, inline_images=None):
        """Returns (ok, provider_message_id, error)."""
        import resend
        api_key = os.environ.get('RESEND_API_KEY', '')
        if not api_key:
            return False, None, 'RESEND_API_KEY not configured'
        resend.api_key = api_key

        params = {'from': from_addr, 'to': to, 'subject': subject, 'html': html}
        if reply_to:
            params['reply_to'] = reply_to
        if bcc:
            params['bcc'] = bcc
        if attachments:
            params['attachments'] = [
                {'filename': name, 'content': base64.b64encode(data).decode('utf-8')}
                for name, data in attachments
            ]
        if inline_images:                     # shown inside the email body via <img src="cid:...">
            params.setdefault('attachments', []).extend(
                {'filename': name, 'content': base64.b64encode(data).decode('utf-8'), 'content_id': cid}
                for cid, data, name in inline_images)
        try:
            result = resend.Emails.send(params)
            return True, (result or {}).get('id'), None
        except Exception as exc:
            return False, None, str(exc)


PROVIDERS = {'resend': ResendProvider}


def _provider(name: Optional[str]):
    return PROVIDERS.get(name or 'resend', ResendProvider)()


# ── Public entry point ───────────────────────────────────────────────────────

def default_sender() -> str:
    """The "from" used when a client has no override: the company name on info@ (configurable by env)."""
    name = os.environ.get('SMTP_FROM_NAME', 'L&M Inventories')
    addr = os.environ.get('SMTP_FROM_INFO', 'info@lminventories.co.uk')
    return f'{name} <{addr}>' if name else addr


def send_mail(kind: str, to, subject: str, html: str, attachments=None, *,
              from_addr: Optional[str] = None, bcc=None, reply_to: Optional[str] = None,
              inspection_id: Optional[int] = None, invoice_id: Optional[int] = None,
              dry_run: Optional[bool] = None, provider: Optional[str] = None,
              inline_images=None) -> tuple[bool, Optional[str]]:
    """Send (or, in dry-run, only log) one email. Returns (ok, error). Never raises.

    A dry run is recorded with status 'dry_run' and counts as success, so the
    caller's "done" bookkeeping can be rehearsed without anything leaving."""
    from models import db, EmailLog
    from services import billing

    recipients = split_addresses(to)
    bad = [a for a in recipients if not _ADDRESS.match(a)]
    sender = from_addr or default_sender()
    log = EmailLog(kind=kind, inspection_id=inspection_id, invoice_id=invoice_id,
                   to_addrs=', '.join(recipients), from_addr=sender, subject=subject)

    try:
        if not recipients:
            ok, pid, err = False, None, 'No recipients'
        elif bad:
            ok, pid, err = False, None, f'Invalid address: {", ".join(bad)}'
        else:
            if dry_run is None:
                dry_run = bool(billing.get_settings().get('email_dry_run'))
            if dry_run:
                log.provider, log.status = 'dry_run', 'dry_run'
                db.session.add(log)
                db.session.commit()
                return True, None
            impl = _provider(provider)
            log.provider = impl.name
            ok, pid, err = impl.send(sender, recipients, subject, html, attachments or [],
                                     bcc=split_addresses(bcc) or None, reply_to=reply_to,
                                     inline_images=inline_images or None)
        log.provider_id = pid
        log.status = 'sent' if ok else 'failed'
        log.error = err
        db.session.add(log)
        db.session.commit()
        return ok, err
    except Exception as exc:                      # logging must not hide the real outcome
        db.session.rollback()
        return False, str(exc)
