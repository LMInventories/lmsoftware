"""The Setup Wizard: which essentials a new company has set up yet.

Only meaningful on a company's own server (INSTANCE_PROFILE=customer). On any other server (L&M's own) it is
already complete and never shows. Progress is worked out from the data, so there is nothing to tick by hand,
and once every step is done the wizard marks itself complete for good and disappears.
"""
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from models import Client, Inspection, Property, ReportType, SystemSetting, Template, User, db
from permissions import require_admin_or_manager
from services import billing, profile

setup_wizard_bp = Blueprint('setup_wizard', __name__)

COMPLETE_KEY = 'setup_complete'
PLACEHOLDER_EMAIL_ENDINGS = ('@example.com', '@system.local')


def _setting(key: str) -> str:
    row = SystemSetting.query.filter_by(key=key).first()
    return (row.value or '').strip() if row else ''


def compute_steps() -> list[dict]:
    """The essentials, each with whether it is done. Order is the order a new company should do them in."""
    b = billing.get_settings()
    card = billing.default_card()
    fee_lines = len(card.lines) if card is not None else 0
    real_staff = User.query.filter(User.role.in_(('admin', 'manager', 'clerk', 'typist')), User.is_ai.isnot(True)).all()
    has_real_user = any(u.email and not u.email.lower().endswith(PLACEHOLDER_EMAIL_ENDINGS) for u in real_staff)
    return [
        {'id': 'company',  'title': 'Company details',
         'help': 'Your company name, address and logo. They appear on reports, emails and invoices.',
         'done': bool(_setting('company_name'))},
        {'id': 'billing',  'title': 'Billing details',
         'help': 'Payee name, sort code and account number, so invoices say where to pay you.',
         'done': bool((b.get('payee_name') or '').strip() and (b.get('sort_code') or '').strip() and (b.get('account_number') or '').strip())},
        {'id': 'report_types', 'title': 'Report types',
         'help': 'The jobs you do, in your own words (for example Move-In Inventory or Check Out). Each one also gets its own row in your standard fees.',
         'done': ReportType.query.filter_by(active=True).count() > 0},
        {'id': 'fees',     'title': 'Standard fees',
         'help': 'What you charge for each report type, so invoices can be worked out automatically. Add your report types first.',
         'done': fee_lines > 0},
        {'id': 'template', 'title': 'An inspection template',
         'help': 'The rooms and items a clerk works through. Start with one for your most common job.',
         'done': Template.query.filter(Template.is_transient.isnot(True)).count() > 0},
        {'id': 'team',     'title': 'Your team',
         'help': 'Sign-in accounts for you and your clerks, with real email addresses. The starter accounts use placeholder emails.',
         'done': has_real_user},
        {'id': 'client',   'title': 'A client',
         'help': 'The agent or landlord you do inspections for.',
         'done': Client.query.count() > 0},
        {'id': 'property', 'title': 'A property',
         'help': 'An address belonging to a client.',
         'done': Property.query.count() > 0},
        {'id': 'inspection', 'title': 'An inspection',
         'help': 'Book a first job, to see it through from booking to report.',
         'done': Inspection.query.count() > 0},
    ]


def status() -> dict:
    if not profile.is_customer():
        return {'enabled': False, 'complete': True, 'steps': [], 'done': 0, 'total': 0}
    steps = compute_steps()
    done = sum(1 for s in steps if s['done'])
    complete = _setting(COMPLETE_KEY) == '1'
    if not complete and done == len(steps):
        db.session.add(SystemSetting(key=COMPLETE_KEY, value='1'))
        db.session.commit()
        complete = True
    return {'enabled': not complete, 'complete': complete, 'steps': steps, 'done': done, 'total': len(steps)}


@setup_wizard_bp.route('/status', methods=['GET'])
@jwt_required()
@require_admin_or_manager
def get_status():
    return jsonify(status())
