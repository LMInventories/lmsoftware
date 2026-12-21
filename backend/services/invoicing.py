"""
services/invoicing.py
─────────────────────
Invoices for InspectPro: what the Apps Script's generateInvoices / sendInvoiceEmails did, driven by
each client's billing profile instead of hard-coded rules.

  generate_invoice(inspection)   freeze the numbers into an Invoice record (once per job)
  render_pdf / render_xlsx / render_credit_note_pdf   the files, drawn from that record on demand
  send_invoice(invoice)          email the files to the client's invoice recipients
  run_daily(today, dry)          generate what is due, then send what is due

Safety: the daily run only touches clients whose profile has invoicing switched ON and a go-live
(start) date, and only jobs on or after that date. Nothing already in the spreadsheet is ever
re-invoiced, and with the Apps Script triggers retired the two can never both send.
"""
from __future__ import annotations

import html
import io
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from services import billing, branding, email_layout, mailer

DEFAULT_SUBJECT = 'Invoice Attached – {address}'
DEFAULT_BODY = ('Good morning,\n\nPlease find attached the invoice for:\n\n**{address}**\n\n'
                'Let us know if you need amendments.\n\nKind regards,\n{company}')


# ── Data the files are drawn from ────────────────────────────────────────────

def _job_date(inspection) -> Optional[date]:
    when = inspection.conduct_date or inspection.scheduled_date
    return when.date() if when else None


def _company(settings=None) -> str:
    return branding.company_name()


def bill_to(invoice) -> dict:
    """Who the invoice is addressed to: the profile's bill-to block, else the client record."""
    import json
    from models import Client, db
    client = db.session.get(Client, invoice.client_id) if invoice.client_id else None
    profile = client.billing_profile if client else None
    if profile and profile.bill_to:
        try:
            block = json.loads(profile.bill_to)
            if isinstance(block, dict):
                return {'name': block.get('name', ''), 'address': block.get('address', ''), 'email': block.get('email', '')}
        except ValueError:
            pass
    if not client:
        return {'name': '', 'address': '', 'email': ''}
    return {'name': client.company or client.name or '', 'address': client.address or '', 'email': client.email or ''}


def _label(invoice) -> str:
    return invoice.job_label or 'Inspection'


def file_name(kind: str, invoice) -> str:
    """e.g. "Invoice - Check Out - 1 High St.pdf" (the script's naming), safe for any file system."""
    prefix = 'Credit Note' if kind == 'credit' else 'Invoice'
    ext = 'xlsx' if kind == 'xlsx' else 'pdf'
    name = f'{prefix} - {_label(invoice)} - {invoice.address or invoice.number}'
    name = re.sub(r'[\\/:*?"<>|\r\n]+', ' ', name)
    return re.sub(r' {2,}', ' ', name).strip()[:150] + '.' + ext


def _gbp(value) -> str:
    return '£{:,.2f}'.format(Decimal(str(value or 0)))


def _d(value) -> str:
    return value.strftime('%d/%m/%Y') if value else ''


# ── Files ────────────────────────────────────────────────────────────────────

def _orientation(invoice) -> str:
    """portrait or landscape: the client's own choice, else the billing default."""
    from models import Client, db
    client = db.session.get(Client, invoice.client_id) if invoice.client_id else None
    profile = client.billing_profile if client else None
    choice = (profile.invoice_orientation if profile else None) or billing.get_settings().get('invoice_orientation')
    return choice if choice in ('portrait', 'landscape') else 'portrait'


