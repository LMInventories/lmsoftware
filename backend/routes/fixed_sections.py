from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from models import db, SystemSetting
import json
from services import profile


def _start(defaults):
    """The starting sections: L&M's set, or none at all on a customer server."""
    return [] if profile.is_customer() else defaults

fixed_sections_bp = Blueprint('fixed_sections', __name__)

VALID_COLUMNS = {
    'name', 'question', 'answer', 'cleanliness', 'description',
    'condition', 'additional_notes', 'location_serial', 'reading'
}

DEFAULT_FIXED_SECTIONS = [
    {
        "name": "Condition Summary",
        "enabled": True,
        "columns": ["name", "condition", "additional_notes"],
        "items": []
    },
    {
        "name": "Cleaning Summary",
        "enabled": True,
        "columns": ["name", "cleanliness", "additional_notes"],
        "items": []
    },
    {
        "name": "Smoke & Carbon Alarms",
        "enabled": True,
        "columns": ["name", "answer", "condition"],
        "items": [
            {"name": "Smoke Alarm — Hallway",    "answer": "Yes", "condition": ""},
            {"name": "Smoke Alarm — Landing",    "answer": "Yes", "condition": ""},
            {"name": "Carbon Monoxide Detector", "answer": "Yes", "condition": ""},
            {"name": "Heat Alarm — Kitchen",     "answer": "Yes", "condition": ""},
        ]
    },
    {
        "name": "Fire Door Safety",
        "enabled": True,
        "columns": ["name", "answer", "condition"],
        "items": [
            {"name": "Front Door — Self Closing", "answer": "Yes", "condition": ""},
            {"name": "Fire Door Signage",         "answer": "Yes", "condition": ""},
        ]
    },
    {
        "name": "Health & Safety",
        "enabled": True,
        "columns": ["name", "answer", "description"],
        "items": [
            {"name": "Electrical Consumer Unit",  "answer": "Yes", "description": ""},
            {"name": "Water Stop Tap Location",   "answer": "Yes", "description": ""},
        ]
    },
    {
        "name": "Keys",
        "enabled": True,
        "columns": ["name", "description"],
        "items": [
            {"name": "Full Sets",            "description": ""},
            {"name": "Access at Check In",   "description": ""},
            {"name": "Access at Check Out",  "description": ""},
        ]
    },
    {
        "name": "Utility Meter Readings",
        "enabled": True,
        "columns": ["name", "location_serial", "reading"],
        "items": [
            {"name": "Gas Meter",      "location_serial": "", "reading": ""},
            {"name": "Electric Meter", "location_serial": "", "reading": ""},
            {"name": "Water Meter",    "location_serial": "", "reading": ""},
            {"name": "Heat Meter",     "location_serial": "", "reading": ""},
        ]
    },
]


def _get_setting():
    s = SystemSetting.query.filter_by(key='fixed_sections').first()
    if not s or not s.value:
        return _start(DEFAULT_FIXED_SECTIONS)
    try:
        return json.loads(s.value)
    except Exception:
        return _start(DEFAULT_FIXED_SECTIONS)


def _save_setting(sections):
    s = SystemSetting.query.filter_by(key='fixed_sections').first()
    if not s:
        s = SystemSetting(key='fixed_sections')
        db.session.add(s)
    s.value = json.dumps(sections)
    db.session.commit()


@fixed_sections_bp.route('', methods=['OPTIONS'])
def preflight():
    return '', 204


@fixed_sections_bp.route('', methods=['GET'])
@jwt_required()
def get_fixed_sections():
    return jsonify(_get_setting())


@fixed_sections_bp.route('', methods=['PUT'])
@jwt_required()
def update_fixed_sections():
    data = request.get_json(force=True)
    if not isinstance(data, list):
        return jsonify({'error': 'Expected a list'}), 400

    cleaned = []
    for s in data:
        name = str(s.get('name', '')).strip()
        if not name:
            continue

        # Sanitise columns — keep only valid keys, at least one
        raw_cols = s.get('columns') or ['name']
        cols = [c for c in raw_cols if c in VALID_COLUMNS] or ['name']

        # Sanitise items — only keep keys that match the section's columns
        items = []
        for item in (s.get('items') or []):
            cleaned_item = {}
            for col in cols:
                cleaned_item[col] = str(item.get(col, ''))
            items.append(cleaned_item)

        cleaned.append({
            'name':    name,
            'enabled': bool(s.get('enabled', True)),
            'columns': cols,
            'items':   items,
        })

    _save_setting(cleaned)
    return jsonify(cleaned)


