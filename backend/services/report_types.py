"""Report Types: a company's own names for the jobs it does.

A report type has a name in the company's wording, a built-in type it "works like" (so every existing behaviour,
such as templates, check-out comparisons and emails, carries on), the title it carries on the PDF, and the wording
on the invoice. Its name is also the row in Settings > Billing > Standard rates.

Nothing here changes an inspection that has no report type, so servers that never create one behave as before."""
from __future__ import annotations

# What a new report type can "work like": built-in type -> plain-English description.
BASE_TYPES = {
    'check_in':      'Check In / Inventory (the start of a tenancy)',
    'check_out':     'Check Out (compared with the Check In)',
    'midterm':       'Midterm inspection (a visit during the tenancy)',
    'damage_report': 'Damage Report (a one-off report on damage)',
    'heads_up':      'Heads Up Report (a short summary with no room template)',
}


def get(report_type_id):
    if not report_type_id:
        return None
    from models import ReportType, db
    return db.session.get(ReportType, report_type_id)


def for_inspection(inspection):
    return get(getattr(inspection, 'report_type_id', None))


def by_job(job: str):
    """The active report type whose name is this fee row, or None."""
    if not job:
        return None
    from models import ReportType
    return ReportType.query.filter(ReportType.name == job).first()


def fee_job(report_type) -> str:
    """The row this type uses in Standard rates and on special rate cards."""
    return report_type.name


def invoice_wording(report_type) -> str:
    return (report_type.invoice_label or '').strip() or report_type.name


def pdf_title(report_type) -> str:
    return (report_type.pdf_title or '').strip() or report_type.name