def _render_pdf(invoice, title: str, number: str, description: str, amount=None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

    settings = billing.get_settings()
    brand = branding.get_branding()
    to = bill_to(invoice)
    amount = invoice.total if amount is None else amount
    page = landscape(A4) if _orientation(invoice) == 'landscape' else A4
    margin = 18 * mm
    width = page[0] - 2 * margin                    # every table is sized from this, so both layouts fill the page
    ink, muted, rule = colors.HexColor('#1e293b'), colors.HexColor('#64748b'), colors.HexColor('#cbd5e1')
    accent = colors.HexColor('#1e3a8a')

    def style(name, **kw):
        return ParagraphStyle(name, fontName=kw.pop('font', 'Helvetica'), fontSize=kw.pop('size', 10),
                              leading=kw.pop('leading', 14), textColor=kw.pop('color', ink), **kw)

    h_big, body, small = style('big', font='Helvetica-Bold', size=24, leading=28, color=accent, alignment=2), style('b'), style('s', size=9, color=muted)
    bold, right = style('bold', font='Helvetica-Bold'), style('r', alignment=2)
    esc = lambda v: html.escape(str(v or ''))
    lines = lambda v: '<br/>'.join(esc(x) for x in str(v or '').splitlines() if x.strip())

    # ── Header: company logo (or name) and details on the left, the document title on the right
    left = []
    if brand['logo']:
        w, h = brand['logo_size']
        scale = min(52 * mm / w, 22 * mm / h)
        left.append(Image(io.BytesIO(brand['logo']), width=w * scale, height=h * scale, hAlign='LEFT'))
        left.append(Spacer(1, 2 * mm))
        left.append(Paragraph(f'<b>{esc(brand["name"])}</b>', body))
    else:
        left.append(Paragraph(esc(brand['name']), style('co', font='Helvetica-Bold', size=16, leading=20, color=accent)))
    for line in brand['address_lines']:
        left.append(Paragraph(esc(line), small))
    story = []
    head = Table([[left, Paragraph(title, h_big)]], colWidths=[width * 0.6, width * 0.4])
    head.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
                              ('LINEBELOW', (0, 0), (-1, 0), 1.2, accent), ('BOTTOMPADDING', (0, 0), (-1, 0), 8)]))
    story += [head, Spacer(1, 7 * mm)]

    meta = [[Paragraph(f'{title} Number', small), Paragraph(esc(number), bold)],
            [Paragraph(f'{title} Date', small), Paragraph(_d(invoice.invoice_date), body)],
            [Paragraph('Due Date', small), Paragraph(_d(invoice.due_date), body)]]
    to_block = [Paragraph('<b>Bill to</b>', small), Paragraph(esc(to['name']), bold),
                Paragraph(lines(to['address']), body), Paragraph(esc(to['email']), body)]
    contact = [Paragraph('<b>From</b>', small), Paragraph(f"Email: {esc(settings.get('invoice_email'))}", body),
               Paragraph(f"Web: {esc(settings.get('invoice_website'))}", body)]
    if brand['phone']:
        contact.append(Paragraph(f"Tel: {esc(brand['phone'])}", body))
    pay = [Paragraph('<b>Payable to</b>', small), Paragraph(esc(settings.get('payee_name')), bold),
           Paragraph(f"Account No: {esc(settings.get('account_number'))}", body),
           Paragraph(f"Sort Code: {esc(settings.get('sort_code'))}", body)]
    mtab = Table(meta, colWidths=[width * 0.2, width * 0.2])
    mtab.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
    top = Table([[to_block, mtab], [contact, pay]], colWidths=[width * 0.6, width * 0.4])
    top.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
    story += [top, Spacer(1, 6 * mm)]

    rows = [[Paragraph('<b>Description of Works</b>', body), '', Paragraph('<b>Qty</b>', right),
             Paragraph('<b>Unit Price</b>', right), Paragraph('<b>Total</b>', right)],
            [Paragraph(f'<b>{esc(description)}</b>', body), Paragraph(esc(invoice.address), body),
             Paragraph('1', right), Paragraph(_gbp(amount), right), Paragraph(_gbp(amount), right)],
            ['', '', '', Paragraph('<b>TOTAL</b>', right), Paragraph(f'<b>{_gbp(amount)}</b>', right)]]
    table = Table(rows, colWidths=[width * 0.24, width * 0.42, width * 0.07, width * 0.135, width * 0.135])
    table.setStyle(TableStyle([
        ('LINEBELOW', (0, 0), (-1, 0), 0.8, ink), ('LINEBELOW', (0, 1), (-1, 1), 0.4, rule),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('SPAN', (0, 0), (1, 0)),
    ]))
    story.append(table)

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin,
                      bottomMargin=margin, title=f'{title} {number}').build(story)
    return buffer.getvalue()


def render_pdf(invoice) -> bytes:
    return _render_pdf(invoice, 'Invoice', invoice.number, _label(invoice))


def credit_note_number(invoice) -> str:
    return f'{invoice.number}CR'          # the sheet's Credit Note tab: invoice number & "CR"


