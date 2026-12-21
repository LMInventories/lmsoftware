"""
services/billing.py
───────────────────
Fees, uplift and invoice dates for InspectPro: the logic the master spreadsheet
(Fee column over the `data` rate table) and the Apps Script (VAT uplifts, due
dates, which clients get invoices) used to hold.

Nothing client-specific is hard-coded here. The tables below are only the
starting values written to the database once (`seed_defaults`); after that the
rate card, the job labels and every client's billing profile are edited in the
web app.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

# Size keys used on rate card lines. A studio and a "0 bed" are the same job.
STUDIO = 'Studio'

# Starting rate table (the sheet's `data` tab): job -> fee by size.
# 1 bed and studio share a fee; sizes with no entry fall back to 0 (needs a quote).
_STARTING_RATES: dict[str, dict[str, float]] = {
    'Inventory & Check In': {'Studio': 120, '0': 120, '1': 120, '2': 130, '3': 150, '4': 170},
    'Update CI':            {'Studio': 110, '0': 110, '1': 110, '2': 120, '3': 140, '4': 160},
    'Check Out':            {'Studio': 110, '0': 110, '1': 110, '2': 120, '3': 140, '4': 160},
    'Damage Report':        {'Studio': 110, '0': 110, '1': 110, '2': 120, '3': 140, '4': 160},
    'Midterm':              {'Studio': 50, '0': 50, '1': 50, '2': 50, '3': 60, '4': 70,
                             '5': 80, '6': 90, '7': 100, '8': 110},
    'Cancellation':         {str(n): 20 for n in range(1, 9)},
}

# Job label shown on the invoice (the script's JOB_MAP). Keys are the labels the app writes.
_STARTING_JOB_LABELS: dict[str, str] = {
    'Inventory & Check In': 'Inventory & Check In',
    'Update CI':            'Inventory & Check In',
    'Check Out':            'Check Out',
    'Midterm':              'Midterm Inspection',
    'Damage Report':        'Damage Report',
    'Cancellation':         'Cancellation',
}

BILLING_SETTINGS_KEY = 'billing_settings'

_DEFAULT_SETTINGS = {
    'payee_name':     '',
    'account_number': '',
    'sort_code':      '',
    'invoice_email':  'info@lminventories.co.uk',
    'invoice_website': 'http://www.lminventories.co.uk',
    'company_name':   '',       # shown on invoices and used to sign emails; blank = "L&M Inventories"
    'due_days_first': 1,        # invoice date = job date + this many days
    'due_days_final': 8,        # due date = job date + this many days
    'default_bcc':    'info@lminventories.co.uk',   # copied on invoice emails unless the client has its own
    'pre_inspection_run_time': '08:00',             # when pre-inspection emails go out (restart to change)
    'invoice_run_time': '18:30',                    # when the daily invoice run happens (restart to change)
    'invoice_orientation': 'portrait',   # page layout of invoice PDFs and spreadsheets: portrait | landscape
    'job_labels':     _STARTING_JOB_LABELS,
    'email_dry_run':  False,    # replaces the sheet's TEST MODE cell
}

from services import profile as _profile
if _profile.is_customer():      # another company's server: none of L&M's addresses
    _DEFAULT_SETTINGS.update({'invoice_email': '', 'invoice_website': '', 'default_bcc': ''})


# ── Settings ─────────────────────────────────────────────────────────────────

def get_settings() -> dict:
    """Global billing settings: stored values over the defaults."""
    from models import SystemSetting
    row = SystemSetting.query.filter_by(key=BILLING_SETTINGS_KEY).first()
    stored = {}
    if row and row.value:
        try:
            stored = json.loads(row.value)
        except ValueError:
            stored = {}
    merged = dict(_DEFAULT_SETTINGS)
    merged.update({k: v for k, v in stored.items() if k in _DEFAULT_SETTINGS})
    return merged


def save_settings(changes: dict) -> dict:
    from models import db, SystemSetting
    current = get_settings()
    current.update({k: v for k, v in (changes or {}).items() if k in _DEFAULT_SETTINGS})
    row = SystemSetting.query.filter_by(key=BILLING_SETTINGS_KEY).first()
    if row is None:
        row = SystemSetting(key=BILLING_SETTINGS_KEY)
        db.session.add(row)
    row.value = json.dumps(current)
    db.session.commit()
    return current


# ── Queries ──────────────────────────────────────────────────────────────────

def light(query):
    """Stop an Inspection query from loading the big text columns (the report JSON and notes).

    Production's inspections table is ~700 MB, nearly all of it report_data. Finance, invoicing and the
    pre-inspection job read a handful of small fields per job, so pulling whole rows made every Finance
    page load transfer hundreds of MB and time out."""
    from sqlalchemy.orm import defer
    from models import Inspection
    return query.options(defer(Inspection.report_data), defer(Inspection.notes), defer(Inspection.internal_notes))


# ── Money ────────────────────────────────────────────────────────────────────

def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def with_uplift(net, uplift_pct) -> Decimal:
    """The invoiced amount: the fee plus the client's uplift (10 = +10%)."""
    return money(Decimal(str(net or 0)) * (Decimal(100) + Decimal(str(uplift_pct or 0))) / Decimal(100))


def size_key(bedrooms: Optional[int]) -> str:
    """Rate card size for a property: no bedrooms recorded counts as a studio."""
    if bedrooms is None or bedrooms == 0:
        return STUDIO
    return str(int(bedrooms))


def invoice_dates(job_date: date, settings: Optional[dict] = None) -> tuple[date, date]:
    """(first due date, final due date) counted from the job date, as the sheet invoices did."""
    s = settings or _DEFAULT_SETTINGS
    return (job_date + timedelta(days=int(s['due_days_first'])),
            job_date + timedelta(days=int(s['due_days_final'])))


