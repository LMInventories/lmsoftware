from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy
import json

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = 'users'

    id            = db.Column(db.Integer, primary_key=True)
    name          = db.Column(db.String(100), nullable=False)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    phone         = db.Column(db.String(20))
    password_hash      = db.Column(db.String(255), nullable=False)
    role               = db.Column(db.String(20), nullable=False)  # admin, manager, clerk, typist, client
    color              = db.Column(db.String(7), default='#6366f1')
    is_ai              = db.Column(db.Boolean, default=False, nullable=False)
    created_at         = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    reset_token        = db.Column(db.String(100), nullable=True)
    reset_token_expiry = db.Column(db.DateTime, nullable=True)
    client_id          = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=True)
    # clerk-only: 'ai_instant' | 'ai_room' | 'human'
    # ai_instant — per-item mic, fills fields immediately on-device
    # ai_room    — whole-room recorder + AI Transcribe button, fills all items at once
    # human      — audio clips synced to server; typist receives email and types the report
    typist_mode        = db.Column(db.String(20), nullable=True)
    camera_option      = db.Column(db.String(20), nullable=True)
    # Floating camera preview opacity as a percentage (20-100). NULL = solid (100). Mobile 'Default Settings'.
    floating_camera_opacity = db.Column(db.Integer, nullable=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id':         self.id,
            'name':       self.name,
            'email':      self.email,
            'phone':      self.phone,
            'role':        self.role,
            'color':       self.color,
            'is_ai':       self.is_ai,
            'client_id':   self.client_id,
            'typist_mode':   self.typist_mode,
            'camera_option': self.camera_option,
            'floating_camera_opacity': self.floating_camera_opacity,
            'created_at':  self.created_at.isoformat() if self.created_at else None,
        }


class Client(db.Model):
    __tablename__ = 'clients'

    id                    = db.Column(db.Integer, primary_key=True)
    name                  = db.Column(db.String(100), nullable=False)
    email                 = db.Column(db.String(120), nullable=False)
    phone                 = db.Column(db.String(20))
    company               = db.Column(db.String(100))
    address               = db.Column(db.Text)
    logo                  = db.Column(db.Text)   # base64 encoded
    logo_inverted         = db.Column(db.Text)   # white/inverted version for coloured PDF footer
    primary_color         = db.Column(db.String(7), default='#1E3A8A')
    report_disclaimer     = db.Column(db.Text)
    report_color_override = db.Column(db.String(7))
    report_photo_settings    = db.Column(db.Text)          # JSON: photo placement prefs
    report_header_text_color = db.Column(db.String(20))    # text colour on section header bars
    report_body_text_color   = db.Column(db.String(20))    # body/table text colour
    report_orientation          = db.Column(db.String(20))    # 'portrait' | 'landscape'
    invert_logo                 = db.Column(db.Boolean, default=False)  # swap to inverted logo on PDF cover footer
    report_footer_text_color    = db.Column(db.String(7))    # colour of company name + email text in PDF cover footer
    created_at            = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    email_notifications   = db.Column(db.Text)

    properties = db.relationship('Property', backref='client', lazy=True, cascade='all, delete-orphan')

    def to_dict(self, include_logo_inverted=True):
        return {
            'id':                    self.id,
            'name':                  self.name,
            'email':                 self.email,
            'phone':                 self.phone,
            'company':               self.company,
            'address':               self.address,
            'logo':                  self.logo,
            'logo_inverted':         self.logo_inverted if include_logo_inverted else None,
            'primary_color':         self.primary_color,
            'report_disclaimer':     self.report_disclaimer,
            'report_color_override':  self.report_color_override,
            'report_photo_settings':      self.report_photo_settings,
            'report_header_text_color':  self.report_header_text_color,
            'report_body_text_color':    self.report_body_text_color,
            'report_orientation':           self.report_orientation,
            'invert_logo':                  self.invert_logo or False,
            'report_footer_text_color':     self.report_footer_text_color or '#FFFFFF',
            'created_at':             self.created_at.isoformat() if self.created_at else None,
        }


class Property(db.Model):
    __tablename__ = 'properties'

    id                = db.Column(db.Integer, primary_key=True)
    client_id         = db.Column(db.Integer, db.ForeignKey('clients.id'), nullable=False, index=True)
    address           = db.Column(db.Text, nullable=False)
    property_type     = db.Column(db.String(50))
    bedrooms          = db.Column(db.Integer)
    bathrooms         = db.Column(db.Integer)
    # furnished..elevation are retired: no longer collected or returned, kept for historical data.
    furnished         = db.Column(db.String(50))           # 'Furnished', 'Part Furnished', 'Unfurnished'
    parking           = db.Column(db.Boolean, default=False)
    garden            = db.Column(db.Boolean, default=False)
    elevator          = db.Column(db.Boolean, default=False)
    detachment_type   = db.Column(db.String(50))           # 'Terraced', 'Semi-Detached', etc.
    elevation         = db.Column(db.String(50))           # 'Ground Floor', '1st Floor', etc.
    meter_electricity = db.Column(db.String(255))
    meter_gas         = db.Column(db.String(255))
    meter_heat        = db.Column(db.String(255))
    meter_water       = db.Column(db.String(255))
    notes             = db.Column(db.Text)
    overview_photo    = db.Column(db.Text)                 # base64 encoded
    created_at        = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    inspections = db.relationship('Inspection', backref='property', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id':                self.id,
            'client_id':         self.client_id,
            'client_name':       self.client.name    if self.client else None,
            'client_company':    self.client.company if self.client else None,
            'address':           self.address,
            'property_type':     self.property_type,
            'bedrooms':          self.bedrooms,
            'bathrooms':         self.bathrooms,
            'meter_electricity': self.meter_electricity,
            'meter_gas':         self.meter_gas,
            'meter_heat':        self.meter_heat,
            'meter_water':       self.meter_water,
            'notes':             self.notes,
            'overview_photo':    self.overview_photo,
            'created_at':        self.created_at.isoformat() if self.created_at else None,
            'inspections': sorted(
                [
                    {
                        'id':              insp.id,
                        'inspection_type': insp.inspection_type,
                        'conduct_date':    insp.conduct_date.isoformat() if insp.conduct_date else None,
                        'status':          insp.status,
                    }
                    for insp in self.inspections
                ],
                key=lambda x: x['conduct_date'] or '',
                reverse=True
            ),
        }