def credit_amount(invoice) -> Decimal:
    """What the credit note gives back: the uplift only (e.g. 10% on top of the fee), as a negative.
    Same as the sheet's invoice total x -10/110."""
    return -(Decimal(str(invoice.total or 0)) - Decimal(str(invoice.net or 0)))


def render_credit_note_pdf(invoice) -> bytes:
    return _render_pdf(invoice, 'Credit Note', credit_note_number(invoice), f'Credit Note for {_label(invoice)}', credit_amount(invoice))


def render_xlsx(invoice) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    settings = billing.get_settings()
    to = bill_to(invoice)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Invoice'
    bold = Font(bold=True)
    brand = branding.get_branding()
    if brand['logo']:
        from openpyxl.drawing.image import Image as XlImage
        w, h = brand['logo_size']
        scale = min(170 / w, 60 / h)
        picture = XlImage(io.BytesIO(brand['logo']))
        picture.width, picture.height = int(w * scale), int(h * scale)
        ws.add_image(picture, 'A1')
        ws.row_dimensions[1].height = picture.height * 0.75 + 4         # points
        ws['A2'], ws['A2'].font = brand['name'], Font(bold=True, size=11)
    else:
        ws['A1'], ws['A1'].font = brand['name'], Font(bold=True, size=14)
    ws.page_setup.orientation = _orientation(invoice)
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws['I1'], ws['I1'].font = 'Invoice', Font(bold=True, size=20)
    for row, (label, value) in enumerate([('Invoice Number', invoice.number), ('Invoice Date', invoice.invoice_date),
                                          ('Due Date', invoice.due_date)], start=3):
        ws.cell(row, 9, label)
        cell = ws.cell(row, 11, value)
        if isinstance(value, date):
            cell.number_format = 'dd/mm/yyyy'
    ws['A3'], ws['A3'].font = 'Bill to', bold
    for row, text in enumerate([to['name'], *str(to['address']).splitlines(), to['email']], start=4):
        ws.cell(row, 1, text)
    ws['I8'], ws['I8'].font = 'Payable to:', bold
    ws['I9'] = settings.get('payee_name')
    ws['I10'] = f"Account No: {settings.get('account_number')}"
    ws['I11'] = f"Sort Code: {settings.get('sort_code')}"
    ws['A13'] = f"Email: {settings.get('invoice_email')}"
    ws['A14'] = f"Website: {settings.get('invoice_website')}"
    for col, text in {1: 'Description of Works', 10: 'Qty', 11: 'Unit Price', 12: 'Total'}.items():
        ws.cell(17, col, text).font = bold
    ws['A19'], ws['B19'], ws['J19'] = _label(invoice), invoice.address, 1
    for ref in ('K19', 'L19', 'L22'):
        ws[ref] = float(invoice.total)
        ws[ref].number_format = '"£"#,##0.00'
    ws['K22'], ws['K22'].font = 'TOTAL', bold
    ws['L22'].font = bold
    ws.column_dimensions['A'].width = 24
    ws.column_dimensions['B'].width = 60
    for col in 'IJKL':
        ws.column_dimensions[col].width = 16
    ws['J19'].alignment = Alignment(horizontal='center')
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def files_for(invoice, profile=None) -> list:
    """[(filename, bytes, mime)] for what this client receives: PDF, xlsx or both, plus a credit note if wanted."""
    from models import Client, db
    if profile is None:
        client = db.session.get(Client, invoice.client_id) if invoice.client_id else None
        profile = client.billing_profile if client else None
    fmt = (profile.invoice_format if profile else 'pdf') or 'pdf'
    out = []
    if fmt in ('pdf', 'both'):
        out.append((file_name('pdf', invoice), render_pdf(invoice), 'application/pdf'))
    if fmt in ('xlsx', 'both'):
        out.append((file_name('xlsx', invoice), render_xlsx(invoice),
                    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))
    if profile and profile.credit_note_enabled and credit_amount(invoice) != 0:    # nothing to credit without an uplift
        out.append((file_name('credit', invoice), render_credit_note_pdf(invoice), 'application/pdf'))
    return out


# ── Generating ───────────────────────────────────────────────────────────────

