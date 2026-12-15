"""Bring the master spreadsheet's job history into InspectPro as financial records.

The sheet has every job since 2025, but InspectPro has only existed since May 2026. Each sheet row is one of:
  * an InspectPro job (its App ID in column K, or the same address + job + date): nothing is duplicated,
    but the sheet's fee, typing fee and paid mark are brought across so the two agree;
  * history (no inspection behind it): stored as a HistoricalJob so it counts in Finance;
  * already imported: skipped, so the import can be run again safely.

Read-only against the sheet. run(dry=True) writes nothing and only reports.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from services import billing

_EPOCH = date(1899, 12, 30)           # Google Sheets serial dates count days from here

# The wording the sheet has used for a job over time (the script's JOB_MAP, plus the app's own names)
_JOBS = {
    'inventory & check in': 'Inventory & Check In', 'inventory ci': 'Inventory & Check In', 'inventory/check in': 'Inventory & Check In',
    'inventory': 'Inventory & Check In', 'check in': 'Inventory & Check In', 'ci': 'Inventory & Check In',
    'update ci': 'Update CI', 'update inventory': 'Update CI', 'update inventory/check in': 'Update CI',
    'check out': 'Check Out', 'co': 'Check Out', 'co pdf': 'Check Out', 'check out pdf': 'Check Out',
    'midterm': 'Midterm', 'midterm inspection': 'Midterm',
    'cancellation': 'Cancellation', 'damage report': 'Damage Report',
}


def normalise_job(text) -> str:
    raw = str(text or '').strip()
    return _JOBS.get(raw.lower(), raw)


def _date(value) -> Optional[date]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _EPOCH + timedelta(days=int(value))
    text = str(value or '').strip()
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d/%m/%y', '%d-%m-%Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _money(value) -> Optional[Decimal]:
    if isinstance(value, bool) or value in (None, ''):
        return None
    try:
        return billing.money(Decimal(str(value).replace('£', '').replace(',', '').strip()))
    except (InvalidOperation, ValueError):
        return None           # "#N/A" and other formula errors


def _paid(value) -> bool:
    return value is True or str(value or '').strip().upper() in ('TRUE', 'YES', 'Y', '1', 'PAID')


def _emailed(value) -> bool:
    """The sheet's "Invoice Email Sent" column: the script writes that text when the email goes out, blank otherwise.

    (Column Z, "Invoice Generated?", only means the invoice file exists, so it is not read.)"""
    text = str(value if value is not None else '').strip().lower()
    return bool(text) and text not in ('false', 'no', 'n', '0')


def _size(value) -> str:
    text = str(value if value is not None else '').strip()
    if text.endswith('.0'):
        text = text[:-2]
    return 'Studio' if text.lower() == 'studio' else text


def read_sheet() -> tuple[Optional[list], Optional[str]]:
    """[{tab, row, client, clerk, date, reference, address, job, size, fee, typing, paid, app_id}], or (None, error)."""
    from services import google_sheets as gs
    from routes.google import get_valid_access_token
    sheet_id = gs._get_sheet_id()
    if not sheet_id:
        return None, 'The master sheet is not set up (Settings > Integrations).'
    token = get_valid_access_token()
    if not token:
        return None, 'Google is not connected, so the sheet cannot be read.'
    try:
        tabs = gs._year_tabs(sheet_id, token) or [{'title': None}]
        rows = []
        for tab in tabs:
            a1 = gs._a1(tab if tab['title'] else None, 'A2:Z')
            url = (f'{gs._SHEETS_BASE}/{sheet_id}/values/{urllib.parse.quote(a1, safe=":")}'
                   '?valueRenderOption=UNFORMATTED_VALUE&dateTimeRenderOption=SERIAL_NUMBER')
            values = gs._call(token, 'GET', url, timeout=60).get('values', [])
            for number, v in enumerate(values, start=2):
                cell = lambda i: v[i] if len(v) > i else ''
                when = _date(cell(2))
                if when is None or not (str(cell(0)).strip() or str(cell(3)).strip()):
                    continue                                  # blank, header repeat or template row
                try:
                    app_id = int(cell(10)) if str(cell(10)).strip() else None
                except ValueError:
                    app_id = None
                rows.append({'tab': tab['title'] or '', 'row': number, 'client': str(cell(0)).strip(), 'clerk': str(cell(1)).strip(),
                             'date': when, 'reference': str(cell(3)).strip(), 'address': str(cell(4)).strip(),
                             'job_text': str(cell(5)).strip(), 'job': normalise_job(cell(5)), 'size': _size(cell(6)),
                             'fee': _money(cell(7)), 'typing': _money(cell(8)), 'paid': _paid(cell(9)), 'app_id': app_id,
                             'invoiced': _emailed(cell(23))})
        return rows, None
    except urllib.error.HTTPError as exc:
        return None, f'Sheets GET {exc.code}: {exc.read().decode("utf-8", errors="replace")[:300]}'
    except Exception as exc:
        return None, str(exc)


def _norm_ref(text) -> str:
    return re.sub(r'\s+', '', str(text or '')).lower()


def _same_place(a: str, b: str) -> bool:
    """Two normalised addresses are the same place when one is the other plus a town or postcode, or has extra words in it."""
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 8 and (long_ == short or long_.startswith(short + ' ')):
        return True
    # one address is the other with a word or two added or left out (e.g. ", London"): every word of the shorter is in the longer
    words = short.split()
    return len(words) >= 4 and set(words) <= set(long_.split())


def _norm_address(text) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(text or '').lower()).strip()


def plan(rows: list) -> dict:
    """Sort sheet rows into app jobs / new history / already imported, writing nothing."""
    from models import Client, HistoricalJob, Inspection, Property, User
    from routes.billing import _sheet_name
    from services.google_sheets import _job_for

    from sqlalchemy.orm import selectinload
    from sqlalchemy.orm import selectinload
    inspections = [i for i in billing.light(Inspection.query.join(Property, Inspection.property_id == Property.id)
                                            .options(selectinload(Inspection.property).selectinload(Property.client))
                                            .filter(Inspection.inspection_type != 'heads_up')).all()
                   if not billing.is_backdated(i)]
    by_id = {i.id: i for i in inspections}
    by_ref_date, by_addr, by_ref = {}, {}, {}
    for i in inspections:
        when = i.conduct_date or i.scheduled_date
        day = when.date() if when else None
        ref = _norm_ref(i.reference_number)
        if ref:
            by_ref_date.setdefault((ref, day), []).append(i)
            by_ref.setdefault(ref, []).append(i)
        by_addr.setdefault((_norm_address(i.property.address if i.property else ''), _job_for(i.inspection_type, i), day), []).append(i)
    used = set()

    def find(r):
        """The InspectPro job this sheet row is, or None. Each job is claimed by one row only."""
        insp = by_id.get(r['app_id']) if r['app_id'] else None
        if insp is not None and insp.id not in used:
            return insp
        ref = _norm_ref(r['reference'])
        pools = [by_ref_date.get((ref, r['date']), []) if ref else [],
                 by_addr.get((_norm_address(r['address']), r['job'], r['date']), []),
                 [i for i in by_ref.get(ref, []) if abs(((i.conduct_date or i.scheduled_date).date() - r['date']).days) <= 7] if ref else [],
                 # same place on the same day under a different reference (the sheet and the app disagree on the ref)
                 [i for (a, _j, d), group in by_addr.items() if d == r['date'] and _same_place(a, _norm_address(r['address'])) for i in group]]
        for pool in pools:
            free = [i for i in pool if i.id not in used]
            if len(free) == 1 or (free and r['job'] and any(_job_for(i.inspection_type, i) == r['job'] for i in free)):
                return next((i for i in free if _job_for(i.inspection_type, i) == r['job']), free[0])
        return None

    clients = {}
    for c in Client.query.all():
        for name in (_sheet_name(c), c.company, c.name):
            if name and name.strip().lower() not in clients:
                clients[name.strip().lower()] = c
    people = {}
    for u in User.query.filter(User.role.in_(('admin', 'manager', 'clerk')), User.is_ai.is_(False)).all():
        people.setdefault((u.name or '').split(' ')[0].lower(), []).append(u)

    existing = {k for (k,) in HistoricalJob.query.with_entities(HistoricalJob.source_key).all()}
    current_keys = set()
    out = {'app': [], 'new': [], 'stale': set(), 'existing': 0, 'existing_sent': {}, 'unmatched_clients': {}, 'unmatched_clerks': {}, 'jobs_seen': {}}
    seen_keys = {}
    rows = sorted(rows, key=lambda r: r['app_id'] is None)      # rows that name their job claim it first
    for r in rows:
        out['jobs_seen'][r['job_text'] or '(blank)'] = out['jobs_seen'].get(r['job_text'] or '(blank)', 0) + 1
        insp = find(r)
        base = '|'.join([r['tab'], r['reference'], r['date'].isoformat(), r['job'], _norm_address(r['address'])]).lower()[:380]
        current_keys.add(base)
        if insp is not None:
            used.add(insp.id)
            out['app'].append((r, insp))
            out['stale'].add(base)          # an earlier import stored this row as history: it is a real job, so remove that copy
            continue
        seen_keys[base] = seen_keys.get(base, 0) + 1
        key = base if seen_keys[base] == 1 else f'{base}|{seen_keys[base]}'
        if key in existing:
            out['existing'] += 1
            out['existing_sent'][key] = r['invoiced']
            continue
        client = clients.get(r['client'].lower())
        if client is None and r['client']:
            out['unmatched_clients'][r['client']] = out['unmatched_clients'].get(r['client'], 0) + 1
        match = people.get(r['clerk'].split(' ')[0].lower(), []) if r['clerk'] else []
        clerk = match[0] if len(match) == 1 else None
        if r['clerk'] and clerk is None:
            out['unmatched_clerks'][r['clerk']] = out['unmatched_clerks'].get(r['clerk'], 0) + 1
        out['new'].append((key, r, client, clerk))
    # A history copy whose sheet row was edited (e.g. its reference changed) no longer matches by key, but if the
    # same place on the same day is now a real InspectPro job, the copy is a duplicate: drop it.
    claimed = [((i.conduct_date or i.scheduled_date).date(), _norm_address(i.property.address if i.property else ''))
               for _r, i in out['app'] if (i.conduct_date or i.scheduled_date)]
    for h in HistoricalJob.query.all():
        if h.source_key in current_keys or h.source_key in out['stale']:
            continue
        if any(h.job_date == day and _same_place(_norm_address(h.address), addr) for day, addr in claimed):
            out['stale'].add(h.source_key)
    return out


def run(dry: bool = True) -> dict:
    from models import HistoricalJob, InspectionBilling, db
    rows, error = read_sheet()
    if error:
        return {'error': error}
    p = plan(rows)
    years = {}
    for _k, r, _c, _u in p['new']:
        y = years.setdefault(str(r['date'].year), {'jobs': 0, 'fees': 0.0})
        y['jobs'] += 1
        y['fees'] += float(r['fee'] or 0)
    stale = HistoricalJob.query.filter(HistoricalJob.source_key.in_(p['stale'])).all() if p['stale'] else []
    result = {'dry_run': dry, 'duplicates_removed': len(stale), 'sheet_rows': len(rows), 'matched_inspectpro_jobs': len(p['app']),
              'new_history_jobs': len(p['new']), 'already_imported': p['existing'], 'new_by_year': years,
              'unmatched_clients': p['unmatched_clients'], 'unmatched_clerks': p['unmatched_clerks'],
              'jobs_seen': p['jobs_seen'], 'reconciled': {'fee': 0, 'typing_fee': 0, 'paid': 0, 'invoice_sent': 0}}

    # For jobs InspectPro already has: bring the sheet's money fields across, never overwriting what the app holds.
    from models import Invoice
    app_sent_ids = {i for (i,) in Invoice.query.filter_by(status='sent').with_entities(Invoice.inspection_id).all()}
    bills = {b.inspection_id: b for b in InspectionBilling.query.all()}
    default = billing.default_card()
    for r, insp in p['app']:
        bill = bills.get(insp.id)
        wants_typing = r['typing'] is not None and (bill is None or bill.typing_fee is None)
        wants_paid = r['paid'] and not insp.invoice_paid
        app_sent = insp.id in app_sent_ids                       # InspectPro itself emailed it: never unmark that
        wants_sent = (not app_sent) and bool(r['invoiced']) != bool(bill and bill.invoice_sent)
        wants_fee = False
        if r['fee'] is not None and (bill is None or bill.fee_source != 'manual'):
            card_fee, _src = billing.fee_for_inspection(insp, bills=bills, default=default)
            wants_fee = card_fee is None or abs(Decimal(card_fee) - r['fee']) > Decimal('0.005')
        if not (wants_typing or wants_paid or wants_fee or wants_sent):
            continue
        result['reconciled']['typing_fee'] += wants_typing
        result['reconciled']['paid'] += wants_paid
        result['reconciled']['fee'] += wants_fee
        result['reconciled']['invoice_sent'] += wants_sent
        if dry:
            continue
        if bill is None:
            bill = bills[insp.id] = InspectionBilling(inspection_id=insp.id)
            db.session.add(bill)
        if wants_sent:
            bill.invoice_sent = bool(r['invoiced'])
        if wants_typing:
            bill.typing_fee = r['typing']
        if wants_fee:
            bill.fee, bill.fee_source = r['fee'], 'manual'
        if wants_paid:
            insp.invoice_paid = True
            bill.paid_at = datetime.now(timezone.utc)

    history_fixed = [h for h in HistoricalJob.query.filter(HistoricalJob.source_key.in_(list(p['existing_sent']))).all()
                     if bool(h.invoice_sent) != bool(p['existing_sent'][h.source_key])] if p['existing_sent'] else []
    result['history_invoice_sent_corrected'] = len(history_fixed)
    if not dry:
        for h in history_fixed:
            h.invoice_sent = bool(p['existing_sent'][h.source_key])
        for h in stale:
            db.session.delete(h)
        for key, r, client, clerk in p['new']:
            db.session.add(HistoricalJob(
                source_key=key, source_tab=r['tab'], source_row=r['row'], client_id=client.id if client else None,
                client_name=r['client'], clerk_id=clerk.id if clerk else None, clerk_name=r['clerk'], job_date=r['date'],
                reference=r['reference'], address=r['address'], job=r['job'], job_text=r['job_text'], size=r['size'],
                fee=r['fee'], typing_fee=r['typing'], paid=r['paid'], invoice_sent=r['invoiced'],
                paid_at=datetime.now(timezone.utc) if r['paid'] else None))
        db.session.commit()
    return result