class ReportType(db.Model):
    """A company's own name for a kind of job. See services/report_types.py."""
    __tablename__ = 'report_types'

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(60), nullable=False, unique=True)   # also the row in Standard rates
    base_type   = db.Column(db.String(30), nullable=False)               # the built-in type it works like
    pdf_title   = db.Column(db.String(80))                               # blank = the name
    invoice_label = db.Column(db.String(80))                             # blank = the name
    active      = db.Column(db.Boolean, nullable=False, default=True)
    sort_order  = db.Column(db.Integer, nullable=False, default=0)
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self, in_use=None):
        d = {'id': self.id, 'name': self.name, 'base_type': self.base_type, 'pdf_title': self.pdf_title or '',
             'invoice_label': self.invoice_label or '', 'active': bool(self.active), 'sort_order': self.sort_order}
        if in_use is not None:
            d['in_use'] = in_use
        return d


class Inspection(db.Model):
    __tablename__ = 'inspections'

    id                      = db.Column(db.Integer, primary_key=True)
    property_id             = db.Column(db.Integer, db.ForeignKey('properties.id'), nullable=False, index=True)
    inspection_type         = db.Column(db.String(50), nullable=False)
    report_type_id          = db.Column(db.Integer, db.ForeignKey('report_types.id', ondelete='SET NULL'), nullable=True)
    status                  = db.Column(db.String(20), default='created', index=True)
    source_inspection_id    = db.Column(db.Integer, db.ForeignKey('inspections.id'), nullable=True)

    inspector_id            = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    typist_id               = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    template_id             = db.Column(db.Integer, db.ForeignKey('templates.id'))
    # Per-inspection typist mode — overrides clerk-level setting so clerks can
    # choose AI Instant / AI by Room / Human Typist per report, not globally.
    # 'ai_instant' | 'ai_room' | 'human' | null (null = inherit from clerk profile)
    typist_mode             = db.Column(db.String(20), nullable=True)

    reference_number        = db.Column(db.String(100))

    tenant_name             = db.Column(db.String(255))
    tenant_email            = db.Column(db.String(255))
    landlord_email          = db.Column(db.String(255))
    client_email_override   = db.Column(db.String(255))

    # ── Deposit scheme fields ───────────────────────────────────────────────────
    deposit_amount          = db.Column(db.Numeric(10, 2))   # GBP, e.g. 1250.00
    deposit_scheme          = db.Column(db.String(50))       # 'TDS' | 'mydeposits' | 'DPS'
    deposit_ref             = db.Column(db.String(255))      # scheme certificate / registration number
    calendar_event_id       = db.Column(db.String(255))      # Google Calendar event ID after push
    drive_file_id           = db.Column(db.String(128))      # Google Drive file ID after report upload
    source_pdf_drive_file_id = db.Column(db.String(128))     # Google Drive file ID of the original PDF this inspection was imported from
    conduct_date            = db.Column(db.DateTime, index=True)
    conduct_time_preference = db.Column(db.String(50))
    scheduled_date          = db.Column(db.DateTime)
    key_location            = db.Column(db.String(255))
    key_return              = db.Column(db.String(255))
    internal_notes          = db.Column(db.Text)

    notes       = db.Column(db.Text)
    report_data = db.Column(db.Text)  # JSON
    # Tracks whether the automatic completion email has been sent.
    # Once True, subsequent complete->active->complete cycles skip the auto email
    # so clients only receive it once.  Manual 'Share PDF' is unaffected.
    completion_email_sent = db.Column(db.Boolean, default=False, nullable=False)
    invoice_paid  = db.Column(db.Boolean, default=False, nullable=False)
    confirmed    = db.Column(db.Boolean, default=False, nullable=False)
    confirmed_at = db.Column(db.DateTime, nullable=True)
    client_booked = db.Column(db.Boolean, default=False, nullable=False)
    # Check In/Out arranged with the tenant. Separate from `confirmed` (the client booking
    # confirmation): this one silences the job-sheet "Admin tasks" reminder.
    tenant_confirmed    = db.Column(db.Boolean, default=False, nullable=False)
    tenant_confirmed_at = db.Column(db.DateTime, nullable=True)
    # Digitized historical paper record (see PdfImportModal.vue) — a backdated
    # reference inspection, not a billable job. Must never sync to Google
    # Sheets/Calendar, even after a later edit touches a normally-synced field.
    pdf_import    = db.Column(db.Boolean, default=False, nullable=False)
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    inspector = db.relationship('User', foreign_keys=[inspector_id], backref='inspections_as_inspector')
    typist    = db.relationship('User', foreign_keys=[typist_id],    backref='inspections_as_typist')
    template  = db.relationship('Template', foreign_keys=[template_id])

    def to_dict(self):
        return {
            'id':                      self.id,
            'property_id':             self.property_id,
            'property_address':        self.property.address if self.property else None,
            'client_id':               self.property.client_id if self.property else None,
            'client_name':             self.property.client.name if self.property and self.property.client else None,
            'inspection_type':         self.inspection_type,
            'report_type_id':          self.report_type_id,
            'status':                  self.status,
            'source_inspection_id':    self.source_inspection_id,
            'inspector_id':            self.inspector_id,
            'inspector_name':          self.inspector.name if self.inspector else None,
            'typist_id':               self.typist_id,
            'typist_name':             self.typist.name if self.typist else None,
            'typist_is_ai':            self.typist.is_ai if self.typist else False,
            'typist_mode':             self.typist_mode,
            'template_id':             self.template_id,
            'reference_number':        self.reference_number,
            'tenant_name':             self.tenant_name,
            'tenant_email':            self.tenant_email,
            'landlord_email':          self.landlord_email,
            'deposit_amount':          float(self.deposit_amount) if self.deposit_amount is not None else None,
            'deposit_scheme':          self.deposit_scheme,
            'deposit_ref':             self.deposit_ref,
            'client_email_override':   self.client_email_override,
            'conduct_date':            self.conduct_date.isoformat() if self.conduct_date else None,
            'conduct_time_preference': self.conduct_time_preference,
            'scheduled_date':          self.scheduled_date.isoformat() if self.scheduled_date else None,
            'key_location':            self.key_location,
            'key_return':              self.key_return,
            'internal_notes':          self.internal_notes,
            'notes':                   self.notes,
            'report_data':             self.report_data,
            'invoice_paid':            self.invoice_paid,
            'confirmed':               self.confirmed,
            'confirmed_at':            self.confirmed_at.isoformat() if self.confirmed_at else None,
            'client_booked':           self.client_booked,
            'tenant_confirmed':        self.tenant_confirmed,
            'tenant_confirmed_at':     self.tenant_confirmed_at.isoformat() if self.tenant_confirmed_at else None,
            'created_at':              self.created_at.isoformat() if self.created_at else None,
            'updated_at':              self.updated_at.isoformat() if self.updated_at else None,
        }


