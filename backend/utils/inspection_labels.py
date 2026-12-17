"""Human-readable inspection type names for emails, PDFs and signing pages.

One place so a type can never leak through as a raw value like "heads_up".
"""

_LABELS = {
    'inventory':     'Inventory',
    'check_in':      'Check In',
    'check_out':     'Check Out',
    'interim':       'Interim Inspection',
    'midterm':       'Midterm Inspection',
    'mid_term':      'Mid-Term Visit',
    'damage_report': 'Damage Report',
    'heads_up':      'Heads Up Report',
    'snagging':      'Snagging',
    'hhsrs':         'HHSRS',
}


def type_label(t):
    """Title for an inspection type, e.g. 'heads_up' -> 'Heads Up Report'."""
    key = (t or '').strip().lower().replace(' ', '_').replace('-', '_')
    if not key:
        return 'Inspection'
    return _LABELS.get(key) or key.replace('_', ' ').title()


def report_name(t):
    """Label that reads as a document name: 'Check In Report', 'Damage Report'
    (never 'Damage Report Report')."""
    label = type_label(t)
    return label if label.endswith('Report') else f'{label} Report'


def _custom(inspection):
    """The company's own report type for this inspection, or None."""
    if getattr(inspection, 'report_type_id', None):
        from services import report_types
        return report_types.for_inspection(inspection)
    return None


def label_for(inspection):
    """type_label, but in the company's own wording when the job was booked as one of its report types."""
    custom = _custom(inspection)
    return custom.name if custom else type_label(getattr(inspection, 'inspection_type', ''))


def report_name_for(inspection):
    """report_name, using the report type's PDF title when it has one."""
    custom = _custom(inspection)
    if custom:
        from services import report_types
        return report_types.pdf_title(custom)
    return report_name(getattr(inspection, 'inspection_type', ''))


def phrase_for(inspection):
    custom = _custom(inspection)
    return custom.name if custom else type_phrase(getattr(inspection, 'inspection_type', ''))


def type_phrase(t):
    """Label for use before the word 'inspection' ('a Check In inspection',
    'a Midterm inspection') without doubling it up."""
    label = type_label(t)
    return label[:-len(' Inspection')] if label.endswith(' Inspection') else label