def job_label(app_job: str, settings: Optional[dict] = None) -> str:
    """The wording on the invoice for a job (the script's JOB_MAP)."""
    from services import report_types
    custom = report_types.by_job(app_job)
    if custom is not None:
        return report_types.invoice_wording(custom)
    labels = (settings or _DEFAULT_SETTINGS)['job_labels']
    return labels.get(app_job, app_job)


# ── Rate cards ───────────────────────────────────────────────────────────────

def default_card():
    from models import RateCard
    return RateCard.query.filter_by(is_default=True, kind='customer').first()


def lookup_fee(card, job: str, size: str) -> Optional[Decimal]:
    """The card's fee for a job and size, or None when the card has no such line.

    A studio falls back to the "0" line and the other way round, as the two meant the same row."""
    if card is None:
        return None
    wanted = {size}
    if size in (STUDIO, '0'):
        wanted = {STUDIO, '0'}
    for line in card.lines:
        if line.job == job and line.size in wanted:
            return money(line.fee)
    return None


BACKDATE_DAYS = 45


def is_backdated(inspection) -> bool:
    """True for a digitised old record: conducted long before it was created in InspectPro (or flagged as a PDF import).

    These are reference copies of past reports, not jobs we bill, so Finance, invoicing and pre-inspection ignore them."""
    if getattr(inspection, 'pdf_import', False):
        return True
    done = inspection.conduct_date
    made = inspection.created_at
    return bool(done and made and done < made - timedelta(days=BACKDATE_DAYS))


_UNSET = object()


def additional_fee_of(bill) -> Decimal:
    """The extra charged on a job (0 when none). Added to the job's fee before the client's uplift."""
    return money(getattr(bill, 'additional_fee', None))


def additional_clerk_fee_of(bill) -> Decimal:
    """The set amount paid to the clerk on top of their normal pay for this job (0 when none)."""
    return money(getattr(bill, 'additional_clerk_fee', None))


def invoiced_fee(inspection, *, bills=None, default=_UNSET) -> tuple[Optional[Decimal], str, Decimal]:
    """(fee + additional fee, source, additional fee). The first is None when the job has no rate.

    The invoice, Finance and the earnings figures use this. Clerk pay keeps using the plain fee."""
    from models import InspectionBilling
    fee, source = fee_for_inspection(inspection, bills=bills, default=default)
    bill = (bills.get(inspection.id) if bills is not None
            else InspectionBilling.query.filter_by(inspection_id=inspection.id).first())
    extra = additional_fee_of(bill)
    return (money(fee) + extra if fee is not None else None), source, extra


def fee_for_inspection(inspection, *, bills=None, default=_UNSET) -> tuple[Optional[Decimal], str]:
    """(fee, source) for a job: a typed-in fee wins, otherwise the client's card, otherwise the default.

    source is 'manual', 'rate_card' or 'none' (no rate found, so a person must set the fee).
    Callers working through many jobs pass `bills` ({inspection_id: InspectionBilling}) and `default` (the
    default card) so each job costs no extra database queries."""
    from models import InspectionBilling, RateCard, db
    from services.google_sheets import _job_for

    stored = (bills.get(inspection.id) if bills is not None
              else InspectionBilling.query.filter_by(inspection_id=inspection.id).first())
    if stored and stored.fee_source == 'manual' and stored.fee is not None:
        return money(stored.fee), 'manual'

    prop = inspection.property
    client = prop.client if prop else None
    profile = client.billing_profile if client else None
    card = db.session.get(RateCard, profile.rate_card_id) if profile and profile.rate_card_id else None
    if card is not None and profile.special_rates_from:
        when = inspection.conduct_date or inspection.scheduled_date
        when = when.date() if hasattr(when, 'hour') else when
        if when is None or when < profile.special_rates_from:
            card = None          # a job before the special rates began keeps the standard fee

    job = _job_for(inspection.inspection_type, inspection)
    size = size_key(prop.bedrooms if prop else None)
    fee = lookup_fee(card, job, size)
    if fee is None:
        fee = lookup_fee(default_card() if default is _UNSET else default, job, size)
    return (fee, 'rate_card') if fee is not None else (None, 'none')


# ── Seeding ──────────────────────────────────────────────────────────────────

def seed_defaults() -> dict:
    """Create the default customer rate card (once) and the billing settings row.

    Safe to run again: it never overwrites anything that already exists."""
    from models import db, RateCard, RateCardLine, SystemSetting
    created = {'rate_card': False, 'settings': False}

    if default_card() is None:
        card = RateCard(name='Standard rates', kind='customer', is_default=True)
        db.session.add(card)
        db.session.flush()
        for job, sizes in ({} if _profile.is_customer() else _STARTING_RATES).items():
            for size, fee in sizes.items():
                db.session.add(RateCardLine(rate_card_id=card.id, job=job, size=size, fee=fee))
        created['rate_card'] = True

    if SystemSetting.query.filter_by(key=BILLING_SETTINGS_KEY).first() is None:
        db.session.add(SystemSetting(key=BILLING_SETTINGS_KEY, value=json.dumps(_DEFAULT_SETTINGS)))
        created['settings'] = True

    db.session.commit()
    return created


def get_profile(client_id: int):
    """The client's billing profile, created with safe defaults (invoicing off, Drive save on) if missing."""
    from models import db, ClientBillingProfile
    profile = ClientBillingProfile.query.filter_by(client_id=client_id).first()
    if profile is None:
        profile = ClientBillingProfile(client_id=client_id)
        db.session.add(profile)
        db.session.commit()
    return profile
