"""
routes/billing.py
─────────────────
Admin/manager endpoints for everything the Apps Script used to hard-code:

  GET/PUT /api/billing/settings                payee/bank details, due days, job labels, dry-run
  GET     /api/billing/profiles                every client with its billing profile
  GET/PUT /api/billing/profiles/<client_id>    one client's invoice + pre-inspection settings
  GET/PUT /api/billing/rate-card               the default customer rate card
  POST    /api/billing/import-script-defaults  one-off: fill profiles from the script's old constants
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required

from models import db, Client, ClientBillingProfile, RateCard, RateCardLine
from permissions import require_admin_or_manager
from services import billing, mailer

billing_bp = Blueprint('billing', __name__)

_FORMATS = ('pdf', 'xlsx', 'both')
_ORIENTATIONS = ('portrait', 'landscape')
_SEND_RULES = ('same_day', 'manual') + tuple(f'after_{n}' for n in range(1, 8))

def _sheet_name(client) -> str:
    """The name the sheet and script use for this client (same mapping the Sheets sync writes)."""
    from services.google_sheets import _CLIENT_NAME_MAP
    full = (client.company or client.name or '').strip()
    return _CLIENT_NAME_MAP.get(full.lower(), full)


# ── Settings ─────────────────────────────────────────────────────────────────

@billing_bp.route('/settings', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_settings():
    return jsonify(billing.get_settings())


@billing_bp.route('/settings', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_settings():
    data = request.get_json() or {}
    for key in ('due_days_first', 'due_days_final'):
        if key in data:
            try:
                value = int(data[key])
            except (TypeError, ValueError):
                return jsonify({'error': f'{key} must be a whole number of days'}), 400
            if not 0 <= value <= 365:
                return jsonify({'error': f'{key} must be between 0 and 365'}), 400
            data[key] = value
    if 'invoice_orientation' in data and data['invoice_orientation'] not in _ORIENTATIONS:
        return jsonify({'error': 'invoice_orientation must be portrait or landscape'}), 400
    if 'job_labels' in data and not (isinstance(data['job_labels'], dict)
                                     and all(isinstance(v, str) for v in data['job_labels'].values())):
        return jsonify({'error': 'job_labels must map each job to its invoice wording'}), 400
    if 'invoice_email' in data and data['invoice_email'] and mailer.invalid_addresses(data['invoice_email']):
        return jsonify({'error': 'invoice_email is not a valid address'}), 400
    return jsonify(billing.save_settings(data))


# ── Client profiles ──────────────────────────────────────────────────────────

@billing_bp.route('/profiles', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def list_profiles():
    rows = []
    for client in Client.query.order_by(Client.company, Client.name).all():
        profile = client.billing_profile
        rows.append({
            'client_id':   client.id,
            'client_name': client.company or client.name,
            'sheet_name':  _sheet_name(client),
            'profile':     profile.to_dict() if profile else None,
        })
    return jsonify(rows)


@billing_bp.route('/profiles/<int:client_id>', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_profile(client_id):
    Client.query.get_or_404(client_id)
    return jsonify(billing.get_profile(client_id).to_dict())


def _clean_profile(data: dict):
    """(changes, error) for a profile update: only known fields, each checked."""
    out = {}
    for key in ('invoice_enabled', 'credit_note_enabled', 'save_to_drive', 'pre_inspection_enabled'):
        if key in data:
            out[key] = bool(data[key])

    if 'invoice_start_date' in data:
        raw = data['invoice_start_date']
        if raw in (None, ''):
            out['invoice_start_date'] = None
        else:
            try:
                out['invoice_start_date'] = date.fromisoformat(str(raw)[:10])
            except ValueError:
                return None, 'invoice_start_date must be a date (YYYY-MM-DD)'

    if 'pre_inspection_start_date' in data:
        raw = data['pre_inspection_start_date']
        if raw in (None, ''):
            out['pre_inspection_start_date'] = None
        else:
            try:
                out['pre_inspection_start_date'] = date.fromisoformat(str(raw)[:10])
            except ValueError:
                return None, 'pre_inspection_start_date must be a date (YYYY-MM-DD)'

    if 'invoice_format' in data:
        if data['invoice_format'] not in _FORMATS:
            return None, f'invoice_format must be one of {", ".join(_FORMATS)}'
        out['invoice_format'] = data['invoice_format']
    if 'invoice_orientation' in data:
        if data['invoice_orientation'] not in ('',) + _ORIENTATIONS:
            return None, 'invoice_orientation must be portrait, landscape or blank (use the default)'
        out['invoice_orientation'] = data['invoice_orientation'] or None
    if 'invoice_send_rule' in data:
        if data['invoice_send_rule'] not in _SEND_RULES:
            return None, f'invoice_send_rule must be one of {", ".join(_SEND_RULES)}'
        out['invoice_send_rule'] = data['invoice_send_rule']

    if 'uplift_pct' in data:
        try:
            pct = Decimal(str(data['uplift_pct'] if data['uplift_pct'] != '' else 0))
        except InvalidOperation:
            return None, 'uplift_pct must be a number'
        if not Decimal(0) <= pct <= Decimal(100):
            return None, 'uplift_pct must be between 0 and 100'
        out['uplift_pct'] = pct

    if 'pre_inspection_days' in data:
        try:
            days = int(data['pre_inspection_days'])
        except (TypeError, ValueError):
            return None, 'pre_inspection_days must be a whole number'
        if not 0 <= days <= 30:
            return None, 'pre_inspection_days must be between 0 and 30'
        out['pre_inspection_days'] = days

    for key in ('invoice_recipients', 'pre_inspection_recipients', 'bcc'):
        if key in data:
            bad = mailer.invalid_addresses(data[key])
            if bad:
                return None, f'{key}: not a valid address: {", ".join(bad)}'
            out[key] = ', '.join(mailer.split_addresses(data[key])) or None
    if 'from_override' in data:
        value = (data['from_override'] or '').strip()
        out['from_override'] = value or None

    for key in ('invoice_subject', 'invoice_body', 'pre_inspection_subject',
                'pre_inspection_body', 'drive_folder_name'):
        if key in data:
            out[key] = (data[key] or '').strip() or None

    if 'bill_to' in data:
        bill_to = data['bill_to']
        out['bill_to'] = json.dumps(bill_to) if isinstance(bill_to, dict) and bill_to else None

    if 'special_rates_from' in data:
        raw = data['special_rates_from']
        if raw in (None, ''):
            out['special_rates_from'] = None
        else:
            try:
                out['special_rates_from'] = date.fromisoformat(str(raw)[:10])
            except ValueError:
                return None, 'special_rates_from must be a date (YYYY-MM-DD)'

    if 'rate_card_id' in data:
        card_id = data['rate_card_id']
        if card_id in (None, ''):
            out['rate_card_id'] = None
        elif db.session.get(RateCard, card_id) is None:
            return None, 'rate_card_id does not exist'
        else:
            out['rate_card_id'] = card_id
    return out, None


@billing_bp.route('/profiles/<int:client_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_profile(client_id):
    Client.query.get_or_404(client_id)
    changes, error = _clean_profile(request.get_json() or {})
    if error:
        return jsonify({'error': error}), 400
    profile = billing.get_profile(client_id)
    for key, value in changes.items():
        setattr(profile, key, value)
    if profile.invoice_enabled and not mailer.split_addresses(profile.invoice_recipients):
        db.session.rollback()
        return jsonify({'error': 'Add at least one invoice recipient before turning invoicing on'}), 400
    if profile.invoice_enabled and profile.invoice_start_date is None:
        db.session.rollback()
        return jsonify({'error': 'Set the date invoicing starts. Jobs before it are never invoiced from InspectPro.'}), 400
    if profile.pre_inspection_enabled and not mailer.split_addresses(profile.pre_inspection_recipients):
        db.session.rollback()
        return jsonify({'error': 'Add at least one pre-inspection recipient before turning those emails on'}), 400
    if profile.pre_inspection_enabled and profile.pre_inspection_start_date is None:
        db.session.rollback()
        return jsonify({'error': 'Set the date pre-inspection emails start, so nothing already sent by the old automation goes out twice.'}), 400
    db.session.commit()
    return jsonify(profile.to_dict())


# ── Rate card ────────────────────────────────────────────────────────────────

def _card_dict(card) -> dict:
    return {'id': card.id, 'name': card.name,
            'lines': [{'job': l.job, 'size': l.size, 'fee': float(l.fee)}
                      for l in sorted(card.lines, key=lambda l: (l.job, l.size))]}


@billing_bp.route('/rate-card', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_rate_card():
    billing.seed_defaults()
    return jsonify(_card_dict(billing.default_card()))


@billing_bp.route('/rate-card', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_rate_card():
    """Replace the card's lines with the posted ones: {lines: [{job, size, fee}]}."""
    lines = (request.get_json() or {}).get('lines')
    if not isinstance(lines, list):
        return jsonify({'error': 'lines must be a list'}), 400

    wanted = {}
    for line in lines:
        try:
            job, size, fee = str(line['job']).strip(), str(line['size']).strip(), Decimal(str(line['fee']))
        except (KeyError, InvalidOperation):
            return jsonify({'error': 'each line needs a job, a size and a numeric fee'}), 400
        if not job or not size or fee < 0:
            return jsonify({'error': 'each line needs a job, a size and a fee of 0 or more'}), 400
        wanted[(job, size)] = fee

    billing.seed_defaults()
    card = billing.default_card()
    existing = {(l.job, l.size): l for l in card.lines}
    for key, line in existing.items():
        if key not in wanted:
            db.session.delete(line)
    for (job, size), fee in wanted.items():
        if (job, size) in existing:
            existing[(job, size)].fee = fee
        else:
            db.session.add(RateCardLine(rate_card_id=card.id, job=job, size=size, fee=fee))
    db.session.commit()
    return jsonify(_card_dict(card))