class InspectionActivity(db.Model):
    """
    Lifecycle timeline for an inspection — created, details edited, fetched to a
    clerk's phone for offline work, started on-site, synced back from the phone,
    completed, and report emails sent/failed. Shown on InspectionDetailView.vue as
    the Activity Log card. One row per event; see services/activity_log.py for how
    rows get created (including throttling for the noisier event types).
    """
    __tablename__ = 'inspection_activity'

    id            = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'), nullable=False, index=True)
    event_type    = db.Column(db.String(30), nullable=False)  # created|details_added|fetched|started|synced|completed|email_sent|email_failed
    user_id       = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    detail        = db.Column(db.String(255))  # optional short human-readable context
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    inspection = db.relationship('Inspection', foreign_keys=[inspection_id])
    user       = db.relationship('User', foreign_keys=[user_id])

    def to_dict(self):
        return {
            'id':         self.id,
            'event_type': self.event_type,
            'user_id':    self.user_id,
            'user_name':  self.user.name if self.user else None,
            'detail':     self.detail,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Template(db.Model):
    __tablename__ = 'templates'

    id              = db.Column(db.Integer, primary_key=True)
    name            = db.Column(db.String(100), nullable=False)
    inspection_type = db.Column(db.String(50), nullable=False)
    content         = db.Column(db.Text, nullable=False, default='{}')  # legacy JSON fallback
    is_default      = db.Column(db.Boolean, default=False)
    # is_transient: True for auto-generated PDF-import templates.
    # These are functional (inspections reference them) but are hidden from the
    # Templates management UI so they don't clutter the list.
    is_transient    = db.Column(db.Boolean, default=False)
    created_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at      = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    sections = db.relationship(
        'Section', backref='template', lazy=True,
        cascade='all, delete-orphan',
        order_by='Section.order_index'
    )

    def to_dict(self):
        return {
            'id':              self.id,
            'name':            self.name,
            'inspection_type': self.inspection_type,
            'content':         self.content,
            'is_default':      self.is_default,
            'is_transient':    self.is_transient,
            'sections':        [s.to_dict() for s in self.sections],
            'created_at':      self.created_at.isoformat() if self.created_at else None,
            'updated_at':      self.updated_at.isoformat() if self.updated_at else None,
        }


class Section(db.Model):
    __tablename__ = 'sections'

    id           = db.Column(db.Integer, primary_key=True)
    template_id  = db.Column(db.Integer, db.ForeignKey('templates.id'), nullable=False)
    name         = db.Column(db.String(200), nullable=False)
    section_type = db.Column(db.String(50), default='room')   # 'room' | 'fixed'
    order_index  = db.Column(db.Integer, default=0)
    is_required  = db.Column(db.Boolean, default=False)
    created_at   = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    items = db.relationship(
        'Item', backref='section', lazy=True,
        cascade='all, delete-orphan',
        order_by='Item.order_index'
    )

    def to_dict(self):
        return {
            'id':           self.id,
            'template_id':  self.template_id,
            'name':         self.name,
            'section_type': self.section_type,
            'order_index':  self.order_index,
            'is_required':  self.is_required,
            'items':        [i.to_dict() for i in self.items],
        }


class Item(db.Model):
    __tablename__ = 'items'

    id                 = db.Column(db.Integer, primary_key=True)
    section_id         = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    name               = db.Column(db.String(200), nullable=False)
    description        = db.Column(db.Text, default='')
    requires_photo     = db.Column(db.Boolean, default=True)
    requires_condition = db.Column(db.Boolean, default=True)
    answer_options     = db.Column(db.Text, nullable=True, default='')   # JSON array, e.g. '["Yes","No","N/A"]'
    order_index        = db.Column(db.Integer, default=0)
    created_at         = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id':                 self.id,
            'section_id':         self.section_id,
            'name':               self.name,
            'description':        self.description,
            'requires_photo':     self.requires_photo,
            'requires_condition': self.requires_condition,
            'answer_options':     self.answer_options or '',
            'order_index':        self.order_index,
        }


class SectionPreset(db.Model):
    """
    A saved section snapshot — stores the section name, category, and a JSON
    array of its items. Reusable building block when composing templates.
    """
    __tablename__ = 'section_presets'

    id          = db.Column(db.Integer, primary_key=True)
    name        = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    category    = db.Column(db.String(50), default='room')  # 'room' | 'fixed'
    items_json  = db.Column(db.Text, default='[]')          # JSON snapshot of items
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        items = json.loads(self.items_json) if self.items_json else []
        return {
            'id':          self.id,
            'name':        self.name,
            'description': self.description,
            'category':    self.category,
            'items':       items,
            'item_count':  len(items),
            'created_at':  self.created_at.isoformat() if self.created_at else None,
        }


# ── Transcription cost constants ──────────────────────────────────────────────
# Update these when OpenAI / Anthropic change their pricing.
USD_TO_GBP           = 0.79
WHISPER_PER_MIN_USD  = 0.006
HAIKU_IN_PER_1M_USD  = 1.00
HAIKU_OUT_PER_1M_USD = 5.00