# ── Midterm Sections ─────────────────────────────────────────────────────────
# Parallel blueprint for midterm inspection fixed sections.
# Stored under SystemSetting key 'midterm_sections'.

midterm_sections_bp = Blueprint('midterm_sections', __name__)

DEFAULT_MIDTERM_SECTIONS = [
    # ── 1. Overview ─────────────────────────────────────────────────────────
    # Yes / No / N/A questions assessed at a glance before entering rooms.
    {
        "name": "Overview",
        "enabled": True,
        "columns": ["name", "answer", "additional_notes"],
        "items": [
            {"name": "Evidence of sub-letting?",                     "answer": "", "additional_notes": ""},
            {"name": "Evidence of pets?",                            "answer": "", "additional_notes": ""},
            {"name": "Evidence of smoking?",                         "answer": "", "additional_notes": ""},
            {"name": "Any tenant feedback or maintenance requests?",  "answer": "", "additional_notes": ""},
        ]
    },
    # ── 2. Keys ─────────────────────────────────────────────────────────────
    {
        "name": "Keys",
        "enabled": True,
        "columns": ["name", "description"],
        "items": [
            {"name": "Access",  "description": ""},
            {"name": "Return",  "description": ""},
        ]
    },
    # ── 3. Smoke & CO Detector Summary ───────────────────────────────────────
    {
        "name": "Smoke & Carbon Monoxide Detector Summary",
        "enabled": True,
        "columns": ["name", "answer", "additional_notes"],
        "items": [
            {"name": "Working smoke alarm present to each floor?", "answer": "", "additional_notes": "One functioning smoke alarm required on each habitable floor."},
            {"name": "Fixed combustion appliance at property?",    "answer": "", "additional_notes": ""},
            {"name": "Is there a working carbon monoxide alarm?",  "answer": "", "additional_notes": "One alarm required in any room with a fixed combustion appliance (boilers, fires, water heaters — excludes gas cookers)."},
        ]
    },
    # ── 4. Utility Meter Readings ─────────────────────────────────────────────
    {
        "name": "Utility Meter Readings",
        "enabled": True,
        "columns": ["name", "location_serial", "reading"],
        "items": [
            {"name": "Gas Meter",      "location_serial": "", "reading": ""},
            {"name": "Electric Meter", "location_serial": "", "reading": ""},
            {"name": "Water Meter",    "location_serial": "", "reading": ""},
        ]
    },
]


def _get_midterm_setting():
    s = SystemSetting.query.filter_by(key='midterm_sections').first()
    if not s or not s.value:
        return _start(DEFAULT_MIDTERM_SECTIONS)
    try:
        return json.loads(s.value)
    except Exception:
        return _start(DEFAULT_MIDTERM_SECTIONS)


def _save_midterm_setting(sections):
    s = SystemSetting.query.filter_by(key='midterm_sections').first()
    if not s:
        s = SystemSetting(key='midterm_sections')
        db.session.add(s)
    s.value = json.dumps(sections)
    db.session.commit()


@midterm_sections_bp.route('', methods=['OPTIONS'])
def midterm_preflight():
    return '', 204


@midterm_sections_bp.route('', methods=['GET'])
@jwt_required()
def get_midterm_sections():
    return jsonify(_get_midterm_setting())