def _special_card(profile):
    """The client's own card, or None. The default card is never treated as a client's."""
    card = db.session.get(RateCard, profile.rate_card_id) if profile.rate_card_id else None
    return None if card is None or card.is_default else card


@billing_bp.route('/rate-card/client/<int:client_id>', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_client_rates(client_id):
    """The client's special rates: only the lines that differ from the standard card."""
    Client.query.get_or_404(client_id)
    profile = billing.get_profile(client_id)
    card = _special_card(profile)
    return jsonify({'client_id': client_id,
                    'lines': _card_dict(card)['lines'] if card else [],
                    'applies_from': profile.special_rates_from.isoformat() if profile.special_rates_from else None})


@billing_bp.route('/rate-card/client/<int:client_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_client_rates(client_id):
    """Replace the client's special rates: {lines: [{job, size, fee}], applies_from: 'YYYY-MM-DD' | ''}.

    Any job and size not listed uses the standard rate. An empty list removes the special rates."""
    client = Client.query.get_or_404(client_id)
    data = request.get_json() or {}
    lines = data.get('lines')
    if not isinstance(lines, list):
        return jsonify({'error': 'lines must be a list'}), 400

    wanted = {}
    for line in lines:
        try:
            job, size, fee = str(line['job']).strip(), str(line['size']).strip(), Decimal(str(line['fee']))
        except (KeyError, InvalidOperation):
            return jsonify({'error': 'each line needs a job, a size and a numeric fee'}), 400
        if not job or not size or not fee.is_finite() or fee < 0:
            return jsonify({'error': 'each line needs a job, a size and a fee of 0 or more'}), 400
        wanted[(job, size)] = fee

    changes, error = _clean_profile({'special_rates_from': data.get('applies_from')})
    if error:
        return jsonify({'error': error.replace('special_rates_from', 'applies_from')}), 400

    profile = billing.get_profile(client_id)
    card = _special_card(profile)
    if not wanted:
        if card is not None:
            profile.rate_card_id = None
            db.session.delete(card)
        profile.special_rates_from = None
    else:
        if card is None:
            card = RateCard(name=f'{client.name} special rates', kind='customer', is_default=False)
            db.session.add(card)
            db.session.flush()
            profile.rate_card_id = card.id
        existing = {(l.job, l.size): l for l in card.lines}
        for key, line in existing.items():
            if key not in wanted:
                db.session.delete(line)
        for (job, size), fee in wanted.items():
            if (job, size) in existing:
                existing[(job, size)].fee = fee
            else:
                db.session.add(RateCardLine(rate_card_id=card.id, job=job, size=size, fee=fee))
        profile.special_rates_from = changes['special_rates_from']
    db.session.commit()
    return get_client_rates(client_id)


# ── One-off import ───────────────────────────────────────────────────────────

@billing_bp.route('/import-script-defaults', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def import_script_defaults():
    """Create billing profiles for clients that have none, from values supplied in the request.

    Body: {"clients": {"<sheet name, e.g. Yellands>": {<profile fields>}}}. The old Apps Script
    constants (recipients, uplifts, formats) are sent in at run time rather than kept in the
    code, so client contact details never live in the repository.

    Never overwrites an existing profile. Fields are checked like a normal profile edit.
    Invoicing and pre-inspection emails are forced OFF: each client is switched on in the app
    on the same day its script trigger is retired, so the two never both send."""
    supplied = (request.get_json() or {}).get('clients')
    if not isinstance(supplied, dict) or not supplied:
        return jsonify({'error': 'send {"clients": {"<name>": {...profile fields...}}}'}), 400

    cleaned = {}
    for name, values in supplied.items():
        values = dict(values or {})
        values['invoice_enabled'] = False
        values['pre_inspection_enabled'] = False
        changes, error = _clean_profile(values)
        if error:
            return jsonify({'error': f'{name}: {error}'}), 400
        cleaned[name] = changes

    billing.seed_defaults()
    created, skipped, unmatched = [], [], list(cleaned)
    for client in Client.query.all():
        name = _sheet_name(client)
        if name not in cleaned:
            continue
        unmatched.remove(name)
        if client.billing_profile is not None:
            skipped.append(name)
            continue
        db.session.add(ClientBillingProfile(client_id=client.id, **cleaned[name]))
        created.append(name)
    db.session.commit()
    return jsonify({'created': created, 'already_had_profile': skipped, 'no_matching_client': unmatched})


# ── Finance ledger (the master sheet's year tabs and Dashboard) ──────────────

_NOT_BILLABLE_TYPES = ('heads_up',)


def _rules():
    from models import ClerkTariffRule
    return ClerkTariffRule.query.all()


def _ledger_query(year=None, client_id=None):
    from models import Inspection, Property
    q = (Inspection.query.join(Property, Inspection.property_id == Property.id)
         .filter(Inspection.pdf_import.is_(False), ~Inspection.inspection_type.in_(_NOT_BILLABLE_TYPES)))
    if client_id:
        q = q.filter(Property.client_id == client_id)
    if year:
        from datetime import datetime
        day = db.func.coalesce(Inspection.conduct_date, Inspection.scheduled_date)
        q = q.filter(day >= datetime(year, 1, 1), day < datetime(year + 1, 1, 1))
    # load the people and places in bulk: a query per job made the Finance page take many seconds
    from sqlalchemy.orm import selectinload
    from models import Client
    q = q.options(selectinload(Inspection.property).selectinload(Property.client).selectinload(Client.billing_profile),
                  selectinload(Inspection.inspector))
    return billing.light(q)


def _ledger_row(insp, bills, invoices, rules=(), default=billing._UNSET) -> dict:
    from services.google_sheets import _job_for
    from services import clerk_pay
    prop = insp.property
    client = prop.client if prop else None
    base_fee, source = billing.fee_for_inspection(insp, bills=bills, default=default)
    bill = bills.get(insp.id)
    extra = billing.additional_fee_of(bill)
    fee = billing.money(base_fee) + extra if base_fee is not None else None     # what is invoiced
    when = insp.conduct_date or insp.scheduled_date
    invoice = invoices.get(insp.id)
    job = _job_for(insp.inspection_type, insp)
    pay = clerk_pay.clerk_pay(rules, insp.inspector, client.id if client else None, job,
                              prop.bedrooms if prop else None, base_fee)      # an extra charge does not change the tariff pay
    clerk_extra = billing.additional_clerk_fee_of(bill)
    if clerk_extra:
        pay = (pay or billing.money(0)) + clerk_extra                           # the clerk's set extra goes on top
    return {
        'inspection_id': insp.id,
        'client':        _sheet_name(client) if client else '',
        'clerk':         (insp.inspector.name.split()[0] if insp.inspector and insp.inspector.name else ''),
        'date':          when.date().isoformat() if when else None,
        'reference':     insp.reference_number or '',
        'address':       prop.address if prop else '',
        'job':           job,
        'size':          billing.size_key(prop.bedrooms if prop else None),
        'fee':           float(fee) if fee is not None else None,
        'additional_fee': float(extra) if extra else None,
        'additional_clerk_fee': float(clerk_extra) if clerk_extra else None,
        'fee_source':    source,
        'clerk_pay':     float(pay) if pay is not None else None,
        'clerk_id':      insp.inspector_id,
        'typing_fee':    float(bill.typing_fee) if bill and bill.typing_fee is not None else None,
        'paid':          bool(insp.invoice_paid),
        'invoice_status': invoice.status if invoice else None,
        'invoice_sent':  bool((bill and bill.invoice_sent) or (invoice and invoice.status == 'sent')),
        'cancelled':     (insp.inspection_type or '') == 'cancellation',
    }


def _history_rows(year=None, client_id=None, rules=()) -> list:
    """Ledger rows for jobs from before InspectPro (imported from the sheet), shaped like _ledger_row's."""
    from datetime import date
    from models import HistoricalJob, User
    from services import clerk_pay
    q = HistoricalJob.query
    if client_id:
        q = q.filter(HistoricalJob.client_id == client_id)
    if year:
        q = q.filter(HistoricalJob.job_date >= date(year, 1, 1), HistoricalJob.job_date < date(year + 1, 1, 1))
    jobs = q.all()
    if not jobs:
        return []
    users = {u.id: u for u in User.query.filter(User.id.in_({j.clerk_id for j in jobs if j.clerk_id})).all()} if any(j.clerk_id for j in jobs) else {}
    card = billing.default_card()
    rows = []
    for h in jobs:
        size = h.size or ''
        job = h.job or ''
        fee, source = h.fee, 'sheet'
        if fee is None:
            fee = billing.lookup_fee(card, job, size)
            source = 'rate_card' if fee is not None else 'none'
        beds = 0 if size.lower() == 'studio' else (int(size) if size.isdigit() else None)
        pay = clerk_pay.clerk_pay(rules, users.get(h.clerk_id), h.client_id, job, beds, fee)
        rows.append({
            'inspection_id': None, 'history_id': h.id, 'source': 'history',
            'client': h.client_name or '', 'clerk': (h.clerk_name or '').split(' ')[0],
            'date': h.job_date.isoformat() if h.job_date else None, 'reference': h.reference or '',
            'address': h.address or '', 'job': job, 'size': size,
            'fee': float(fee) if fee is not None else None, 'fee_source': source,
            'clerk_pay': float(pay) if pay is not None else None, 'clerk_id': h.clerk_id,
            'typing_fee': float(h.typing_fee) if h.typing_fee is not None else None,
            'paid': bool(h.paid), 'invoice_status': None, 'invoice_sent': bool(h.invoice_sent), 'cancelled': job == 'Cancellation',
        })
    return rows


@billing_bp.route('/ledger', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def ledger():
    """Jobs with their money fields. ?year=2026&client_id=3&paid=0|1, newest first."""
    from models import InspectionBilling, Invoice
    try:
        year = int(request.args['year']) if request.args.get('year') else None
        client_id = int(request.args['client_id']) if request.args.get('client_id') else None
    except ValueError:
        return jsonify({'error': 'year and client_id must be numbers'}), 400

    billing.seed_defaults()
    bills = {b.inspection_id: b for b in InspectionBilling.query.all()}
    inspections = [i for i in _ledger_query(year, client_id).all()
                   if not billing.is_backdated(i) and not (bills.get(i.id) and bills[i.id].excluded)]
    invoices = {i.inspection_id: i for i in Invoice.query.all()}
    rules = _rules()
    default = billing.default_card()
    rows = [_ledger_row(i, bills, invoices, rules, default) for i in inspections]
    rows += _history_rows(year, client_id, rules)
    if request.args.get('paid') in ('0', '1'):
        want = request.args['paid'] == '1'
        rows = [r for r in rows if r['paid'] == want]
    rows.sort(key=lambda r: (r['date'] or '', r['inspection_id'] or 0, r.get('history_id') or 0), reverse=True)
    return jsonify(rows)


@billing_bp.route('/summary', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def summary():
    """The sheet Dashboard: earnings per year, jobs per client with monthly average, money still owed."""
    from collections import defaultdict
    from models import InspectionBilling, Invoice
    billing.seed_defaults()
    bills = {b.inspection_id: b for b in InspectionBilling.query.all()}
    inspections = [i for i in _ledger_query().all()
                   if not billing.is_backdated(i) and not (bills.get(i.id) and bills[i.id].excluded)]
    invoices = {i.inspection_id: i for i in Invoice.query.all()}

    years = defaultdict(lambda: {'jobs': 0, 'earnings': 0.0})
    clients = defaultdict(lambda: {'jobs': 0, 'months': set()})
    owed, owed_jobs = 0.0, 0
    per_clerk = {}
    rules = _rules()
    default = billing.default_card()
    all_rows = [_ledger_row(insp, bills, invoices, rules, default) for insp in inspections] + _history_rows(rules=rules)
    today_iso = __import__('datetime').date.today().isoformat()
    for row in all_rows:
        if not row['date'] or row['date'] > today_iso:
            continue                      # undated or still to happen: not earnings yet
        fee = row['fee'] or 0.0
        y = years[row['date'][:4]]
        y['jobs'] += 1
        y['earnings'] += fee
        c = clients[row['client'] or '(none)']
        c['jobs'] += 1
        c['months'].add(row['date'][:7])
        if not row['paid'] and row['date'] <= __import__('datetime').date.today().isoformat():
            owed += fee
            owed_jobs += 1
            who = per_clerk.setdefault(row['clerk_id'], {'clerk': row['clerk'] or '(unassigned)', 'owed': 0.0,
                                                          'office_fee': 0.0, 'jobs': 0, 'no_rate': 0,
                                                          'unassigned': row['clerk_id'] is None})
            who['jobs'] += 1
            if row['clerk_pay'] is None:
                who['no_rate'] += 1
            else:
                who['owed'] += row['clerk_pay']
                who['office_fee'] += fee - row['clerk_pay']

    return jsonify({
        'years': [{'year': y, **v, 'earnings': round(v['earnings'], 2)} for y, v in sorted(years.items())],
        'clients': sorted(({'client': n, 'jobs': v['jobs'],
                            'avg_per_month': round(v['jobs'] / max(len(v['months']), 1), 2)}
                           for n, v in clients.items()), key=lambda r: -r['jobs']),
        'owed': {'amount': round(owed, 2), 'jobs': owed_jobs},
        'clerks': sorted(({**v, 'owed': round(v['owed'], 2), 'office_fee': round(v['office_fee'], 2)}
                          for v in per_clerk.values()), key=lambda v: v['clerk']),
        'office_fees_owed': round(sum(v['office_fee'] for v in per_clerk.values()), 2),
        'total_earnings': round(sum(v['earnings'] for v in years.values()), 2),
    })


@billing_bp.route('/ledger/<int:inspection_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def update_ledger_row(inspection_id):
    """Edit a job's fee, typing fee or paid mark. A fee of null/"" returns it to the rate card."""
    from datetime import datetime, timezone
    from models import Inspection, InspectionBilling
    billing.seed_defaults()
    insp = db.get_or_404(Inspection, inspection_id)
    data = request.get_json() or {}
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).first()
    if bill is None:
        bill = InspectionBilling(inspection_id=insp.id)
        db.session.add(bill)

    def amount(key):
        raw = data[key]
        if raw in (None, ''):
            return None
        try:
            value = Decimal(str(raw))
        except InvalidOperation:
            raise ValueError(f'{key} must be a number')
        if value < 0:
            raise ValueError(f'{key} cannot be negative')
        return billing.money(value)

    try:
        if 'fee' in data:
            typed = amount('fee')          # the grid shows fee + additional fee, so take the extra back out
            extra_now = billing.additional_fee_of(bill)
            bill.fee = max(typed - extra_now, billing.money(0)) if typed is not None else None
            bill.fee_source = 'manual' if bill.fee is not None else 'rate_card'
        if 'typing_fee' in data:
            bill.typing_fee = amount('typing_fee')
    except ValueError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400

    if 'excluded' in data:
        bill.excluded = bool(data['excluded'])
    if 'invoice_sent' in data:
        bill.invoice_sent = bool(data['invoice_sent'])
    if 'paid' in data:
        insp.invoice_paid = bool(data['paid'])
        bill.paid_at = datetime.now(timezone.utc) if insp.invoice_paid else None
    db.session.commit()

    if 'paid' in data:                    # mirror to the sheet while it still exists; never blocks
        try:
            from services.google_sheets import write_invoice_paid
            write_invoice_paid(insp, insp.invoice_paid)
        except Exception as exc:
            print(f'[sheets] paid mirror failed (non-fatal): {exc}')

    from models import Invoice
    return jsonify(_ledger_row(insp, {insp.id: bill}, {i.inspection_id: i for i in Invoice.query.filter_by(inspection_id=insp.id)}, _rules()))


@billing_bp.route('/history/<int:history_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def update_history_row(history_id):
    """Edit an imported (pre-InspectPro) job's fee, typing fee or paid mark. A fee of null/"" uses the rate card."""
    from datetime import datetime, timezone
    from models import HistoricalJob
    billing.seed_defaults()
    job = db.get_or_404(HistoricalJob, history_id)
    data = request.get_json() or {}
    try:
        for key in ('fee', 'typing_fee'):
            if key in data:
                if data[key] in (None, ''):
                    setattr(job, key, None)
                else:
                    value = Decimal(str(data[key]))
                    if value < 0:
                        raise ValueError(f'{key} cannot be negative')
                    setattr(job, key, billing.money(value))
    except (InvalidOperation, ValueError) as exc:
        db.session.rollback()
        return jsonify({'error': str(exc) if isinstance(exc, ValueError) and 'negative' in str(exc) else 'amounts must be numbers'}), 400
    if 'invoice_sent' in data:
        job.invoice_sent = bool(data['invoice_sent'])
    if 'paid' in data:
        job.paid = bool(data['paid'])
        job.paid_at = datetime.now(timezone.utc) if job.paid else None
    db.session.commit()
    return jsonify([r for r in _history_rows(rules=_rules()) if r['history_id'] == job.id][0])


@billing_bp.route('/history/import', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def import_history():
    """Read the master spreadsheet's year tabs and store jobs InspectPro doesn't have as history.

    ?dry=1 reads and reports only. Safe to run again: rows already imported, and jobs InspectPro already
    has, are never duplicated."""
    from services import history_import
    billing.seed_defaults()
    result = history_import.run(dry=request.args.get('dry') == '1')
    return jsonify(result), (502 if result.get('error') else 200)


# ── Clerk tariff ─────────────────────────────────────────────────────────────

_ROLES = ('admin', 'manager', 'clerk', 'typist')


def _clean_rule(data: dict):
    from models import User
    from services import clerk_pay
    out = {}
    for key in ('user_id', 'client_id'):
        if data.get(key) not in (None, ''):
            try:
                out[key] = int(data[key])
            except (TypeError, ValueError):
                return None, f'{key} must be a number'
        else:
            out[key] = None
    if out['user_id'] is not None and db.session.get(User, out['user_id']) is None:
        return None, 'that person does not exist'
    if out['client_id'] is not None and db.session.get(Client, out['client_id']) is None:
        return None, 'that client does not exist'

    role = data.get('role') or None
    if role is not None and role not in _ROLES:
        return None, f'role must be one of {", ".join(_ROLES)}'
    out['role'] = role
    out['job'] = (data.get('job') or '').strip() or None

    for key in ('min_beds', 'max_beds'):
        if data.get(key) in (None, ''):
            out[key] = None
        else:
            try:
                out[key] = int(data[key])
            except (TypeError, ValueError):
                return None, f'{key} must be a whole number'
            if out[key] < 0:
                return None, f'{key} cannot be negative'
    if out['min_beds'] is not None and out['max_beds'] is not None and out['min_beds'] > out['max_beds']:
        return None, 'min_beds cannot be more than max_beds'

    if data.get('method') not in clerk_pay.METHODS:
        return None, f'method must be one of {", ".join(clerk_pay.METHODS)}'
    out['method'] = data['method']
    try:
        amount = Decimal(str(data.get('amount')))
    except InvalidOperation:
        return None, 'amount must be a number'
    if amount < 0 or (out['method'] == 'percent' and amount > 100):
        return None, 'amount must be 0 or more (and at most 100 for a percentage)'
    out['amount'] = billing.money(amount)
    out['note'] = (data.get('note') or '').strip() or None
    return out, None


@billing_bp.route('/tariff', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_tariff():
    from models import ClerkTariffRule, User
    from services import clerk_pay
    people = User.query.filter(User.role.in_(('admin', 'manager', 'clerk')), User.is_ai.is_(False)).order_by(User.name).all()
    return jsonify({
        'rules':   [r.to_dict() for r in ClerkTariffRule.query.order_by(ClerkTariffRule.id).all()],
        'people':  [{'id': u.id, 'name': u.name, 'role': u.role} for u in people],
        'methods': list(clerk_pay.METHODS),
    })


@billing_bp.route('/tariff', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def add_tariff_rule():
    from models import ClerkTariffRule
    fields, error = _clean_rule(request.get_json() or {})
    if error:
        return jsonify({'error': error}), 400
    rule = ClerkTariffRule(**fields)
    db.session.add(rule)
    db.session.commit()
    return jsonify(rule.to_dict()), 201


@billing_bp.route('/tariff/<int:rule_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def update_tariff_rule(rule_id):
    from models import ClerkTariffRule
    rule = db.get_or_404(ClerkTariffRule, rule_id)
    fields, error = _clean_rule(request.get_json() or {})
    if error:
        return jsonify({'error': error}), 400
    for key, value in fields.items():
        setattr(rule, key, value)
    db.session.commit()
    return jsonify(rule.to_dict())


@billing_bp.route('/tariff/<int:rule_id>', methods=['DELETE'])
@jwt_required()
@require_admin_or_manager
def delete_tariff_rule(rule_id):
    from models import ClerkTariffRule
    rule = db.get_or_404(ClerkTariffRule, rule_id)
    db.session.delete(rule)
    db.session.commit()
    return jsonify({'deleted': True})


# ── Invoices ─────────────────────────────────────────────────────────────────

def _invoice_for(inspection_id):
    from models import Invoice
    return Invoice.query.filter_by(inspection_id=inspection_id).first()


def _invoice_dict(invoice) -> dict:
    return {'id': invoice.id, 'inspection_id': invoice.inspection_id, 'number': invoice.number,
            'status': invoice.status, 'total': float(invoice.total),
            'invoice_date': invoice.invoice_date.isoformat(), 'due_date': invoice.due_date.isoformat() if invoice.due_date else None,
            'sent_at': invoice.sent_at.isoformat() if invoice.sent_at else None,
            'saved_to_drive': bool(invoice.drive_file_id)}


@billing_bp.route('/invoices/<int:inspection_id>', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_invoice(inspection_id):
    invoice = _invoice_for(inspection_id)
    return jsonify(_invoice_dict(invoice) if invoice else None)


@billing_bp.route('/invoices/<int:inspection_id>/generate', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def generate_invoice_now(inspection_id):
    """Create (or return) this job's invoice. Works for any client, switched on or not."""
    from models import Inspection
    from services import invoicing
    billing.seed_defaults()
    insp = db.get_or_404(Inspection, inspection_id)
    invoice, warnings, error = invoicing.generate_invoice(insp)
    if error:
        return jsonify({'error': error}), 400
    return jsonify({**_invoice_dict(invoice), 'warnings': warnings})


@billing_bp.route('/invoices/<int:inspection_id>/send', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def send_invoice_now(inspection_id):
    from services import invoicing
    invoice = _invoice_for(inspection_id)
    if invoice is None:
        return jsonify({'error': 'Generate the invoice first.'}), 400
    if invoice.status == 'void':
        return jsonify({'error': 'This invoice is void.'}), 400
    ok, err = invoicing.send_invoice(invoice)
    if not ok:
        return jsonify({'error': err}), 400
    return jsonify(_invoice_dict(invoice))


@billing_bp.route('/invoices/<int:inspection_id>/file', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def download_invoice(inspection_id):
    """?kind=pdf (default) | xlsx | credit. Drawn from the saved invoice, so it always matches what was sent."""
    from flask import Response
    from services import invoicing
    invoice = _invoice_for(inspection_id)
    if invoice is None:
        return jsonify({'error': 'No invoice for this job yet.'}), 404
    kind = request.args.get('kind', 'pdf')
    if kind == 'xlsx':
        data, mime = invoicing.render_xlsx(invoice), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif kind == 'credit':
        data, mime = invoicing.render_credit_note_pdf(invoice), 'application/pdf'
    elif kind == 'pdf':
        data, mime = invoicing.render_pdf(invoice), 'application/pdf'
    else:
        return jsonify({'error': 'kind must be pdf, xlsx or credit'}), 400
    name = invoicing.file_name(kind, invoice).encode('ascii', 'replace').decode().replace('"', '')
    return Response(data, mimetype=mime, headers={'Content-Disposition': f'attachment; filename="{name}"'})


@billing_bp.route('/invoices/<int:inspection_id>/mark', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def mark_invoice(inspection_id):
    """Set an invoice's status by hand: {"status": "sent" | "void"} (e.g. one sent outside the app)."""
    invoice = _invoice_for(inspection_id)
    status = (request.get_json() or {}).get('status')
    if invoice is None or status not in ('sent', 'void'):
        return jsonify({'error': 'Needs an existing invoice and a status of sent or void.'}), 400
    invoice.status = status
    db.session.commit()
    return jsonify(_invoice_dict(invoice))


@billing_bp.route('/invoices/run', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def run_invoices():
    """Run the daily invoice job now. ?dry=1 only lists what it would do and changes nothing."""
    from services import invoicing
    billing.seed_defaults()
    return jsonify(invoicing.run_daily(dry=request.args.get('dry') == '1'))


@billing_bp.route('/pre-inspection/run', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def run_pre_inspection():
    """Run the pre-inspection email job now. ?dry=1 only lists what it would send and changes nothing."""
    from services import pre_inspection
    return jsonify(pre_inspection.run_daily(dry=request.args.get('dry') == '1'))


@billing_bp.route('/email-defaults', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def email_defaults():
    """The standard wording (the old script's) and the placeholders available, for the settings screen."""
    from services import invoicing, pre_inspection
    return jsonify({
        'invoice':        {'subject': invoicing.DEFAULT_SUBJECT, 'body': invoicing.DEFAULT_BODY,
                           'placeholders': ['address', 'reference', 'job', 'date', 'total', 'company', 'client']},
        'pre_inspection': {'subject': pre_inspection.DEFAULT_SUBJECT, 'body': pre_inspection.DEFAULT_BODY,
                           'placeholders': ['address', 'date', 'reference', 'company', 'client']},
    })


@billing_bp.route('/profiles/<int:client_id>/test-email', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def send_test_email(client_id):
    """Send a client's real invoice and/or pre-inspection email, on a made-up job, to the given address only.

    Body: {"to": "you@example.com", "kinds": ["invoice", "pre_inspection"]} (kinds optional, both by default).
    Creates no invoice, never emails the client, ignores dry-run, and is logged as a test."""
    from services import email_test
    client = db.session.get(Client, client_id)
    if client is None:
        return jsonify({'error': 'Client not found'}), 404
    data = request.get_json(silent=True) or {}
    to = data.get('to') or billing.get_settings().get('invoice_email') or ''
    addresses = mailer.split_addresses(to)
    if not addresses:
        return jsonify({'error': 'Enter an address to send the test to.'}), 400
    if len(addresses) > 3:
        return jsonify({'error': 'A test can go to at most 3 addresses.'}), 400
    bad = mailer.invalid_addresses(to)
    if bad:
        return jsonify({'error': f'Not a valid email address: {", ".join(bad)}'}), 400
    kinds = [k for k in (data.get('kinds') or email_test.KINDS) if k in email_test.KINDS]
    if not kinds:
        return jsonify({'error': 'Choose invoice, pre_inspection or both.'}), 400
    billing.seed_defaults()
    return jsonify({'to': addresses, 'results': email_test.send_tests(client, addresses, kinds)})


# ── Additional fee on one job ────────────────────────────────────────────────

def _additional_dict(insp, bill, invoice) -> dict:
    return {'amount': float(billing.additional_fee_of(bill)), 'locked': invoice is not None,
            'invoice_status': invoice.status if invoice else None}


@billing_bp.route('/additional-fee/<int:inspection_id>', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_additional_fee(inspection_id):
    from models import Inspection, InspectionBilling
    insp = db.get_or_404(Inspection, inspection_id)
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).first()
    return jsonify(_additional_dict(insp, bill, _invoice_for(insp.id)))


@billing_bp.route('/additional-fee/<int:inspection_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_additional_fee(inspection_id):
    """Set the extra charged on this job (a blank or 0 clears it). Locked once an invoice has been generated."""
    from models import Inspection, InspectionBilling
    insp = db.get_or_404(Inspection, inspection_id)
    invoice = _invoice_for(insp.id)
    if invoice is not None:
        return jsonify({'error': 'An invoice has already been generated for this job, so the additional fee can no longer be changed.'}), 409
    raw = (request.get_json() or {}).get('amount')
    try:
        value = billing.money(Decimal(str(raw))) if raw not in (None, '') else billing.money(0)
    except InvalidOperation:
        return jsonify({'error': 'The additional fee must be a number.'}), 400
    if value < 0 or value > 100000:
        return jsonify({'error': 'The additional fee must be between £0 and £100,000.'}), 400
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).first()
    if bill is None:
        bill = InspectionBilling(inspection_id=insp.id)
        db.session.add(bill)
    bill.additional_fee = value if value else None
    db.session.commit()
    return jsonify(_additional_dict(insp, bill, None))


# ── Additional clerk fee on one job ──────────────────────────────────────────

@billing_bp.route('/additional-clerk-fee/<int:inspection_id>', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_additional_clerk_fee(inspection_id):
    from models import Inspection, InspectionBilling
    insp = db.get_or_404(Inspection, inspection_id)
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).first()
    return jsonify({'amount': float(billing.additional_clerk_fee_of(bill)), 'locked': False})


@billing_bp.route('/additional-clerk-fee/<int:inspection_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def put_additional_clerk_fee(inspection_id):
    """Set the amount paid to the clerk on top of their normal pay for this job (blank or 0 clears it)."""
    from models import Inspection, InspectionBilling
    insp = db.get_or_404(Inspection, inspection_id)
    raw = (request.get_json() or {}).get('amount')
    try:
        value = billing.money(Decimal(str(raw))) if raw not in (None, '') else billing.money(0)
    except InvalidOperation:
        return jsonify({'error': 'The additional clerk fee must be a number.'}), 400
    if value < 0 or value > 100000:
        return jsonify({'error': 'The additional clerk fee must be between £0 and £100,000.'}), 400
    bill = InspectionBilling.query.filter_by(inspection_id=insp.id).first()
    if bill is None:
        bill = InspectionBilling(inspection_id=insp.id)
        db.session.add(bill)
    bill.additional_clerk_fee = value if value else None
    db.session.commit()
    return jsonify({'amount': float(value), 'locked': False})