class TranscriptionUsage(db.Model):
    __tablename__ = 'transcription_usage'

    id            = db.Column(db.Integer, primary_key=True)
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    call_type     = db.Column(db.String(20), nullable=False)  # 'item' | 'full'
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), nullable=True)
    user_id       = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    audio_seconds = db.Column(db.Float, default=0)
    input_tokens  = db.Column(db.Integer, default=0)
    output_tokens = db.Column(db.Integer, default=0)
    section_type  = db.Column(db.String(30), default='room')

    def to_dict(self):
        whisper_usd = (self.audio_seconds / 60) * WHISPER_PER_MIN_USD
        claude_usd  = (self.input_tokens  / 1_000_000) * HAIKU_IN_PER_1M_USD + \
                      (self.output_tokens / 1_000_000) * HAIKU_OUT_PER_1M_USD
        total_gbp   = (whisper_usd + claude_usd) * USD_TO_GBP

        return {
            'id':            self.id,
            'created_at':    self.created_at.isoformat() if self.created_at else None,
            'call_type':     self.call_type,
            'inspection_id': self.inspection_id,
            'audio_seconds': self.audio_seconds,
            'input_tokens':  self.input_tokens,
            'output_tokens': self.output_tokens,
            'section_type':  self.section_type,
            'cost_gbp':      round(total_gbp, 4),
        }


class FloorPlanScan(db.Model):
    """
    One row per scan session uploaded from the mobile app's floor-plan
    scanner (see docs/floor-plan/ in inspectpro-mobile — Milestone 1/Phase 5).
    scan_uuid matches the id FloorPlanScanRecorder.kt generates on-device and
    names its local package directory after; s3_key is only set once the
    zipped package has actually been uploaded (status transitions UPLOADING
    → UPLOADED at that point). No FloorPlan aggregate table yet — that's
    deferred until Milestone 7+ actually needs to represent an approved,
    rendered plan; right now there's nothing to aggregate.

    status values (free text, not a DB enum, so later states can be added
    without a migration): UPLOADING | UPLOADED | FAILED. The fuller
    QUEUED → RECONSTRUCTING → ... → READY_FOR_REVIEW pipeline from the plan
    doesn't exist yet — there is no backend processing step to transition
    through those states.
    """
    __tablename__ = 'floor_plan_scans'

    id             = db.Column(db.Integer, primary_key=True)
    inspection_id  = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'), nullable=False, index=True)
    scan_uuid      = db.Column(db.String(64), nullable=False, index=True)
    status         = db.Column(db.String(30), default='UPLOADING', nullable=False)
    s3_key         = db.Column(db.String(512))
    frame_count    = db.Column(db.Integer)
    error_message  = db.Column(db.Text)
    created_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at     = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                                onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    inspection = db.relationship(
        'Inspection',
        backref=db.backref('floor_plan_scans', cascade='all, delete-orphan', order_by='FloorPlanScan.created_at.desc()')
    )

    def to_dict(self):
        return {
            'id':            self.id,
            'inspection_id': self.inspection_id,
            'scan_uuid':     self.scan_uuid,
            'status':        self.status,
            'frame_count':   self.frame_count,
            'error_message': self.error_message,
            'created_at':    self.created_at.isoformat() if self.created_at else None,
            'updated_at':    self.updated_at.isoformat() if self.updated_at else None,
        }