def _profile_for(inspection):
    prop = inspection.property
    client = prop.client if prop else None
    return client, (client.billing_profile if client else None)


def generate_invoice(inspection):
    """Create the invoice record for a job, once. Returns (invoice, warnings, error).

    An existing live invoice is returned as is, so running this twice never double-invoices."""
    from models import db, Invoice
    existing = Invoice.query.filter_by(inspection_id=inspection.id).first()
    if existing is not None and existing.status != 'void':
        return existing, [], None
    if existing is not None:
        return None, [], 'This invoice was voided. Delete the void record before invoicing again.'

    if billing.is_backdated(inspection) or inspection.inspection_type == 'heads_up':
        return None, [], 'This job is not billable.'
    reference = (inspection.reference_number or '').strip()
    if not reference:
        return None, [], 'The job has no reference number, so there is no invoice number.'
    when = _job_date(inspection)
    if when is None:
        return None, [], 'The job has no date.'
    client, profile = _profile_for(inspection)
    if client is None:
        return None, [], 'The job has no client.'
    fee, _source, _extra = billing.invoiced_fee(inspection)      # the fee plus any additional fee: one amount on the invoice
    if fee is None:
        return None, [], 'No fee is set for this job and size. Set one on the Finance page first.'

    from services.google_sheets import _job_for
    settings = billing.get_settings()
    uplift = Decimal(str(profile.uplift_pct or 0)) if profile else Decimal(0)
    invoice_date, due_date = billing.invoice_dates(when, settings)
    invoice = Invoice(
        inspection_id=inspection.id, client_id=client.id, number=reference,
        job_label=billing.job_label(_job_for(inspection.inspection_type, inspection), settings),
        address=inspection.property.address, net=fee, uplift_pct=uplift,
        total=billing.with_uplift(fee, uplift), invoice_date=invoice_date, due_date=due_date, status='generated')
    db.session.add(invoice)
    db.session.commit()

    warnings = []
    if profile is None or profile.save_to_drive:
        ok, detail = save_to_drive(invoice, profile)
        if not ok and detail:
            warnings.append(f'Not saved to Drive: {detail}')
    return invoice, warnings, None


def save_to_drive(invoice, profile) -> tuple[bool, Optional[str]]:
    """Copy the invoice files into InspectPro's Drive area. A no-op (ok, no message) if Drive isn't connected."""
    from models import db
    from services import google_drive
    if not google_drive.is_drive_connected():
        return True, None
    from routes.billing import _sheet_name
    from models import Client
    client = db.session.get(Client, invoice.client_id)
    folders = ['InspectPro Invoices', _sheet_name(client) or 'Clients',
               (profile.drive_folder_name if profile and profile.drive_folder_name else 'Invoices')]
    first_id = None
    for name, data, mime in files_for(invoice, profile):
        ok, result = google_drive.upload_file(name, data, mime, folders)
        if not ok:
            return False, result
        first_id = first_id or result['file_id']
    invoice.drive_file_id = first_id
    db.session.commit()
    return True, None


# ── Sending ──────────────────────────────────────────────────────────────────

_fill = mailer.fill_template


def email_parts(invoice, profile) -> tuple[str, str]:
    """(subject, html body) from the client's wording, or the standard wording."""
    settings = billing.get_settings()
    values = {'address': invoice.address or '', 'reference': invoice.number, 'job': _label(invoice),
              'date': _d(invoice.invoice_date), 'total': _gbp(invoice.total), 'company': _company(settings),
              'client': bill_to(invoice)['name']}
    subject = (profile.invoice_subject if profile and profile.invoice_subject else DEFAULT_SUBJECT)
    for key, value in values.items():
        subject = subject.replace('{' + key + '}', str(value))
    body = _fill((profile.invoice_body if profile and profile.invoice_body else DEFAULT_BODY), values)
    return subject, body


def branded_email(invoice, profile) -> tuple[str, str, list]:
    """(subject, full branded html, inline images): what the client actually receives."""
    subject, body = email_parts(invoice, profile)
    page, inline = email_layout.wrap(body, subject)
    return subject, page, inline


