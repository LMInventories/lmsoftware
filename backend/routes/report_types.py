"""Report Types: a company's own names for its jobs (Settings > Company > Report types)."""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from models import Inspection, RateCard, RateCardLine, ReportType, db
from permissions import require_admin_or_manager
from services import report_types as rt

report_types_bp = Blueprint('report_types', __name__)


def _clean(data, existing=None):
    """(values, error). Names are unique ignoring case, because the name is also the fee row."""
    name = str(data.get('name', existing.name if existing else '')).strip()
    base = str(data.get('base_type', existing.base_type if existing else '')).strip()
    if not name:
        return None, 'Give the report type a name.'
    if len(name) > 60:
        return None, 'The name can be at most 60 characters.'
    if base not in rt.BASE_TYPES:
        return None, 'Choose what this report type works like.'
    clash = ReportType.query.filter(db.func.lower(ReportType.name) == name.lower())
    if existing:
        clash = clash.filter(ReportType.id != existing.id)
    if clash.first():
        return None, f'There is already a report type called "{name}".'
    pdf = str(data.get('pdf_title', existing.pdf_title if existing else '') or '').strip()
    inv = str(data.get('invoice_label', existing.invoice_label if existing else '') or '').strip()
    if len(pdf) > 80 or len(inv) > 80:
        return None, 'The PDF title and invoice wording can be at most 80 characters.'
    return {'name': name, 'base_type': base, 'pdf_title': pdf or None, 'invoice_label': inv or None}, None


@report_types_bp.route('', methods=['GET'])
@jwt_required()
def list_types():
    """Everyone signed in can read the list (it fills the job-type pickers)."""
    counts = dict(db.session.query(Inspection.report_type_id, db.func.count(Inspection.id))
                  .filter(Inspection.report_type_id.isnot(None)).group_by(Inspection.report_type_id).all())
    rows = ReportType.query.order_by(ReportType.sort_order, ReportType.name).all()
    return jsonify({'types': [r.to_dict(in_use=counts.get(r.id, 0)) for r in rows],
                    'base_types': [{'value': k, 'label': v} for k, v in rt.BASE_TYPES.items()]})


@report_types_bp.route('', methods=['POST'])
@jwt_required()
@require_admin_or_manager
def create_type():
    values, error = _clean(request.get_json() or {})
    if error:
        return jsonify({'error': error}), 400
    nxt = (db.session.query(db.func.max(ReportType.sort_order)).scalar() or 0) + 1
    row = ReportType(sort_order=nxt, active=True, **values)
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict(in_use=0)), 201


@report_types_bp.route('/<int:type_id>', methods=['PUT'])
@jwt_required()
@require_admin_or_manager
def update_type(type_id):
    row = db.session.get(ReportType, type_id)
    if not row:
        return jsonify({'error': 'Not found'}), 404
    data = request.get_json() or {}
    values, error = _clean(data, row)
    if error:
        return jsonify({'error': error}), 400
    old_name = row.name
    if values['name'] != old_name:                      # the name is the fee row: carry the fees across
        RateCardLine.query.filter_by(job=old_name).update({'job': values['name']})
    for k, v in values.items():
        setattr(row, k, v)
    if 'active' in data:
        row.active = bool(data['active'])
    db.session.commit()
    return jsonify(row.to_dict())


@report_types_bp.route('/<int:type_id>', methods=['DELETE'])
@jwt_required()
@require_admin_or_manager
def delete_type(type_id):
    row = db.session.get(ReportType, type_id)
    if not row:
        return jsonify({'error': 'Not found'}), 404
    if Inspection.query.filter_by(report_type_id=row.id).count():
        return jsonify({'error': 'Inspections already use this report type, so it cannot be deleted. Switch it off instead.'}), 409
    RateCardLine.query.filter_by(job=row.name).delete()
    db.session.delete(row)
    db.session.commit()
    return jsonify({'ok': True})