class FloorPlanLevel(db.Model):
    """
    One floor/storey of a manually-measured floor plan (e.g. "Ground Floor",
    "1st Floor"). A property can have several; each contains its own
    independent set of rooms. Superseded the original single-room-per-
    inspection FloorPlan model (that table, floor_plans, is left in place
    but unused rather than dropped — no real data existed in it worth
    migrating, and leaving an empty table costs nothing).

    The inspector walks each room's perimeter, measures each wall (laser
    measure or tape) and optionally a diagonal for non-square corners (see
    the mobile app's angleFromDiagonal), and the app computes a closed 2D
    polygon per room. Rooms are independent polygons the inspector arranges
    by dragging into place on a shared canvas — there's no automatic wall-
    sharing/snapping between adjacent rooms, deliberately, to keep the
    geometry model simple (each room stores its own absolute coordinates).

    This is still the non-ARCore path: FloorPlanScan/services/
    floorplan_geometry.py's point-cloud/RANSAC pipeline is untouched and
    still functions, just not the default — real device testing showed
    ARCore's own pose-tracking drift means it can find individual walls but
    not reliably close a room polygon, while a physical measurement has no
    drift.
    """
    __tablename__ = 'floor_plan_levels'

    id            = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'),
                               nullable=False, index=True)
    name          = db.Column(db.String(100), nullable=False)
    order_index   = db.Column(db.Integer, nullable=False, default=0)
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                               onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    inspection = db.relationship(
        'Inspection',
        backref=db.backref('floor_plan_levels', cascade='all, delete-orphan',
                            order_by='FloorPlanLevel.order_index')
    )

    def to_dict(self, include_rooms=True):
        result = {
            'id':           self.id,
            'inspectionId': self.inspection_id,
            'name':         self.name,
            'orderIndex':   self.order_index,
            'createdAt':    self.created_at.isoformat() if self.created_at else None,
            'updatedAt':    self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_rooms:
            result['rooms'] = [r.to_dict() for r in self.rooms]
        return result


class FloorPlanRoom(db.Model):
    """
    One room within a FloorPlanLevel. `data` bundles the room's polygon and
    any door/window/stairs symbols into one JSON blob (not separate columns
    or tables) — symbols are small, low-cardinality, and always edited
    alongside their room, with no independent-querying need that would
    justify a dedicated table (contrast with e.g. TranscriptionFillDiff,
    which was broken out because it DID need independent querying).

    data shape: {"corners": [[x,z], ...], "symbols": [...]}
      - corners: closed polygon in level-local meters (absolute — a room's
        position on the shared canvas IS its corner coordinates; dragging a
        room just translates every corner by the drag delta).
      - symbols: [{"type": "door"|"window", "wallIndex": int,
                    "positionFraction": float 0-1, "widthM": float}, ...]
                 or {"type": "stairs", "x": float, "z": float,
                     "rotationDeg": float, "lengthM": float, "widthM": float,
                     "direction": "up"|"down"}
        Doors/windows are wall-attached (an opening in a specific wall
        edge); stairs are a free-floor feature positioned by (x, z), not
        tied to a wall — matches standard architectural convention (stairs
        aren't a wall opening the way a door or window is).
    """
    __tablename__ = 'floor_plan_rooms'

    id          = db.Column(db.Integer, primary_key=True)
    level_id    = db.Column(db.Integer, db.ForeignKey('floor_plan_levels.id', ondelete='CASCADE'),
                             nullable=False, index=True)
    name        = db.Column(db.String(100), nullable=False)
    data        = db.Column(db.Text, nullable=False)  # JSON: {"corners": [...], "symbols": [...]}
    order_index = db.Column(db.Integer, nullable=False, default=0)
    created_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                             onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    level = db.relationship(
        'FloorPlanLevel',
        backref=db.backref('rooms', cascade='all, delete-orphan', order_by='FloorPlanRoom.order_index')
    )

    def to_dict(self):
        parsed = json.loads(self.data)
        return {
            'id':               self.id,
            'levelId':          self.level_id,
            'name':             self.name,
            'corners':          parsed.get('corners', []),
            'symbols':          parsed.get('symbols', []),
            'orderIndex':       self.order_index,
            'createdAt':        self.created_at.isoformat() if self.created_at else None,
            'updatedAt':        self.updated_at.isoformat() if self.updated_at else None,
        }


class ProofreadSuggestionLog(db.Model):
    """
    One row per AI Proofread suggestion a clerk explicitly accepted or dismissed
    on the mobile app's Review Report screen (routes/transcribe.py
    /proofread/decisions). Accepted rows are an extra evidence source for the
    glossary agent (learning/glossary_mining.py); dismissed rows are a negative
    signal that stops it proposing corrections clerks keep rejecting.
    original/suggested are the changed snippets, not whole fields.
    """
    __tablename__ = 'transcription_proofread_suggestions'

    id            = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), nullable=True, index=True)
    user_id       = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    room          = db.Column(db.String(255), nullable=True)
    item_name     = db.Column(db.String(255), nullable=True)
    field         = db.Column(db.String(30), nullable=False)
    kind          = db.Column(db.String(30), nullable=False)    # spelling | mistranscription | grammar | wording | move_to_condition
    original      = db.Column(db.Text, nullable=False)
    suggested     = db.Column(db.Text, nullable=False)
    decision      = db.Column(db.String(10), nullable=False)    # accepted | dismissed
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class ActionTagDecision(db.Model):
    """
    One row per AI action-tag suggestion a clerk accepted, edited or declined on the
    check-out room screen (routes/action_tags.py). This is the memory the suggester
    learns from: lines clerks keep tagging the same way become 'learned' suggestions
    and the closest past decisions are shown to the model as examples.
    source='history' rows are back-filled from finished reports (clerk tagged by hand).
    final_* are NULL for declined rows.
    """
    __tablename__ = 'action_tag_decisions'

    id                  = db.Column(db.Integer, primary_key=True)
    inspection_id       = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), nullable=True, index=True)
    user_id             = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    room                = db.Column(db.String(255), nullable=True)
    item_name           = db.Column(db.String(255), nullable=True)
    line                = db.Column(db.Text, nullable=False)
    line_norm           = db.Column(db.String(300), nullable=False, index=True)
    suggested_action_id = db.Column(db.String(64), nullable=True)
    suggested_resp      = db.Column(db.String(100), nullable=True)
    final_action_id     = db.Column(db.String(64), nullable=True)
    final_resp          = db.Column(db.String(100), nullable=True)
    decision            = db.Column(db.String(10), nullable=False)    # accepted | edited | declined
    source              = db.Column(db.String(10), nullable=False, default='ai')   # rule | learned | ai | history
    created_at          = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class TranscriptionFillDiff(db.Model):
    """
    One row per (log entry x field) comparison between what an AI fill call
    originally produced (from _transcriptionLog, written by the mobile app)
    and what the human left in the finished report_data. Mined daily by
    backend/learning/mining.py. edit_type='unchanged' rows are the source
    material for TranscriptionGoldenFixture promotion; 'edited' rows are the
    source material for pattern mining in backend/learning/proposal.py.
    """
    __tablename__ = 'transcription_fill_diffs'

    id                = db.Column(db.Integer, primary_key=True)
    inspection_id     = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), nullable=True, index=True)
    log_entry_index   = db.Column(db.Integer, nullable=False)
    log_entry_hash    = db.Column(db.String(64), nullable=False, index=True)
    log_entry_ts      = db.Column(db.DateTime, nullable=True)
    mode              = db.Column(db.String(10), nullable=False)   # 'room' | 'instant'
    fill_fn_name      = db.Column(db.String(50), nullable=True)
    section_type      = db.Column(db.String(30), nullable=True)
    room              = db.Column(db.String(255), nullable=True)
    item_id           = db.Column(db.String(50), nullable=True)
    item_name         = db.Column(db.String(255), nullable=True)
    field             = db.Column(db.String(30), nullable=False)
    transcript_excerpt = db.Column(db.Text, nullable=True)
    ai_value          = db.Column(db.Text, nullable=True)
    final_value       = db.Column(db.Text, nullable=True)
    edit_type         = db.Column(db.String(20), nullable=False)   # unchanged | edited | deleted | unresolved
    match_confidence  = db.Column(db.String(10), default='exact')  # exact | fuzzy
    mined_at          = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (db.UniqueConstraint('inspection_id', 'log_entry_hash', name='uq_diff_entry'),)

    def to_dict(self):
        return {
            'id':                 self.id,
            'inspection_id':      self.inspection_id,
            'log_entry_index':    self.log_entry_index,
            'mode':               self.mode,
            'fill_fn_name':       self.fill_fn_name,
            'section_type':       self.section_type,
            'room':               self.room,
            'item_id':            self.item_id,
            'item_name':          self.item_name,
            'field':              self.field,
            'transcript_excerpt': self.transcript_excerpt,
            'ai_value':           self.ai_value,
            'final_value':        self.final_value,
            'edit_type':          self.edit_type,
            'match_confidence':   self.match_confidence,
            'mined_at':           self.mined_at.isoformat() if self.mined_at else None,
        }