def send_invoice(invoice):
    """Email the invoice. Returns (ok, error). In dry-run mode the email is only logged and the invoice
    stays "generated", so a rehearsal never marks anything as sent."""
    from models import db, Client
    client = db.session.get(Client, invoice.client_id)
    profile = client.billing_profile if client else None
    recipients = mailer.split_addresses(profile.invoice_recipients if profile else '')
    if not recipients:
        return False, 'This client has no invoice email addresses.'

    settings = billing.get_settings()
    subject, body, inline = branded_email(invoice, profile)
    attachments = [(name, data) for name, data, _mime in files_for(invoice, profile)]
    bcc = (profile.bcc if profile and profile.bcc else settings.get('default_bcc')) or None
    dry = bool(settings.get('email_dry_run'))
    ok, err = mailer.send_mail('invoice', recipients, subject, body, attachments,
                               from_addr=(profile.from_override if profile else None) or None, bcc=bcc,
                               inspection_id=invoice.inspection_id, invoice_id=invoice.id, dry_run=dry,
                               inline_images=inline)
    if ok and not dry:
        invoice.status = 'sent'
        invoice.sent_at = datetime.now(timezone.utc)
        db.session.commit()
    return ok, err


# ── Daily run ────────────────────────────────────────────────────────────────

def send_delay(profile) -> Optional[int]:
    """Days after the job an invoice goes out automatically: 0 = the day itself, None = only when sent by hand."""
    rule = profile.invoice_send_rule if profile else 'manual'
    if rule == 'same_day':
        return 0
    if rule and rule.startswith('after_') and rule[6:].isdigit():
        return int(rule[6:])
    return None


def _live_clients():
    from models import ClientBillingProfile
    return [p for p in ClientBillingProfile.query.filter_by(invoice_enabled=True).all() if p.invoice_start_date]


def due_actions(today: Optional[date] = None) -> list:
    """What the daily run would do: [{'action': 'generate'|'send', 'inspection': ..., ...}]. Writes nothing."""
    from models import Inspection, Property, Invoice
    today = today or date.today()
    actions = []
    for profile in _live_clients():
        jobs = (billing.light(Inspection.query).join(Property, Inspection.property_id == Property.id)
                .filter(Property.client_id == profile.client_id, Inspection.pdf_import.is_(False),
                        Inspection.inspection_type != 'heads_up').all())
        delay = send_delay(profile)
        for insp in jobs:
            when = _job_date(insp)
            send_due = delay is not None and when is not None and when + timedelta(days=delay) <= today
            if when is None or when < profile.invoice_start_date or not (insp.reference_number or '').strip() or billing.is_backdated(insp):
                continue
            invoice = Invoice.query.filter_by(inspection_id=insp.id).first()
            if invoice is None:
                if when <= today:     # never before the day: a changed date or time would leave it wrong
                    actions.append({'action': 'generate', 'inspection': insp, 'date': when})
            elif invoice.status == 'generated' and send_due:
                actions.append({'action': 'send', 'inspection': insp, 'invoice': invoice, 'date': when})
            # a freshly generated invoice for a job that is already due also goes out this run:
            if invoice is None and send_due:
                actions.append({'action': 'send', 'inspection': insp, 'invoice': None, 'date': when})
    return actions


def run_daily(today: Optional[date] = None, dry: bool = False) -> dict:
    """Generate then send what is due. One failing job never stops the others; failures are listed."""
    result = {'generated': [], 'sent': [], 'failed': []}
    for item in due_actions(today):
        insp = item['inspection']
        label = f'{insp.reference_number} {insp.property.address}'
        if dry:
            result['generated' if item['action'] == 'generate' else 'sent'].append(label)
            continue
        try:
            if item['action'] == 'generate':
                invoice, warnings, error = generate_invoice(insp)
                if error:
                    result['failed'].append(f'{label}: {error}')
                else:
                    result['generated'].append(label)
                    result['failed'] += [f'{label}: {w}' for w in warnings]
            else:
                invoice = item['invoice']
                if invoice is None:
                    from models import Invoice
                    invoice = Invoice.query.filter_by(inspection_id=insp.id).first()
                if invoice is None or invoice.status != 'generated':
                    continue
                ok, err = send_invoice(invoice)
                (result['sent'] if ok else result['failed']).append(label if ok else f'{label}: {err}')
        except Exception as exc:                       # keep going; report at the end
            from models import db
            db.session.rollback()
            result['failed'].append(f'{label}: {exc}')
    return result