def _sanitise_sections(data):
    """Shared sanitiser for both fixed and midterm section lists."""
    if not isinstance(data, list):
        return None
    cleaned = []
    for s in data:
        name = str(s.get('name', '')).strip()
        if not name:
            continue
        raw_cols = s.get('columns') or ['name']
        cols = [c for c in raw_cols if c in VALID_COLUMNS] or ['name']
        items = []
        for item in (s.get('items') or []):
            cleaned_item = {col: str(item.get(col, '')) for col in cols}
            items.append(cleaned_item)
        cleaned.append({
            'name':    name,
            'enabled': bool(s.get('enabled', True)),
            'columns': cols,
            'items':   items,
        })
    return cleaned


@midterm_sections_bp.route('', methods=['PUT'])
@jwt_required()
def update_midterm_sections():
    data = request.get_json(force=True)
    cleaned = _sanitise_sections(data)
    if cleaned is None:
        return jsonify({'error': 'Expected a list'}), 400
    _save_midterm_setting(cleaned)
    return jsonify(cleaned)


# ── Heads-Up Report Sections ─────────────────────────────────────────────────
# Standalone section set for Heads-Up Reports (inspection_type='heads_up').
# Stored under SystemSetting key 'heads_up_sections'.

heads_up_sections_bp = Blueprint('heads_up_sections', __name__)

DEFAULT_HEADS_UP_SECTIONS = [
    {
        "name": "Property Overview",
        "enabled": True,
        "columns": ["name", "answer", "additional_notes"],
        "items": [
            {"name": "Evidence of damp or mould?",             "answer": "", "additional_notes": ""},
            {"name": "Evidence of pest infestation?",          "answer": "", "additional_notes": ""},
            {"name": "Damage beyond fair wear and tear?",      "answer": "", "additional_notes": ""},
            {"name": "Evidence of unauthorised occupants?",    "answer": "", "additional_notes": ""},
            {"name": "Evidence of smoking inside?",            "answer": "", "additional_notes": ""},
            {"name": "Evidence of pets (if not permitted)?",   "answer": "", "additional_notes": ""},
        ]
    },
    {
        "name": "Safety",
        "enabled": True,
        "columns": ["name", "answer", "additional_notes"],
        "items": [
            {"name": "Smoke alarms present and tested?",           "answer": "", "additional_notes": ""},
            {"name": "Carbon monoxide alarm present (if required)?", "answer": "", "additional_notes": ""},
            {"name": "Obvious fire hazards present?",              "answer": "", "additional_notes": ""},
            {"name": "Emergency exits clear and accessible?",      "answer": "", "additional_notes": ""},
        ]
    },
    {
        "name": "Maintenance",
        "enabled": True,
        "columns": ["name", "answer", "additional_notes"],
        "items": [
            {"name": "Any outstanding maintenance issues?",         "answer": "", "additional_notes": ""},
            {"name": "Windows/doors functioning correctly?",        "answer": "", "additional_notes": ""},
            {"name": "Plumbing issues observed?",                   "answer": "", "additional_notes": ""},
            {"name": "Electrical issues observed?",                 "answer": "", "additional_notes": ""},
        ]
    },
]


def _get_heads_up_setting():
    s = SystemSetting.query.filter_by(key='heads_up_sections').first()
    if not s or not s.value:
        return _start(DEFAULT_HEADS_UP_SECTIONS)
    try:
        return json.loads(s.value)
    except Exception:
        return _start(DEFAULT_HEADS_UP_SECTIONS)


def _save_heads_up_setting(sections):
    s = SystemSetting.query.filter_by(key='heads_up_sections').first()
    if not s:
        s = SystemSetting(key='heads_up_sections')
        db.session.add(s)
    s.value = json.dumps(sections)
    db.session.commit()


@heads_up_sections_bp.route('', methods=['OPTIONS'])
def heads_up_preflight():
    return '', 204


@heads_up_sections_bp.route('', methods=['GET'])
@jwt_required()
def get_heads_up_sections():
    return jsonify(_get_heads_up_setting())


@heads_up_sections_bp.route('', methods=['PUT'])
@jwt_required()
def update_heads_up_sections():
    data = request.get_json(force=True)
    cleaned = _sanitise_sections(data)
    if cleaned is None:
        return jsonify({'error': 'Expected a list'}), 400
    _save_heads_up_setting(cleaned)
    return jsonify(cleaned)