class TranscriptionMinedInspection(db.Model):
    """
    High-water-mark ledger — one row per inspection ever mined, so the daily
    mining job only re-reads inspections whose report_data changed since
    last run instead of re-scanning everything every day.
    """
    __tablename__ = 'transcription_mined_inspections'

    id                         = db.Column(db.Integer, primary_key=True)
    inspection_id              = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'), nullable=False, unique=True)
    last_log_entry_count       = db.Column(db.Integer, default=0)
    last_inspection_updated_at = db.Column(db.DateTime, nullable=True)
    last_mined_at              = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class TranscriptionGoldenFixture(db.Model):
    """
    One row per historical fill_fn call where every field in that log entry
    was left unchanged by the human — the eval harness's replay unit for
    regression-testing prompt changes (backend/learning/eval_harness.py).
    items_snapshot_json is frozen at promotion time so later template edits
    don't retroactively change historical fixtures.
    """
    __tablename__ = 'transcription_golden_fixtures'

    id                   = db.Column(db.Integer, primary_key=True)
    source_inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), nullable=True)
    log_entry_index       = db.Column(db.Integer, nullable=False)
    fill_fn_name          = db.Column(db.String(50), nullable=False)
    section_type          = db.Column(db.String(30), nullable=True)
    room_name             = db.Column(db.String(255), nullable=True)
    transcript             = db.Column(db.Text, nullable=False)
    items_snapshot_json    = db.Column(db.Text, nullable=False)
    expected_filled_json   = db.Column(db.Text, nullable=False)
    source_diff_ids_json   = db.Column(db.Text, nullable=True)
    is_active              = db.Column(db.Boolean, default=True)
    created_at             = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class TranscriptionPromptProposal(db.Model):
    """
    One row per daily prompt-learning pipeline run's outcome — audit trail
    for opened PRs as well as regression-rejected/errored/no-pattern runs,
    so nothing the pipeline decides is silently dropped.
    """
    __tablename__ = 'transcription_prompt_proposals'

    id                     = db.Column(db.Integer, primary_key=True)
    run_date               = db.Column(db.Date, nullable=False, index=True)
    status                 = db.Column(db.String(20), nullable=False)  # opened_pr | rejected_regression | error | skipped_no_pattern
    target_function        = db.Column(db.String(50), nullable=True)
    pattern_summary        = db.Column(db.Text, nullable=True)
    old_snippet            = db.Column(db.Text, nullable=True)
    new_snippet            = db.Column(db.Text, nullable=True)
    example_diff_ids_json  = db.Column(db.Text, nullable=True)
    eval_before_json       = db.Column(db.Text, nullable=True)
    eval_after_json        = db.Column(db.Text, nullable=True)
    pr_url                 = db.Column(db.String(500), nullable=True)
    branch_name            = db.Column(db.String(200), nullable=True)
    error_message          = db.Column(db.Text, nullable=True)
    created_at              = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id':               self.id,
            'run_date':         self.run_date.isoformat() if self.run_date else None,
            'status':           self.status,
            'target_function':  self.target_function,
            'pattern_summary':  self.pattern_summary,
            'pr_url':           self.pr_url,
            'error_message':    self.error_message,
            'created_at':       self.created_at.isoformat() if self.created_at else None,
        }


class InspectionSignature(db.Model):
    """
    Stores clerk, tenant and (optionally) landlord/agent signatures for an inspection.
    In-person signatures are captured on the mobile app and synced up.
    Remote signatures arrive via a tokenised signing link emailed to the recipient.
    """
    __tablename__ = 'inspection_signatures'

    id               = db.Column(db.Integer, primary_key=True)
    inspection_id    = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'), nullable=False)
    # 'clerk' | 'tenant' | 'landlord_agent'
    role             = db.Column(db.String(30), nullable=False)
    signer_name      = db.Column(db.String(255))
    # base64-encoded PNG of the drawn signature
    signature_data   = db.Column(db.Text)
    signed_at        = db.Column(db.DateTime)
    # 'in_person' (captured on device) | 'remote' (via email link)
    method           = db.Column(db.String(20), default='in_person')
    # Remote-signing token — unique UUID, nulled after use
    token            = db.Column(db.String(64), unique=True, nullable=True)
    token_expires_at = db.Column(db.DateTime, nullable=True)
    ip_address       = db.Column(db.String(45), nullable=True)

    inspection = db.relationship('Inspection', backref=db.backref('signatures', lazy=True, cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id':            self.id,
            'inspection_id': self.inspection_id,
            'role':          self.role,
            'signer_name':   self.signer_name,
            'signed_at':     self.signed_at.isoformat() if self.signed_at else None,
            'method':        self.method,
            'has_signature': bool(self.signature_data),
        }


class SystemSetting(db.Model):
    __tablename__ = 'system_settings'

    id    = db.Column(db.Integer, primary_key=True)
    key   = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text)


class TelegramLink(db.Model):
    """1:1 mapping between a staff User and the Telegram chat they linked."""
    __tablename__ = 'telegram_links'

    id                   = db.Column(db.Integer, primary_key=True)
    user_id              = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True, index=True)
    chat_id              = db.Column(db.BigInteger, nullable=False, unique=True, index=True)
    telegram_username    = db.Column(db.String(100))
    telegram_first_name  = db.Column(db.String(100))
    linked_at            = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref=db.backref('telegram_link', uselist=False))

    def to_dict(self):
        return {
            'telegram_username':   self.telegram_username,
            'telegram_first_name': self.telegram_first_name,
            'linked_at':           self.linked_at.isoformat() if self.linked_at else None,
        }


class TelegramLinkCode(db.Model):
    """Short-lived one-time code a user sends to the bot to link their chat."""
    __tablename__ = 'telegram_link_codes'

    id         = db.Column(db.Integer, primary_key=True)
    code       = db.Column(db.String(16), nullable=False, unique=True, index=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at    = db.Column(db.DateTime, nullable=True)


class TelegramSession(db.Model):
    """DB-backed slot-filling state per chat — must not be in-process, the
    backend runs multiple Gunicorn workers so any webhook call can land on any of them."""
    __tablename__ = 'telegram_sessions'

    id                   = db.Column(db.Integer, primary_key=True)
    chat_id              = db.Column(db.BigInteger, nullable=False, unique=True, index=True)
    state                = db.Column(db.String(30), default='idle', nullable=False)  # idle | flow | lookup
    pending_tool         = db.Column(db.String(30))                                  # flow name while state == 'flow': 'create_property' | 'book_inspection'
    pending_action_json  = db.Column(db.Text)                                        # flow engine state (telegram_flows.py), JSON-encoded
    lookup_history_json  = db.Column(db.Text)                                        # /lookup conversation [{role, content}] for follow-ups
    last_update_id       = db.Column(db.BigInteger)                                  # newest Telegram update_id handled, to drop redeliveries
    updated_at           = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class TelegramPdfImport(db.Model):
    """A backdated Check In being imported from a PDF via Telegram (routes/telegram_pdf_import.py).
    Times are naive UTC."""
    __tablename__ = 'telegram_pdf_imports'

    id            = db.Column(db.Integer, primary_key=True)
    token_hash    = db.Column(db.String(64), nullable=False, unique=True, index=True)  # sha256 of the link token
    user_id       = db.Column(db.Integer, nullable=False)
    chat_id       = db.Column(db.BigInteger, nullable=False)
    property_id   = db.Column(db.Integer, nullable=False)
    conduct_date  = db.Column(db.Date, nullable=False)
    status        = db.Column(db.String(20), nullable=False, default='waiting')  # waiting | processing | saving | done | failed
    inspection_id = db.Column(db.Integer)
    expires_at    = db.Column(db.DateTime, nullable=False)
    started_at    = db.Column(db.DateTime)
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class UserUnavailability(db.Model):
    """
    A block of time a user (any role) has marked themselves unavailable.

    kind='repeating' - weekly pattern: `weekday` (0=Mon..6=Sun) plus a time range.
    kind='holiday'   - specific dates: `start_date`..`end_date` inclusive. Multi-day
                       ranges are always all-day; a single day may carry a time range.
    start_min/end_min are minutes from midnight; both NULL means all day.
    Clerks with a block covering an inspection's slot are hidden from the clerk
    pickers and shown as "Unavailable" in the Telegram booking flow.
    """
    __tablename__ = 'user_unavailability'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    kind       = db.Column(db.String(10), nullable=False)  # 'repeating' | 'holiday'
    weekday    = db.Column(db.Integer, nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    end_date   = db.Column(db.Date, nullable=True)
    start_min  = db.Column(db.Integer, nullable=True)
    end_min    = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'id': self.id, 'kind': self.kind, 'weekday': self.weekday,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'start_min': self.start_min, 'end_min': self.end_min,
        }


# ── Billing: fees, invoices and outbound email log ───────────────────────────
# Replaces the master spreadsheet's Fee/Typing/Paid columns, the Apps Script's
# per-client constants and its "sent" flag columns. Nothing client-specific is
# hard-coded: it all lives in these tables and is edited in the web app.

class ClientBillingProfile(db.Model):
    """Per-client invoicing and pre-inspection email settings (one row per client)."""
    __tablename__ = 'client_billing_profiles'

    id        = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='CASCADE'),
                          nullable=False, unique=True, index=True)

    invoice_enabled         = db.Column(db.Boolean, default=False, nullable=False)
    invoice_start_date      = db.Column(db.Date)      # go-live: jobs before this are never invoiced by InspectPro
    invoice_format          = db.Column(db.String(10), default='pdf', nullable=False)   # pdf | xlsx | both
    uplift_pct              = db.Column(db.Numeric(6, 2), default=0, nullable=False)    # e.g. 10 = +10%
    invoice_orientation     = db.Column(db.String(10))  # portrait | landscape; blank = the billing default
    invoice_recipients      = db.Column(db.Text)      # comma-separated addresses
    invoice_send_rule       = db.Column(db.String(10), default='same_day', nullable=False)  # same_day | after_1..after_7 (days after the job) | manual
    invoice_subject         = db.Column(db.String(255))
    invoice_body            = db.Column(db.Text)
    credit_note_enabled     = db.Column(db.Boolean, default=False, nullable=False)

    save_to_drive           = db.Column(db.Boolean, default=True, nullable=False)       # used only if Google is connected
    drive_folder_name       = db.Column(db.String(255))   # blank = "<client>/Invoices"

    pre_inspection_enabled    = db.Column(db.Boolean, default=False, nullable=False)
    pre_inspection_recipients = db.Column(db.Text)    # often differs from invoice_recipients
    pre_inspection_days       = db.Column(db.Integer, default=2, nullable=False)
    pre_inspection_start_date = db.Column(db.Date)    # emails are only sent on or after this day
    pre_inspection_subject    = db.Column(db.String(255))
    pre_inspection_body       = db.Column(db.Text)

    bcc            = db.Column(db.String(255))
    from_override  = db.Column(db.String(255))
    bill_to        = db.Column(db.Text)               # JSON: name, address lines, email
    rate_card_id   = db.Column(db.Integer, db.ForeignKey('rate_cards.id', ondelete='SET NULL'))   # this client's special rates
    special_rates_from = db.Column(db.Date)   # special rates only apply to jobs on or after this day; blank = all jobs

    client = db.relationship('Client', backref=db.backref('billing_profile', uselist=False, cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'client_id':                 self.client_id,
            'invoice_enabled':           self.invoice_enabled,
            'invoice_start_date':        self.invoice_start_date.isoformat() if self.invoice_start_date else None,
            'invoice_format':            self.invoice_format,
            'invoice_orientation':       self.invoice_orientation or '',
            'uplift_pct':                float(self.uplift_pct or 0),
            'invoice_recipients':        self.invoice_recipients or '',
            'invoice_send_rule':         self.invoice_send_rule,
            'invoice_subject':           self.invoice_subject,
            'invoice_body':              self.invoice_body,
            'credit_note_enabled':       self.credit_note_enabled,
            'save_to_drive':             self.save_to_drive,
            'drive_folder_name':         self.drive_folder_name,
            'pre_inspection_enabled':    self.pre_inspection_enabled,
            'pre_inspection_recipients': self.pre_inspection_recipients or '',
            'pre_inspection_days':       self.pre_inspection_days,
            'pre_inspection_start_date': self.pre_inspection_start_date.isoformat() if self.pre_inspection_start_date else None,
            'pre_inspection_subject':    self.pre_inspection_subject,
            'pre_inspection_body':       self.pre_inspection_body,
            'bcc':                       self.bcc,
            'from_override':             self.from_override,
            'bill_to':                   json.loads(self.bill_to) if self.bill_to else None,
            'rate_card_id':              self.rate_card_id,
            'special_rates_from':        self.special_rates_from.isoformat() if self.special_rates_from else None,
        }


class RateCard(db.Model):
    """A fee table. The default card is what the sheet's `data` tab held."""
    __tablename__ = 'rate_cards'

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(100), nullable=False)
    kind       = db.Column(db.String(10), default='customer', nullable=False)   # customer | clerk
    is_default = db.Column(db.Boolean, default=False, nullable=False)

    lines = db.relationship('RateCardLine', backref='card', lazy=True, cascade='all, delete-orphan')


class RateCardLine(db.Model):
    __tablename__ = 'rate_card_lines'
    __table_args__ = (db.UniqueConstraint('rate_card_id', 'job', 'size', name='uq_rate_line'),)

    id           = db.Column(db.Integer, primary_key=True)
    rate_card_id = db.Column(db.Integer, db.ForeignKey('rate_cards.id', ondelete='CASCADE'), nullable=False, index=True)
    job          = db.Column(db.String(60), nullable=False)    # job label, e.g. "Inventory & Check In"
    size         = db.Column(db.String(10), nullable=False)    # "Studio", "0".."8"
    fee          = db.Column(db.Numeric(10, 2), nullable=False, default=0)


class InspectionBilling(db.Model):
    """Money fields for one job (the sheet's Fee and Typing columns)."""
    __tablename__ = 'inspection_billing'

    id            = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'),
                              nullable=False, unique=True, index=True)
    fee           = db.Column(db.Numeric(10, 2))        # null = work it out from the rate card
    typing_fee    = db.Column(db.Numeric(10, 2))
    fee_source    = db.Column(db.String(10), default='rate_card', nullable=False)   # rate_card | manual
    paid_at       = db.Column(db.DateTime)
    excluded      = db.Column(db.Boolean, default=False, nullable=False)   # a test or non-job: left out of Finance entirely
    additional_clerk_fee = db.Column(db.Numeric(10, 2))   # a set amount paid to the clerk on top of their normal pay for this job
    additional_fee = db.Column(db.Numeric(10, 2))     # extra charged on top of the job's fee (distance, above and beyond): invoiced inside the one amount
    invoice_sent  = db.Column(db.Boolean, default=False, nullable=False)   # the sheet's "Invoice Generated?": marked by hand or by the app


class Invoice(db.Model):
    __tablename__ = 'invoices'

    id            = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='CASCADE'),
                              nullable=False, unique=True, index=True)
    client_id     = db.Column(db.Integer, db.ForeignKey('clients.id'), index=True)
    number        = db.Column(db.String(100), nullable=False)
    job_label     = db.Column(db.String(100))
    address       = db.Column(db.Text)
    net           = db.Column(db.Numeric(10, 2), nullable=False)
    uplift_pct    = db.Column(db.Numeric(6, 2), default=0, nullable=False)
    total         = db.Column(db.Numeric(10, 2), nullable=False)
    invoice_date  = db.Column(db.Date, nullable=False)
    due_date      = db.Column(db.Date)
    status        = db.Column(db.String(12), default='generated', nullable=False)  # generated|sent|paid|void
    file_key      = db.Column(db.String(255))           # stored copy (S3 key) of the PDF
    xlsx_key      = db.Column(db.String(255))
    drive_file_id = db.Column(db.String(128))
    generated_at  = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    sent_at       = db.Column(db.DateTime)


class EmailLog(db.Model):
    """Every outbound client email, whichever provider sent it. Replaces the X/Y flag columns."""
    __tablename__ = 'email_log'

    id            = db.Column(db.Integer, primary_key=True)
    kind          = db.Column(db.String(30), nullable=False, index=True)   # invoice | pre_inspection | report | statement ...
    inspection_id = db.Column(db.Integer, db.ForeignKey('inspections.id', ondelete='SET NULL'), index=True)
    invoice_id    = db.Column(db.Integer, db.ForeignKey('invoices.id', ondelete='SET NULL'))
    to_addrs      = db.Column(db.Text)
    from_addr     = db.Column(db.String(255))
    subject       = db.Column(db.String(255))
    provider      = db.Column(db.String(20))
    provider_id   = db.Column(db.String(100))
    status        = db.Column(db.String(12), nullable=False)               # sent | failed | dry_run
    error         = db.Column(db.Text)
    created_at    = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)


class ClerkTariffRule(db.Model):
    """How much a clerk is paid for a job. Blank scope fields mean "any".

    Applies to whoever did the job (clerk, manager or admin). The most specific matching
    rule wins (person > role > client > job type > bedrooms); see services/clerk_pay.py."""
    __tablename__ = 'clerk_tariff_rules'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), index=True)
    role       = db.Column(db.String(20))
    client_id  = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='CASCADE'))
    job        = db.Column(db.String(60))
    min_beds   = db.Column(db.Integer)
    max_beds   = db.Column(db.Integer)
    method     = db.Column(db.String(10), nullable=False)    # fixed | percent | fee_minus
    amount     = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    note       = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {'id': self.id, 'user_id': self.user_id, 'role': self.role, 'client_id': self.client_id,
                'job': self.job, 'min_beds': self.min_beds, 'max_beds': self.max_beds,
                'method': self.method, 'amount': float(self.amount or 0), 'note': self.note}


class HistoricalJob(db.Model):
    """A job from before InspectPro (or never created in it), kept as financial history.

    Imported once from the master spreadsheet's year tabs. It has no inspection or report behind it:
    it is only the sheet's Client / Clerk / Date / Ref / Address / Job / Size / Fee / Typing / Paid."""
    __tablename__ = 'historical_jobs'

    id          = db.Column(db.Integer, primary_key=True)
    source_key  = db.Column(db.String(400), nullable=False, unique=True, index=True)   # what makes a sheet row "the same" on re-import
    source_tab  = db.Column(db.String(10))
    source_row  = db.Column(db.Integer)
    client_id   = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='SET NULL'), index=True)
    client_name = db.Column(db.String(255))             # the sheet's wording, kept even when no client matches
    clerk_id    = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'), index=True)
    clerk_name  = db.Column(db.String(100))
    job_date    = db.Column(db.Date, index=True)
    reference   = db.Column(db.String(100))
    address     = db.Column(db.Text)
    job         = db.Column(db.String(100))             # the invoice wording this maps to, e.g. "Check Out"
    job_text    = db.Column(db.String(100))             # exactly what the sheet said
    size        = db.Column(db.String(10))              # "Studio", "1", "2" ...
    fee         = db.Column(db.Numeric(10, 2))          # null = work it out from the rate card
    typing_fee  = db.Column(db.Numeric(10, 2))
    paid        = db.Column(db.Boolean, default=False, nullable=False)
    paid_at     = db.Column(db.DateTime)
    invoice_sent = db.Column(db.Boolean, default=False, nullable=False)
    imported_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
