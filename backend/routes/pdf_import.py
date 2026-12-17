"""
pdf_import.py — Parse a PDF inspection report with Claude.

Architecture: background thread + polling.
  POST /pdf-import  — accepts the PDF, starts a daemon thread, returns {job_id} immediately
                      (completes in < 1 second — immune to gunicorn worker timeouts)
  GET  /pdf-import-status/<job_id> — returns {status: processing|done|error, result?, error?, progress?}

The daemon thread calls Anthropic (no time pressure) and writes the result to a temp file.
Both gunicorn workers share the same filesystem, so any worker can serve the status poll.

Large PDF strategy:
  - Under CHUNK_THRESHOLD chars → single call with max_tokens=8192
  - Over threshold → split at room boundaries into chunks, process each separately,
    merge results server-side. This avoids JSON truncation for large inventories.
"""

import os
import io
import re
import json
import uuid
import base64
import threading
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required

pdf_import_bp = Blueprint('pdf_import', __name__)

JOBS_DIR = '/tmp/pdf_import_jobs'
os.makedirs(JOBS_DIR, exist_ok=True)

MIN_TEXT_CHARS    = 500
CHUNK_THRESHOLD   = 14_000  # chars — above this we chunk
MAX_CHUNK_CHARS   = 5_000   # target chars per chunk (smaller → less JSON output needed per call)
MAX_TOKENS_SINGLE = 16384   # generous ceiling for single calls
MAX_TOKENS_CHUNK  = 8192    # per-chunk ceiling — full model output capacity
MIN_IMAGE_PX      = 100     # skip images smaller than 100 px in either dimension
MAX_IMAGES_TOTAL  = 500     # hard cap to avoid runaway S3 uploads (a full 14-section inventory has ~270)

# Scanned/flattened-page fallback — see _rasterize_page_fallback.
MIN_PAGE_TEXT_CHARS_FALLBACK = 40    # per-page (not whole-document like MIN_TEXT_CHARS) —
                                      # below this a page is treated as having no real text layer
FALLBACK_RENDER_DPI          = 150   # render resolution for the whole-page fallback photo

# Headings that indicate fixed/admin sections of a UK inventory report (not rooms).
# Images on pages whose first visible heading matches this pattern should NOT be
# assigned to any room — they go to the overview fallback.
_FIXED_SECTION_HEADING_RE = re.compile(
    r'^(keys?\b|keys?\s*(issued|handed|received|given|schedule)?'
    r'|utility\s+meter|meter\s+read|gas\s+meter|electricity\s+meter|electric'
    r'|water\s+meter|sub[- ]?meter|communal\s+meter'
    r'|cleaning\s*(summary|report|schedule|notes?)?'
    r'|condition\s+summary|overall\s+condition'
    r'|smoke|carbon|alarm|fire\s+door|health\s*(and|&)?\s*safety'
    r'|check[- ]?out\s+(summary|notes?)?'
    r'|schedule\s+of\s+condition)\s*$',
    re.IGNORECASE,
)

# Patterns used to extract photo reference numbers from PDF text near images.
# The X.Y format (e.g. "Ref #1.4") is tried first — it encodes room index (X)
# and item index (Y) directly and is used by L&M Inventories reports.
_REF_RE = re.compile(
    r'(?i)\bref(?:erence)?[\s._#:\-]*(\d+\.\d+)\b'  # "Ref #1.4" → "1.4"  (highest priority)
    r'|\bphoto[\s._#:\-]*(\d+)\b'
    r'|\bphot[\s._#:\-]*(\d+)\b'
    r'|\bref(?:erence)?[\s._#:\-]*(\d+)\b'
    r'|\bfig(?:ure)?[\s._#:\-]*(\d+)\b'
    r'|\bpic(?:ture)?[\s._#:\-]*(\d+)\b'
    r'|\bimg[\s._#:\-]*(\d+)\b'
    r'|^\s*(\d{1,3})\s*$',
)

# Room-like headings used to detect section boundaries in UK inventory reports.
# Intentionally loose at the end ([\s\d/&,.-]*\w*$) to catch compound names like
# "ENTRANCE/HALLWAY", "LOUNGE/DINER", "BEDROOM 2 (REAR)", "BATHROOM & EN SUITE".
_ROOM_HEADER_RE = re.compile(
    r'^(?:HALLWAY|HALL|ENTRANCE|RECEPTION|LOUNGE|LIVING\s*ROOM|SITTING\s*ROOM|'
    r'KITCHEN|KITCHEN[/ ]*DINER|DINING\s*ROOM|BEDROOM|MASTER\s*BEDROOM|SPARE\s*BEDROOM|'
    r'SECOND\s*BEDROOM|THIRD\s*BEDROOM|DOUBLE\s*BEDROOM|SINGLE\s*BEDROOM|'
    r'BATHROOM|BATHROOM\s*\d|EN[- ]?SUITE|WC|TOILET|CLOAKROOM|LANDING|STAIRS?|'
    r'STAIRCASE|GARAGE|UTILITY\s*ROOM|STUDY|OFFICE|CONSERVATORY|GARDEN|LOFT|'
    r'CELLAR|BASEMENT|STORAGE|CUPBOARD|PORCH|LOBBY|OPEN\s*PLAN|HALLWAY\s*/|'
    r'ENTRANCE\s*/|CORRIDOR|TERRACE|BALCONY|ANNEX|ANNEX|ROOM)[\s\d/&(,.-]*\w*\s*\)?$',
    re.IGNORECASE,
)


def _page_lines(page):
    """Return [(fitz.Rect, text, is_bold)] — one entry per text LINE, spans joined.

    Some PDF writers split a line into many spans ("Ref", " ", "#8" or "8.", " ENTRANCE",
    "&", "HALLWAY"), so span-by-span matching never sees a whole caption or heading.
    """
    try:
        import fitz
        out = []
        for block in page.get_text('dict').get('blocks', []):
            if block.get('type') != 0:
                continue
            for line in block.get('lines', []):
                spans = [sp for sp in line.get('spans', []) if sp.get('text', '').strip()]
                if not spans:
                    continue
                txt = re.sub(r'\s+', ' ', ''.join(sp['text'] for sp in line['spans'])).strip()
                if not txt:
                    continue
                bold = any((bool(sp.get('flags', 0) & 16) or 'bold' in sp.get('font', '').lower())
                           for sp in spans)
                out.append((fitz.Rect(line['bbox']), txt, bold))
        return out
    except Exception:
        return []


def _page_text_spans(page):
    """(fitz.Rect, text) for every text line on the page (see _page_lines)."""
    return [(r, t) for r, t, _ in _page_lines(page)]


def _ref_from_text(txt):
    m = _REF_RE.search(txt)
    if not m:
        return None
    num = next(g for g in m.groups() if g is not None)
    return num.lstrip('0') or '0'


def _extract_image_ref(page, xref, text_spans, margin=70):
    """
    Find the photo reference ("Ref #8.1" → '8.1') belonging to the image at xref.

    Captions sit directly under their photo, so the nearest matching line below the image
    (and horizontally within it) wins; then one above it. Only if neither exists does it
    fall back to anything within `margin` points — which can pick up a neighbour's caption.
    """
    try:
        img_rects = page.get_image_rects(xref)
        if not img_rects:
            return None
        ir = img_rects[0]
        best = None   # (distance, ref)
        for span_rect, txt in text_spans:
            ref = _ref_from_text(txt)
            if not ref:
                continue
            cx = (span_rect.x0 + span_rect.x1) / 2
            if not (ir.x0 - 6 <= cx <= ir.x1 + 6):
                continue
            below = span_rect.y0 - ir.y1
            above = ir.y0 - span_rect.y1
            if -4 <= below <= 40:
                dist = max(below, 0)
            elif -4 <= above <= 40:
                dist = 100 + max(above, 0)
            else:
                continue
            if best is None or dist < best[0]:
                best = (dist, ref)
        if best:
            return best[1]
        for span_rect, txt in text_spans:
            h_overlap = span_rect.x0 < ir.x1 + margin and span_rect.x1 > ir.x0 - margin
            v_near    = (ir.y0 - margin) < span_rect.y1 and span_rect.y0 < (ir.y1 + margin)
            if h_overlap and v_near:
                ref = _ref_from_text(txt)
                if ref:
                    return ref
    except Exception:
        pass
    return None


# "8. ENTRANCE & HALLWAY (CONT.)" → "ENTRANCE & HALLWAY": drop the section number and the
# continuation marker so a heading compares equal to the room's own name.
_HEADING_NUM_RE  = re.compile(r'^\d{1,3}\.\s*(?=[A-Za-z(])')
_HEADING_CONT_RE = re.compile(r"\s*\(?\s*cont(?:inued|\.|'?d)?\s*\.?\s*\)?\s*$", re.I)


def _heading_text(txt):
    t = _HEADING_NUM_RE.sub('', (txt or '').strip())
    return _HEADING_CONT_RE.sub('', t).strip()


PROMPT_TEMPLATE = """You are extracting structured data from a UK property inspection report (inventory or check-in) for a Check Out system.

Template structure to match against:
__TEMPLATE_STRUCTURE__

═══════════════════════════════════════
GOLDEN RULE — COPY & FORMAT
═══════════════════════════════════════
Copy text from the PDF VERBATIM into description and condition fields.
• Do NOT summarise, paraphrase, abbreviate, or reformat the content itself.
• Do NOT merge sentences or remove any words.
• Capitalise the first letter of each line; convert ALL-CAPS PDF text to Sentence case
  (e.g. "WHITE PAINTED PANEL DOOR" → "White painted panel door").
• Preserve already-mixed-case text verbatim (e.g. "uPVC" stays "uPVC").
• Preserve every detail exactly as written — this is a legal document.

═══════════════════════════════════════
LINE BREAKS
═══════════════════════════════════════
• Each physically distinct element gets its own line using \\n within the description string.
• Example: "White painted panel door\\nWhite painted door frame" (two separate physical elements).
• Comma-separated lists of DIFFERENT physical elements → split to \\n.
• But: "white painted, smooth finish" describing ONE element stays on one line.
• If the PDF spans multiple lines for one item, join them with \\n.

═══════════════════════════════════════
CONDITION IDENTIFICATION
═══════════════════════════════════════
These words signal CONDITION — split the text at the first condition word:
  everything before → description; everything from that word onwards → condition.

Condition signal words:
  In good order / good order / in fair order / in poor order / as new / as found / as inventory
  Scuff / scratch / mark / chip / crack / dent / stain / burn / peel / flake / warp
  Loose / tight / sticky / missing / broken / damaged / worn / fading / discoloured / mouldy
  Slight / minor / moderate / heavy / severe / light [defect word]
  Tested / working / not working
  Good clean condition / good condition / fair condition / poor condition

Examples:
  "White painted panel door. Good clean condition." → description: "White painted panel door", condition: "Good clean condition"
  "Carpet, beige twist pile. Minor wear to threshold." → description: "Carpet, beige twist pile", condition: "Minor wear to threshold"

═══════════════════════════════════════
COMPOUND ITEM SPLITTING
═══════════════════════════════════════
Many PDF reports use ONE heading for content that maps to MULTIPLE template items.
When you see a compound PDF heading, check the template for separate matching items and split:

  "Door/Frame/Fittings" or "Door, Frame & Fittings"
    → "Door & Frame" (panel + frame content) + "Door Fittings" (handles, locks, latches, hinges)

  "Walls & Ceiling" or "Walls/Ceiling"
    → "Walls" (wall surfaces) + "Ceiling" (ceiling surface)

  "Windows/Frame/Fittings" or "Window, Frame & Fittings"
    → "Windows" or "Window" (glazing, glass) + "Window Fittings" (handles, stays, locks, restrictors)

  "Floor/Skirting" or "Floor & Skirting"
    → "Floor" (floor covering) + "Skirting Board" or "Skirting" (skirting boards)

  "Light/Fittings" or "Light Fittings"
    → "Light Fittings" (single item — do NOT split unless template has distinct items)

Rule: If the template has only ONE matching item for a compound heading, do NOT split — put everything in that one item.
Rule: If the template has MULTIPLE matching items, distribute the relevant content to each.

═══════════════════════════════════════
MATCHING ALGORITHM — READ THIS CAREFULLY
═══════════════════════════════════════
Process the PDF line by line, for each room section:

1. Try to match the line to a template item label (case-insensitive, partial match OK).
   → If it matches: this line's data goes into that template item (label, description, condition).
      Remember this as the "current parent item".

2. If the line does NOT match any template item label:
   → It is a SUB-ITEM of the current parent item.
   → Add it to "_subs" on the current parent item.
   → Do NOT create a new top-level item for it.

3. Common sub-item patterns — these are ALWAYS sub-items, never top-level items:
   • "Contents - Bedside Table: Oak veneer / In good order"
     → parent = "Contents", sub = { description: "Bedside Table: Oak veneer", condition: "In good order" }
   • "Contents: Wardrobe — white gloss" followed by "In good order"
     → parent = "Contents", sub = { description: "Wardrobe — white gloss", condition: "In good order" }
   • Any line prefixed with the parent item name and a dash, colon, or slash

4. If NO template is provided (template says "No template"), infer structure from the PDF rooms/items directly — but still apply the sub-item rules above.

═══════════════════════════════════════
FIELD RULES
═══════════════════════════════════════
- label: EXACT label from the template where matched; otherwise use the PDF heading text, sentence-cased
- description: Verbatim from PDF, sentence-cased, multi-line elements joined with \\n. Empty string if not present.
- condition: Verbatim from PDF, sentence-cased (CHECK IN column only — ignore Check Out). Empty string if not present.
- _subs: Array present only when the item has sub-items. Each sub-item has only "description" and "condition" (both verbatim, sentence-cased).

═══════════════════════════════════════
FIXED SECTIONS
═══════════════════════════════════════
Extract ALL of these if present in the PDF. Copy all text verbatim (sentence-cased).
- condition_summary: overall condition notes → [{ "name": "...", "condition": "..." }]
- cleaning_summary: cleanliness notes → [{ "name": "...", "cleanliness": "...", "cleanlinessNotes": "" }]
- keys: key types and quantities handed over → [{ "name": "key type", "description": "quantity and cut type, e.g. 2 x Yale" }]
- meter_readings: gas/electric/water meter readings — SPLIT into three fields:
    • name: type of meter only (e.g. "Gas Meter", "Electricity Meter", "Water Meter")
    • locationSerial: WHERE the meter is located AND its serial number (e.g. "Under stairs cupboard\nSerial No: 1234567") — DO NOT put the reading here
    • reading: ONLY the numeric reading with unit (e.g. "12345.67 m³") — nothing else
  → [{ "name": "Gas Meter", "locationSerial": "...", "reading": "..." }]
- smoke_alarms: smoke alarm / carbon monoxide detector entries → [{ "name": "alarm location or type", "answer": "Present/Working/Tested/Yes/No", "notes": "any additional info" }]
- health_safety: health & safety checks → [{ "name": "check name", "answer": "Yes/No/N/A/Pass/Fail", "notes": "" }]
- fire_door_safety: fire door safety checks → [{ "name": "door or check type", "answer": "Yes/No/Pass/Fail", "notes": "" }]

Return ONLY valid JSON — no markdown, no explanation:
{
  "rooms": [
    {
      "name": "Lounge",
      "items": [
        {
          "label": "Door & Frame",
          "description": "White painted solid panel door\\nWhite painted door frame",
          "condition": "Good clean condition throughout"
        },
        {
          "label": "Door Fittings",
          "description": "Chrome lever handle\\nChrome hinges x3",
          "condition": "Good order"
        },
        {
          "label": "Contents",
          "description": "",
          "condition": "",
          "_subs": [
            { "description": "Bedside table — oak veneer with single drawer", "condition": "Good order, minor surface scratch to top" },
            { "description": "Wardrobe — white gloss, double door with hanging rail", "condition": "Good clean condition" }
          ]
        }
      ]
    }
  ],
  "fixedSections": {
    "condition_summary": [{ "name": "General Condition", "condition": "Good overall condition throughout" }],
    "cleaning_summary": [{ "name": "General Cleanliness", "cleanliness": "Professionally Cleaned", "cleanlinessNotes": "" }],
    "keys": [{ "name": "Front Door Key", "description": "2 x Yale, 1 x Deadlock" }],
    "meter_readings": [{ "name": "Gas Meter", "locationSerial": "Under stairs cupboard\nSerial No: 1234567", "reading": "12345.67 m³" }],
    "smoke_alarms": [{ "name": "Living Room Smoke Alarm", "answer": "Present and tested", "notes": "" }],
    "health_safety": [{ "name": "EICR Certificate", "answer": "Yes", "notes": "" }],
    "fire_door_safety": [{ "name": "Front Door", "answer": "Pass", "notes": "" }]
  }
}"""

CHUNK_PROMPT_TEMPLATE = """You are extracting structured data from a SECTION of a UK property inspection report (inventory or check-in).
This is one chunk of a larger document — extract every room and item you can find in this section.

Template structure (for label matching):
__TEMPLATE_STRUCTURE__

═══════════════════════════════════════
GOLDEN RULE — COPY & FORMAT
═══════════════════════════════════════
Copy text from the PDF VERBATIM into description and condition fields.
• Do NOT summarise, paraphrase, abbreviate, or reformat the content itself.
• Do NOT merge sentences or remove any words.
• Capitalise the first letter of each line; convert ALL-CAPS PDF text to Sentence case
  (e.g. "WHITE PAINTED PANEL DOOR" → "White painted panel door").
• Preserve already-mixed-case text verbatim (e.g. "uPVC" stays "uPVC").
• Preserve every detail exactly as written — this is a legal document.

═══════════════════════════════════════
LINE BREAKS
═══════════════════════════════════════
• Each physically distinct element gets its own line using \\n within the description string.
• Example: "White painted panel door\\nWhite painted door frame" (two separate physical elements).
• Comma-separated lists of DIFFERENT physical elements → split to \\n.
• But: "white painted, smooth finish" describing ONE element stays on one line.

═══════════════════════════════════════
CONDITION IDENTIFICATION
═══════════════════════════════════════
Split text at the first condition signal word:
  everything before → description; everything from that word onwards → condition.

Condition signal words:
  In good order / good order / in fair order / in poor order / as new / as found / as inventory
  Scuff / scratch / mark / chip / crack / dent / stain / burn / peel / flake / warp
  Loose / tight / sticky / missing / broken / damaged / worn / fading / discoloured / mouldy
  Slight / minor / moderate / heavy / severe / light [defect word]
  Tested / working / not working / good clean condition / good condition / fair condition / poor condition

═══════════════════════════════════════
COMPOUND ITEM SPLITTING
═══════════════════════════════════════
When you see a compound PDF heading, check the template for separate matching items and split:

  "Door/Frame/Fittings" or "Door, Frame & Fittings"
    → "Door & Frame" (panel + frame) + "Door Fittings" (handles, locks, latches)
  "Walls & Ceiling" or "Walls/Ceiling"
    → "Walls" (wall surfaces) + "Ceiling" (ceiling surface)
  "Windows/Frame/Fittings"
    → "Windows" (glazing) + "Window Fittings" (handles, stays, locks)
  "Floor/Skirting" or "Floor & Skirting"
    → "Floor" (floor covering) + "Skirting Board" (skirting boards)

If the template has only ONE matching item for a compound heading — do NOT split, put everything there.

═══════════════════════════════════════
HOW TO IDENTIFY ROOMS AND ITEMS
═══════════════════════════════════════
Room headings are typically short, standalone lines like:
  ENTRANCE HALL, LOUNGE, KITCHEN, BEDROOM 1, BATHROOM, EN-SUITE, LANDING, etc.
After a room heading, each distinct line or pair of lines is an ITEM within that room.

CONTINUATION HEADINGS: If a room heading ends with "(cont.)", "(cont'd)", "(continued)",
"— cont.", or similar, it is a continuation of the same room from a previous page.
Strip the continuation suffix and use the bare room name.
  "Kitchen (cont.)" → name: "Kitchen"
  "Bedroom 1 — continued" → name: "Bedroom 1"
Items under a continuation heading belong to the same room as items before it.

For each item:
- label: the item heading, sentence-cased (e.g. "Door & Frame", "Walls & Ceiling", "Floor", "Contents")
- description: text describing the item (material, colour, type) — verbatim, sentence-cased, multi-element → \\n
- condition: condition text from the CHECK IN column — verbatim, sentence-cased (ignore Check Out column)
- _subs: if the item has sub-entries listed beneath it (e.g. individual contents items), put each as { description, condition }

If a line starts with the parent item name followed by a dash, colon, or slash, it is a sub-item:
  "Contents - Bedside Table: Oak veneer / In good order"
  → parent = "Contents", sub = { description: "Bedside table — oak veneer", condition: "In good order" }

═══════════════════════════════════════
FIXED SECTIONS
═══════════════════════════════════════
If you see any of these sections in the text, extract them too. Use empty arrays [] for any not present.
- condition_summary: overall condition notes → [{ "name": "...", "condition": "..." }]
- cleaning_summary: cleanliness notes → [{ "name": "...", "cleanliness": "...", "cleanlinessNotes": "" }]
- keys: keys handed over → [{ "name": "key type", "description": "quantity and cut, e.g. 2 x Yale" }]
- meter_readings: gas/electric/water readings — SPLIT each into three fields:
    • name: type of meter only (e.g. "Gas Meter")
    • locationSerial: location + serial number — NOT the reading
    • reading: the numeric reading + unit ONLY
  → [{ "name": "Gas Meter", "locationSerial": "Under stairs\nSerial No: 1234567", "reading": "12345.67 m³" }]
- smoke_alarms: smoke/CO alarms → [{ "name": "location or type", "answer": "Present/Working/Yes/No", "notes": "" }]
- health_safety: health & safety checks → [{ "name": "check name", "answer": "Yes/No/N/A", "notes": "" }]
- fire_door_safety: fire door checks → [{ "name": "door type", "answer": "Pass/Fail/Yes/No", "notes": "" }]

Return ONLY valid JSON — no markdown, no explanation, no trailing text:
{
  "rooms": [
    {
      "name": "Entrance Hall",
      "items": [
        { "label": "Door & Frame", "description": "White painted solid panel door\\nWhite painted door frame", "condition": "Good clean condition" },
        { "label": "Door Fittings", "description": "Chrome lever handle\\nChrome hinges x3", "condition": "Good order" },
        { "label": "Walls & Ceiling", "description": "Painted white throughout\\nSmooth plaster ceiling", "condition": "Good order, minor scuff to wall near door" },
        { "label": "Contents", "description": "", "condition": "",
          "_subs": [
            { "description": "Coat hooks x4 — chrome", "condition": "Good order" }
          ]
        }
      ]
    }
  ],
  "fixedSections": {
    "condition_summary": [],
    "cleaning_summary": [],
    "keys": [],
    "meter_readings": [],
    "smoke_alarms": [],
    "health_safety": [],
    "fire_door_safety": []
  }
}

PDF TEXT SECTION:
__CHUNK_TEXT__"""


# ── Job file helpers ──────────────────────────────────────────────────────────

def _job_path(job_id):
    return os.path.join(JOBS_DIR, job_id + '.json')

def _write_job(job_id, data):
    with open(_job_path(job_id), 'w') as f:
        json.dump(data, f)

def _read_job(job_id):
    path = _job_path(job_id)
    if not os.path.exists(path):
        return None
    with open(path, 'r') as f:
        return json.load(f)

def _delete_job(job_id):
    try:
        os.remove(_job_path(job_id))
    except OSError:
        pass


# ── PDF text extraction ───────────────────────────────────────────────────────

def _extract_pdf_text_by_page(raw_bytes):
    """Returns {page_num (0-based): text} using pdfplumber."""
    try:
        import pdfplumber
        page_texts = {}
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            for i, page in enumerate(pdf.pages):
                t = page.extract_text(x_tolerance=3, y_tolerance=3)
                if t:
                    page_texts[i] = t
        return page_texts
    except Exception as e:
        print('[pdf-import] pdfplumber failed: ' + str(e))
        return {}


def _extract_pdf_text(raw_bytes):
    page_texts = _extract_pdf_text_by_page(raw_bytes)
    return '\n'.join(page_texts[i] for i in sorted(page_texts))


# ── PDF image extraction ──────────────────────────────────────────────────────

def _rasterize_page_fallback(page, page_num, prefix):
    """
    Render a full page to a JPEG and upload it as a single synthetic photo
    entry. Used when a page has no usable embedded images and no extracted
    text — the signature of a scanned/photographed/flattened legacy inventory
    page, where photos exist visually but not as extractable image XObjects
    (or the embedded image failed to decode).

    The returned entry is shaped identically to a normal extracted-image
    entry (ref=None, y=None) so it flows through the existing
    _map_images_to_rooms page-order heuristic unchanged: ref=None skips the
    "Ref #X.Y" direct-assignment pass, and y=None hits the existing
    "assign to current_room" branch rather than trying to compare against
    room-heading y-coordinates on the page.

    Never raises — extraction must degrade gracefully like the rest of this
    file. Returns None on any failure.
    """
    try:
        from utils.s3 import upload_bytes, new_key
        pix = page.get_pixmap(dpi=FALLBACK_RENDER_DPI)
        try:
            img_bytes = pix.tobytes('jpg')
            ext, ctype = 'jpg', 'image/jpeg'
        except Exception:
            # Some PyMuPDF builds/pixmap modes don't support JPEG encoding
            # (e.g. images with an alpha channel) — PNG always works.
            img_bytes = pix.tobytes('png')
            ext, ctype = 'png', 'image/png'
        key = new_key(prefix, ext)
        url = upload_bytes(img_bytes, key, ctype)
        print(f'[pdf-import] page {page_num}: no text/embedded images — '
              f'rasterized whole page as fallback photo ({pix.width}x{pix.height}px)')
        return {'url': url, 'ref': None, 'y': None, 'page': page_num}
    except Exception as e:
        print(f'[pdf-import] page {page_num} rasterize-fallback failed: {e}')
        return None


def _photo_order(e):
    """Reading order on the page: row by row (photos in a row can differ by a point or two
    in y), left to right."""
    return (e.get('page') or 0, round((e.get('y') or 0.0) / 8), e.get('x') or 0.0)


def _extract_pdf_images(raw_bytes, job_id, page_texts=None):
    """
    Extract embedded images from a PDF and upload to S3.

    Returns:
      page_images : {page_num (0-based): [{'url': str, 'ref': str|None}, ...]}
      cover_photo : str | None  — URL of the property overview / cover photo

    Logo / decorative image filtering:
      • Images that appear on 3+ pages (e.g. repeated header logos) are skipped.
      • Images with a transparent soft mask (smask > 0) are skipped — most agent
        logos are PNG-with-transparency; real property photos are opaque JPEGs.
      • Images with extreme aspect ratios (>5:1 or <1:5) are skipped.

    Cover photo identification:
      The first sufficiently large opaque image on page 0 is treated as the
      property / cover photo and returned separately (not added to page_images).
      An image covering ~the whole page (a full-page scan/bleed) is never
      chosen as the cover photo — it's not a discrete property shot.

    Scanned/flattened-page fallback:
      page_texts (optional, {page_num: text} from pdfplumber) lets this
      function detect pages with no real text layer. If such a page also has
      no embedded image that survives the filters above, the whole page is
      rasterized and uploaded as a single fallback photo — see
      _rasterize_page_fallback. Pages where normal extraction already found
      images are never rasterized, so working PDFs are unaffected.
    """
    try:
        from utils.s3 import is_configured, upload_bytes, new_key
        if not is_configured():
            return {}, None
    except Exception:
        return {}, None

    try:
        import fitz  # PyMuPDF
    except ImportError:
        print('[pdf-import] PyMuPDF not installed — skipping image extraction')
        return {}, None

    page_images = {}
    cover_photo = None
    seen_xrefs  = set()
    total       = 0
    prefix      = f'pdf-import/{job_id}'

    try:
        doc = fitz.open(stream=raw_bytes, filetype='pdf')

        # Pre-scan: count how many pages each image xref appears on.
        # xrefs seen on 3+ pages are repeated elements (headers, logos) — skip them.
        xref_page_count: dict = {}
        for pn in range(len(doc)):
            for im in doc[pn].get_images():
                xref_page_count[im[0]] = xref_page_count.get(im[0], 0) + 1

        for page_num in range(len(doc)):
            if total >= MAX_IMAGES_TOTAL:
                break
            page          = doc[page_num]
            img_list      = page.get_images(full=True)
            text_spans    = _page_text_spans(page)
            entries       = []
            page_had_image = False   # true once ANY image is successfully extracted
                                      # on this page — even if diverted to cover_photo
                                      # rather than added to entries (see below)
            for img in img_list:
                if total >= MAX_IMAGES_TOTAL:
                    break
                xref  = img[0]
                smask = img[1]   # soft-mask xref; > 0 means the image has transparency
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)

                # Skip repeated elements (logos on every page header/footer)
                if xref_page_count.get(xref, 1) >= 3:
                    continue

                # Skip transparent images — agent logos are almost always PNG-with-alpha;
                # real room / property photos are typically opaque JPEGs.
                if smask > 0:
                    continue

                try:
                    base_image = doc.extract_image(xref)
                    w = base_image.get('width',  0)
                    h = base_image.get('height', 0)
                    if w < MIN_IMAGE_PX or h < MIN_IMAGE_PX:
                        continue

                    # Skip extreme aspect ratios (banner logos, thin decorative elements)
                    aspect = w / h if h > 0 else 1.0
                    if aspect > 5.0 or aspect < 0.2:
                        continue

                    img_bytes = base_image['image']
                    ext       = base_image.get('ext', 'jpeg')
                    ctype     = 'image/jpeg' if ext in ('jpeg', 'jpg') else f'image/{ext}'
                    key       = new_key(prefix, ext)
                    url       = upload_bytes(img_bytes, key, ctype)
                    total    += 1
                    page_had_image = True

                    img_y = None
                    img_x = None
                    is_full_page = False
                    try:
                        ir_list = page.get_image_rects(xref)
                        if ir_list:
                            ir = ir_list[0]
                            img_y = ir.y0
                            img_x = ir.x0
                            pr = page.rect
                            is_full_page = (pr.width > 0 and pr.height > 0
                                             and ir.width  >= 0.95 * pr.width
                                             and ir.height >= 0.95 * pr.height)
                    except Exception:
                        pass

                    # First large, non-full-page image on page 0 = property cover photo.
                    # A full-page image is a scan/bleed, not a discrete property shot —
                    # it still gets extracted normally below, just isn't the cover.
                    if page_num == 0 and cover_photo is None and w >= 300 and h >= 200 and not is_full_page:
                        cover_photo = url
                        continue   # don't add to room images

                    ref = _extract_image_ref(page, xref, text_spans)
                    entries.append({'url': url, 'ref': ref, 'y': img_y, 'x': img_x, 'page': page_num})
                except Exception as e:
                    print(f'[pdf-import] image xref {xref} extract error: {e}')

            # Scanned/flattened-page fallback: this page yielded NO successfully
            # extracted image at all (not even one diverted to cover_photo) and
            # has no real text layer, but does have some image or vector content
            # (guards against rasterizing genuinely blank pages into junk "photos").
            # Checking page_had_image rather than `not entries` matters: on page 0
            # a real photo can be fully extracted yet still leave entries empty
            # because it was consumed as the cover photo — that page must NOT
            # also get a redundant rasterized duplicate.
            page_text_len = len((page_texts or {}).get(page_num, '').strip())
            if (not page_had_image
                    and page_text_len < MIN_PAGE_TEXT_CHARS_FALLBACK
                    and total < MAX_IMAGES_TOTAL
                    and (img_list or page.get_drawings())):
                fallback = _rasterize_page_fallback(page, page_num, prefix)
                if fallback:
                    entries.append(fallback)
                    total += 1

            if entries:
                entries.sort(key=_photo_order)
                page_images[page_num] = entries
        doc.close()
    except Exception as e:
        print(f'[pdf-import] image extraction error: {e}')

    return page_images, cover_photo


def _norm_room(s):
    """Normalise a room name to bare alphanumeric for fuzzy matching."""
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


def _is_fixed_section_page(text):
    """
    Return True if the page text starts with a fixed/admin section heading
    (keys, meter readings, cleaning summary, etc.) rather than a room heading.
    Only checks the first few lines to avoid false positives from body text.
    """
    for line in text.splitlines()[:8]:
        stripped = line.strip()
        if stripped and _FIXED_SECTION_HEADING_RE.match(stripped):
            return True
    return False


def _is_toc_page(page_text):
    """
    Return True if the page looks like a table of contents.
    Detected by the first meaningful line being exactly "Contents" (the heading
    of the TOC page in L&M Inventories reports and most standard UK inventory PDFs).
    """
    for line in page_text.splitlines()[:6]:
        stripped = line.strip()
        if stripped:
            return stripped.lower() == 'contents'
    return False


def _room_name_on_page(rname_norm, page_text):
    """
    Return True if the page text contains a line that IS the room name.

    Matching rules (tight, to avoid false positives):
      1. Skip TOC pages entirely — all room names appear there with page numbers.
      2. Normalised line == normalised room name  (exact match).
      3. Normalised line STARTS WITH the room name AND the extra suffix contains
         at least one non-digit character — handles "Bedroom 1 (Ground Floor)" etc.
         Pure-digit suffixes (e.g. "Bedroom  17" from a TOC entry) are excluded.
    """
    if _is_toc_page(page_text):
        return False
    for line in page_text.splitlines():
        stripped = line.strip()
        if not stripped or len(stripped) > 80:
            continue
        line_norm = _norm_room(_heading_text(stripped))
        if not line_norm:
            continue
        if line_norm == rname_norm:
            return True
        extra = line_norm[len(rname_norm):]
        if (line_norm.startswith(rname_norm)
                and 0 < len(extra) <= 20
                and not extra.isdigit()):
            return True
    return False


def _find_fixed_section_pages(raw_bytes, page_texts):
    """
    Find the first bold occurrence of each fixed section heading (Keys, Meters).
    Returns {'keys': (page_num, y0), 'meter_readings': (page_num, y0)} for each found.
    The y0 coordinate enables within-page splitting when two sections share a page.
    """
    _PATTERNS = {
        'keys':           re.compile(r'^keys?$', re.IGNORECASE),
        'meter_readings': re.compile(r'^(utility\s+meter|meter\s+read)', re.IGNORECASE),
    }
    try:
        import fitz
    except ImportError:
        return {}

    result = {}
    doc = None
    try:
        doc = fitz.open(stream=raw_bytes, filetype='pdf')
        for pn in range(len(doc)):
            if _is_toc_page(page_texts.get(pn, '')):
                continue
            for rect, txt, is_bold in _page_lines(doc[pn]):
                txt = _heading_text(txt)
                if not txt or len(txt) > 60 or not is_bold:
                    continue
                for sec_type, pat in _PATTERNS.items():
                    if sec_type not in result and pat.match(txt):
                        result[sec_type] = (pn, rect.y0)
            if len(result) == len(_PATTERNS):
                break
    except Exception as e:
        print(f'[pdf-import] _find_fixed_section_pages: {e}')
    finally:
        if doc:
            try:
                doc.close()
            except Exception:
                pass
    return result


def _find_room_positions(raw_bytes, page_texts, room_names):
    """
    Use PyMuPDF text spans to find (page_num, y0) for each room heading.
    Returns {rname: (page_num, y0)} — rooms not found are absent from the dict.
    Falls back gracefully if PyMuPDF is unavailable.

    Bold-first strategy: section headings in L&M Inventories reports (and most
    standard UK inventory PDFs) are rendered in bold.  By preferring bold spans we
    avoid false positives from the Table of Contents, Condition Summary, and other
    preamble pages where room names appear in normal-weight text.

    Pass 1: bold spans only.
    Pass 2: if a room was NOT found in pass 1, retry with all spans but skip
            TOC pages and reject pure-digit suffixes (same guards as
            _room_name_on_page).
    """
    try:
        import fitz
    except ImportError:
        return {}

    result = {}
    doc = None
    try:
        doc = fitz.open(stream=raw_bytes, filetype='pdf')

        # Pre-scan all pages — collect (rect, txt, norm, is_bold) per page
        page_span_data = {}
        for pn in range(len(doc)):
            entries = []
            for rect, txt, is_bold in _page_lines(doc[pn]):
                if len(txt) > 80:
                    continue
                entries.append((rect, txt, _norm_room(_heading_text(txt)), is_bold))
            page_span_data[pn] = entries

        def _matches(txt_norm, rname_norm):
            if txt_norm == rname_norm:
                return True
            extra = txt_norm[len(rname_norm):]
            return (txt_norm.startswith(rname_norm)
                    and 0 < len(extra) <= 20
                    and not extra.isdigit())

        # Pass 1: bold spans only (skips TOC, summaries, etc.)
        for room in room_names:
            rname = room.get('name', '')
            rname_norm = _norm_room(rname)
            if not rname or not rname_norm:
                continue
            for pn in range(len(doc)):
                for rect, txt, txt_norm, is_bold in page_span_data.get(pn, []):
                    if not is_bold or not txt_norm:
                        continue
                    if _matches(txt_norm, rname_norm):
                        result[rname] = (pn, rect.y0)
                        break
                if rname in result:
                    break

        # Pass 2: non-bold fallback for rooms not found in pass 1
        for room in room_names:
            rname = room.get('name', '')
            rname_norm = _norm_room(rname)
            if not rname or not rname_norm or rname in result:
                continue
            for pn in range(len(doc)):
                pt = page_texts.get(pn, '')
                if _is_toc_page(pt):
                    continue
                for rect, txt, txt_norm, _ in page_span_data.get(pn, []):
                    if not txt_norm:
                        continue
                    if _matches(txt_norm, rname_norm):
                        result[rname] = (pn, rect.y0)
                        break
                if rname in result:
                    break

    except Exception as e:
        print(f'[pdf-import] _find_room_positions: {e}')
    finally:
        if doc:
            try:
                doc.close()
            except Exception:
                pass

    return result


_PAGE_HEADING_RE = re.compile(r'^(\d{1,3})\.\s*(?=[A-Za-z(])(.*)$')


def _page_section_headings(page_texts):
    """{page_num: (section_number, title)} for pages that open with a numbered heading such as
    "8. ENTRANCE & HALLWAY" or "8. ENTRANCE & HALLWAY (CONT.)" — the layout of most inventory
    systems, where every section (summaries, keys, meters, rooms) shares one numbering."""
    out = {}
    for pn, text in (page_texts or {}).items():
        if _is_toc_page(text):
            continue
        for line in [ln.strip() for ln in (text or '').splitlines() if ln.strip()][:4]:
            m = _PAGE_HEADING_RE.match(line)
            if m and len(line) <= 80:
                out[pn] = (int(m.group(1)), _heading_text(line))
                break
    return out


def _section_room_map(page_headings, claude_rooms):
    """{section_number: room_name}: which of Claude's rooms each numbered heading is. Headings
    that are not rooms (Condition Summary, Keys, Health & Safety …) are left out, so their
    photos can never be filed under a room."""
    rooms = [(r.get('name', ''), _norm_room(r.get('name', ''))) for r in (claude_rooms or [])]
    rooms = [(n, k) for n, k in rooms if n and k]
    out = {}
    for _, (num, title) in sorted(page_headings.items()):
        if num in out:
            continue
        tk = _norm_room(title)
        hit = next((n for n, k in rooms if k == tk), None)
        if hit is None and len(tk) >= 4:
            hit = next((n for n, k in rooms if len(k) >= 4 and (k.startswith(tk) or tk.startswith(k))), None)
        if hit:
            out[num] = hit
    return out


def _map_images_to_rooms(page_texts, page_images, claude_rooms=None,
                          room_positions=None, room_index_map=None,
                          section_room_map=None, page_headings=None):
    """
    Associate extracted images with rooms.

    Pass 1 — direct assignment via Ref #X.Y captions (L&M Inventories PDFs):
      Images whose extracted ref string is in "X.Y" format are assigned straight
      to the room at 1-based index X in room_index_map, bypassing page heuristics.
      This is the primary assignment path for item-detail photos.

    Pass 2 — page-order heuristic for the remainder:
      Overview photos (no caption) and photos from non-L&M PDFs are assigned by
      tracking which room section each page belongs to.

    Returns:
      room_photos : {room_name: [entry, ...]}   entry = {'url','ref','y'}
      unmatched   : [entry]  — photos not assigned to any room
    """
    if not page_images:
        return {}, []

    room_photos, unmatched = _map_images_pass(
        page_texts, page_images, claude_rooms, room_positions, room_index_map,
        section_room_map, page_headings)
    # Back to document order: the direct-assignment passes and the page heuristic run
    # separately, so each room's list is otherwise "refs first, then everything else".
    for lst in list(room_photos.values()) + [unmatched]:
        lst.sort(key=_photo_order)
    return room_photos, unmatched


def _map_images_pass(page_texts, page_images, claude_rooms, room_positions, room_index_map,
                     section_room_map, page_headings):
    room_photos: dict = {}
    unmatched: list   = []

    # ── Pass 1: direct Ref #X.Y assignment ───────────────────────────────
    # X is the section number when the PDF numbers its headings ("8. ENTRANCE & HALLWAY"),
    # otherwise the room's position in the report (L&M's own PDFs).
    ref_rooms = section_room_map or room_index_map
    page_images_remaining: dict = {}
    for page_num, entries in page_images.items():
        leftover = []
        # A numbered page heading ("8. ENTRANCE & HALLWAY (CONT.)") settles every photo on
        # that page that has no better ref of its own.
        page_room = None
        if section_room_map and page_headings and page_num in page_headings:
            page_room = section_room_map.get(page_headings[page_num][0])
        for entry in entries:
            ref = str(entry.get('ref') or '')
            room_name = None
            if ref_rooms and '.' in ref:
                try:
                    room_name = ref_rooms.get(int(ref.split('.')[0]))
                except ValueError:
                    pass
            room_name = room_name or page_room
            if room_name:
                room_photos.setdefault(room_name, []).append(entry)
            else:
                leftover.append(entry)
        if leftover:
            page_images_remaining[page_num] = leftover

    if not page_images_remaining:
        return room_photos, unmatched

    # ── Pass 2: page-order heuristic ─────────────────────────────────────
    all_pages        = sorted(set(list(page_texts.keys()) + list(page_images_remaining.keys())))
    sorted_page_nums = sorted(page_texts.keys())

    if claude_rooms:
        room_first_page: dict = {}
        if room_positions:
            room_first_page = {rname: pn for rname, (pn, _) in room_positions.items()}
        for room in claude_rooms:
            rname = room.get('name', '')
            if not rname or rname in room_first_page:
                continue
            rname_norm = _norm_room(rname)
            if not rname_norm:
                continue
            for page_num in sorted_page_nums:
                if _room_name_on_page(rname_norm, page_texts[page_num]):
                    room_first_page[rname] = page_num
                    break

        if room_first_page:
            sorted_starts = sorted(room_first_page.items(), key=lambda x: x[1])
            current_room  = None
            starts_idx    = 0

            for page_num in all_pages:
                prev_room = current_room
                while (starts_idx < len(sorted_starts)
                       and sorted_starts[starts_idx][1] <= page_num):
                    current_room = sorted_starts[starts_idx][0]
                    starts_idx  += 1

                entries = page_images_remaining.get(page_num, [])
                if not entries:
                    continue

                page_text = page_texts.get(page_num, '')
                if page_text and _is_fixed_section_page(page_text):
                    unmatched.extend(entries)
                    continue

                if room_positions:
                    page_room_ys = sorted(
                        [(rn, y) for rn, (pn, y) in room_positions.items()
                         if pn == page_num and y is not None],
                        key=lambda x: x[1],
                    )
                    if page_room_ys:
                        for entry in entries:
                            ey = entry.get('y')
                            if ey is None:
                                assigned = current_room
                            else:
                                assigned = prev_room
                                for rn, ry in page_room_ys:
                                    if ey >= ry:
                                        assigned = rn
                                    else:
                                        break
                            if assigned:
                                room_photos.setdefault(assigned, []).append(entry)
                            else:
                                unmatched.append(entry)
                        continue

                if current_room:
                    room_photos.setdefault(current_room, []).extend(entries)
                else:
                    unmatched.extend(entries)

            return room_photos, unmatched

    # ── Regex fallback (no Claude rooms or none found) ────────────────────
    current_room = None
    for page_num in all_pages:
        text = page_texts.get(page_num, '')
        for line in text.splitlines():
            stripped = line.strip()
            if stripped and _ROOM_HEADER_RE.match(stripped):
                current_room = stripped.title()
                break
        entries = page_images_remaining.get(page_num, [])
        if not entries:
            continue
        if current_room:
            room_photos.setdefault(current_room, []).extend(entries)
        else:
            unmatched.extend(entries)

    return room_photos, unmatched


# ── Text chunking ─────────────────────────────────────────────────────────────

def _split_into_chunks(text, max_chars=MAX_CHUNK_CHARS):
    """
    Split extracted PDF text into chunks, trying to break at room/section
    boundaries so each chunk is self-contained. Falls back to hard splits
    at paragraph breaks if no room header is found within a window.
    """
    lines = text.split('\n')
    chunks = []
    current_lines = []
    current_size = 0

    for line in lines:
        line_size = len(line) + 1

        # If we're over the limit, try to cut here if this line looks like a room heading
        if current_size + line_size > max_chars and current_lines:
            is_boundary = (
                _ROOM_HEADER_RE.match(line.strip())
                or (line.strip() == '' and current_size > max_chars * 0.6)
            )
            if is_boundary:
                chunks.append('\n'.join(current_lines))
                current_lines = [line] if line.strip() else []
                current_size = line_size if line.strip() else 0
                continue

        # Hard split if we're way over
        if current_size + line_size > max_chars * 1.5 and current_lines:
            chunks.append('\n'.join(current_lines))
            current_lines = [line]
            current_size = line_size
            continue

        current_lines.append(line)
        current_size += line_size

    if current_lines:
        chunks.append('\n'.join(current_lines))

    # Filter out trivially small chunks (page headers/footers only)
    return [c for c in chunks if len(c.strip()) > 100]


# ── Claude call helpers ───────────────────────────────────────────────────────

def _call_claude(client, messages, max_tokens, usage_acc=None):
    """
    Single Claude call, returns parsed JSON dict or raises.
    usage_acc: optional {'input_tokens', 'output_tokens', 'calls'} dict that is
    incremented with the actual token usage reported by the API — used for
    per-inspection cost tracking in Settings > Transcription.
    """
    response = client.messages.create(
        model='claude-sonnet-4-6',
        max_tokens=max_tokens,
        messages=messages,
    )
    if usage_acc is not None and response.usage:
        usage_acc['input_tokens']  += response.usage.input_tokens or 0
        usage_acc['output_tokens'] += response.usage.output_tokens or 0
        usage_acc['calls']         += 1
    raw = response.content[0].text.strip()
    raw = raw.replace('```json', '').replace('```', '').strip()
    return json.loads(raw)


def _merge_results(results):
    """Merge a list of {rooms, fixedSections} dicts into one."""
    merged_rooms = []
    merged_fixed = {
        'condition_summary': [],
        'cleaning_summary': [],
        'keys': [],
        'meter_readings': [],
        'smoke_alarms': [],
        'health_safety': [],
        'fire_door_safety': [],
    }

    seen_room_names = {}  # normalised name → index in merged_rooms

    def _norm_room_name(n):
        """Strip continuation markers so 'Kitchen (cont.)' keys as 'kitchen'."""
        n = n.lower().strip()
        n = re.sub(r'\s*\(?\s*cont(?:inued|\.?d?\.?)?\s*\)?\s*$', '', n, flags=re.IGNORECASE)
        n = re.sub(r'\s*[-–—]\s*cont(?:inued|\.?d?\.?)?\s*$', '', n, flags=re.IGNORECASE)
        return n.strip()

    for result in results:
        for room in result.get('rooms', []):
            raw_name = room.get('name', '')
            name_key = _norm_room_name(raw_name)
            if name_key in seen_room_names:
                # Merge items into the existing room entry
                idx = seen_room_names[name_key]
                merged_rooms[idx]['items'].extend(room.get('items', []))
            else:
                seen_room_names[name_key] = len(merged_rooms)
                merged_rooms.append({
                    'name': room.get('name', ''),
                    'items': list(room.get('items', [])),
                })

        fs = result.get('fixedSections', {})
        for key in merged_fixed:
            items = fs.get(key, [])
            if items:
                merged_fixed[key].extend(items)

    return {'rooms': merged_rooms, 'fixedSections': merged_fixed}


# ── Background worker ─────────────────────────────────────────────────────────

def _run_import_job(job_id, api_key, extracted_text, pdf_b64, template_structure,
                    use_text_mode, inspection_id, filename,
                    page_texts=None, raw_bytes=None):
    """Runs in a daemon thread. Writes result to a temp file when complete."""
    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=api_key)

        # Actual API token usage across all extraction calls. Attached to the
        # result as _usage and logged against the inspection at apply time.
        usage_acc = {'input_tokens': 0, 'output_tokens': 0, 'calls': 0}

        # ── Image extraction (before Claude, mapping deferred until after) ────
        # S3 uploads happen here before the long Claude call.
        # Room mapping is done AFTER Claude so we can use Claude's room names.
        page_images     = {}
        cover_photo_url = None
        if raw_bytes:
            try:
                _write_job(job_id, {
                    'status':        'processing',
                    'progress':      'Extracting photos…',
                    'inspection_id': inspection_id,
                    'filename':      filename,
                })
                page_images, cover_photo_url = _extract_pdf_images(raw_bytes, job_id, page_texts=page_texts)
                img_count = sum(len(v) for v in page_images.values())
                print(f'[pdf-import] job {job_id}: extracted {img_count} images, '
                      f'cover={cover_photo_url is not None}')
            except Exception as img_e:
                print(f'[pdf-import] job {job_id} image extraction error: {img_e}')

        if not use_text_mode:
            # Document mode: send raw PDF — no chunking possible
            print('[pdf-import] job ' + job_id + ' document mode (single call)')
            _write_job(job_id, {
                'status': 'processing',
                'progress': 'Analysing PDF with AI…',
                'inspection_id': inspection_id,
                'filename': filename,
            })
            prompt = PROMPT_TEMPLATE.replace('__TEMPLATE_STRUCTURE__', template_structure)
            messages = [
                {
                    'role': 'user',
                    'content': [
                        {'type': 'document', 'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': pdf_b64}},
                        {'type': 'text', 'text': prompt},
                    ],
                }
            ]
            parsed = _call_claude(client, messages, MAX_TOKENS_SINGLE, usage_acc)

        elif len(extracted_text) <= CHUNK_THRESHOLD:
            # Small PDF — single call
            print('[pdf-import] job ' + job_id + ' text mode, single call (' + str(len(extracted_text)) + ' chars)')
            _write_job(job_id, {
                'status': 'processing',
                'progress': 'Analysing PDF with AI…',
                'inspection_id': inspection_id,
                'filename': filename,
            })
            prompt = PROMPT_TEMPLATE.replace('__TEMPLATE_STRUCTURE__', template_structure)
            messages = [{'role': 'user', 'content': prompt + '\n\n---\nPDF TEXT CONTENT:\n' + extracted_text}]
            parsed = _call_claude(client, messages, MAX_TOKENS_SINGLE, usage_acc)

        else:
            # Large PDF — split into chunks and merge
            chunks = _split_into_chunks(extracted_text)
            print('[pdf-import] job ' + job_id + ' text mode, chunked: ' + str(len(chunks)) + ' chunks from ' + str(len(extracted_text)) + ' chars')

            results = []
            skipped = 0
            for i, chunk in enumerate(chunks):
                print('[pdf-import] job ' + job_id + ' chunk ' + str(i + 1) + '/' + str(len(chunks)) + ' (' + str(len(chunk)) + ' chars)')
                _write_job(job_id, {
                    'status': 'processing',
                    'progress': 'Analysing chunk ' + str(i + 1) + ' of ' + str(len(chunks)) + '…',
                    'inspection_id': inspection_id,
                    'filename': filename,
                })
                chunk_prompt = (
                    CHUNK_PROMPT_TEMPLATE
                    .replace('__TEMPLATE_STRUCTURE__', template_structure)
                    .replace('__CHUNK_TEXT__', chunk)
                )
                messages = [{'role': 'user', 'content': chunk_prompt}]
                try:
                    chunk_result = _call_claude(client, messages, MAX_TOKENS_CHUNK, usage_acc)
                    chunk_rooms = len(chunk_result.get('rooms', []))
                    chunk_items = sum(len(r.get('items', [])) for r in chunk_result.get('rooms', []))
                    print('[pdf-import] job ' + job_id + ' chunk ' + str(i + 1) + ' → ' + str(chunk_rooms) + ' rooms, ' + str(chunk_items) + ' items')
                    results.append(chunk_result)
                except json.JSONDecodeError as e:
                    print('[pdf-import] job ' + job_id + ' chunk ' + str(i + 1) + ' JSON error (skipping): ' + str(e))
                    # Skip bad chunks rather than failing the whole job
                    skipped += 1
                    continue

            if not results:
                raise ValueError('All chunks failed to parse — no usable data extracted')

            parsed = _merge_results(results)
            if skipped:
                parsed['_skippedChunks'] = f'{skipped} of {len(chunks)}'

        # ── Map images to rooms / fixed sections ─────────────────────────
        # Done AFTER Claude so we can use the actual room names Claude extracted.
        room_photos     = {}
        overview_photos = []
        if page_images:
            try:
                pt = page_texts or {}

                # {1: "Entrance & Hallway", 2: "Kitchen/Reception", ...}
                # Derived from Claude's ORDERED room list so that Ref #X.Y
                # captions resolve directly to the correct room name.
                room_index_map = {
                    i + 1: r.get('name', '')
                    for i, r in enumerate(parsed.get('rooms', []))
                    if r.get('name')
                }

                # Find room heading positions (bold spans) — used for both
                # first_room_page detection and within-page y-splitting.
                room_positions = {}
                if raw_bytes and parsed.get('rooms'):
                    try:
                        room_positions = _find_room_positions(raw_bytes, pt, parsed['rooms'])
                        print(f'[pdf-import] job {job_id}: located {len(room_positions)} '
                              f'room positions via spans')
                    except Exception as pos_e:
                        print(f'[pdf-import] job {job_id} room position detection: {pos_e}')

                # The first page that contains a room section heading.
                # Fall back to 0 if detection fails so no photos are lost.
                if room_positions:
                    first_room_page = min(pn for pn, _ in room_positions.values())
                else:
                    first_room_page = 0

                # Fixed section heading positions: {type: (page_num, y0)}
                fixed_sec_info = {}
                if raw_bytes:
                    try:
                        fixed_sec_info = _find_fixed_section_pages(raw_bytes, pt)
                        print(f'[pdf-import] job {job_id}: fixed section positions: '
                              + str({k: v[0] for k, v in fixed_sec_info.items()}))
                    except Exception as fsp_e:
                        print(f'[pdf-import] job {job_id} fixed section detection: {fsp_e}')

                # Section timeline for preamble pages — ordered by (page, y) so we
                # can assign each photo to the section whose heading it appears after.
                # e.g. [(5, 300, 'keys'), (5, 650, 'meter_readings'), ...]
                sec_timeline = sorted(
                    [(pn, y0, sec_type)
                     for sec_type, (pn, y0) in fixed_sec_info.items()
                     if pn < first_room_page],
                    key=lambda x: (x[0], x[1]),
                )

                # Pass ALL page_images to room mapping (no pre-separation).
                # This avoids the fragile first_room_page fallback from causing
                # room photos to be silently lost.
                page_headings = _page_section_headings(pt)
                section_room_map = _section_room_map(page_headings, parsed.get('rooms', []))
                if section_room_map:
                    print(f'[pdf-import] job {job_id}: numbered sections → rooms: {section_room_map}')
                room_photos, unmatched_photos = _map_images_to_rooms(
                    pt, page_images, parsed.get('rooms', []),
                    room_positions=room_positions,
                    room_index_map=room_index_map,
                    section_room_map=section_room_map,
                    page_headings=page_headings,
                )
                total = sum(len(v) for v in room_photos.values()) + len(unmatched_photos)
                print(f'[pdf-import] job {job_id}: mapped {total} photos → '
                      f'{len(room_photos)} rooms, {len(unmatched_photos)} unmatched')

                # Classify unmatched photos into keys / meter_readings / overview
                # using the section timeline and each photo's stored page+y coords.
                keys_photos  = []
                meter_photos = []
                overview_photos = []
                for entry in unmatched_photos:
                    pn = entry.get('page')
                    ey = entry.get('y', float('inf'))
                    if pn is None or pn >= first_room_page or not sec_timeline:
                        overview_photos.append(entry)
                        continue
                    # Walk timeline to find the last section heading before this photo
                    sec_type = None
                    for (h_pn, h_y, h_type) in sec_timeline:
                        if h_pn < pn or (h_pn == pn and h_y <= ey):
                            sec_type = h_type
                        else:
                            break
                    if sec_type == 'keys':
                        keys_photos.append(entry)
                    elif sec_type == 'meter_readings':
                        meter_photos.append(entry)
                    elif section_room_map and pn in page_headings:
                        # A numbered section that is not a room (Fire Door Safety, Health &
                        # Safety …): its photos belong to no room, so don't file them as
                        # the first room's overview.
                        print(f'[pdf-import] job {job_id}: skipped photo from '
                              f'section {page_headings[pn][1]!r} (not a room)')
                    else:
                        overview_photos.append(entry)

                print(f'[pdf-import] job {job_id}: classified unmatched → '
                      f'{len(keys_photos)} keys, {len(meter_photos)} meters, '
                      f'{len(overview_photos)} overview')

                # Sort by document position — these lists are matched photo-by-row
                # in order during apply, so they must follow visual order, not
                # PyMuPDF extraction order.
                _doc_order = lambda p: (p.get('page') or 0, p.get('y') or 0.0)
                if keys_photos:
                    parsed['_keysPhotos'] = [p['url'] for p in sorted(keys_photos, key=_doc_order)]
                if meter_photos:
                    parsed['_meterPhotos'] = [p['url'] for p in sorted(meter_photos, key=_doc_order)]

            except Exception as map_e:
                import traceback as _tb
                print(f'[pdf-import] job {job_id} photo mapping error: {map_e}')
                print(_tb.format_exc())

        # ── Attach photos to parsed rooms ─────────────────────────────────
        if room_photos or overview_photos:
            for room in parsed.get('rooms', []):
                rname = room.get('name', '')
                photos = room_photos.get(rname)
                if not photos:
                    rname_norm = _norm_room(rname)
                    for rk, rp in room_photos.items():
                        if _norm_room(rk) == rname_norm:
                            photos = rp
                            break
                if photos:
                    room['_photos']    = [p['url'] for p in photos]
                    room['_photoRefs'] = [p.get('ref') for p in photos]

            if overview_photos:
                parsed['_overviewPhotos'] = [p['url'] for p in overview_photos]

        # Cover photo (first large opaque image on page 0)
        if cover_photo_url:
            parsed['_coverPhoto'] = cover_photo_url

        # Actual extraction token usage — logged against the inspection when
        # the parsed result is applied (apply-pdf-import).
        parsed['_usage'] = usage_acc

        room_count  = len(parsed.get('rooms', []))
        item_count  = sum(len(r.get('items', [])) for r in parsed.get('rooms', []))
        photo_count = sum(len(r.get('_photos', [])) for r in parsed.get('rooms', []))
        mode = 'text' if use_text_mode else 'document'
        print('[pdf-import] job ' + job_id + ' done: ' + str(room_count) + ' rooms, '
              + str(item_count) + ' items, ' + str(photo_count) + ' photos, '
              + ('cover=yes' if cover_photo_url else 'cover=no') + ' (mode=' + mode + ')')

        _write_job(job_id, {
            'status': 'done',
            'result': parsed,
            'inspection_id': inspection_id,
            'filename': filename,
        })

    except json.JSONDecodeError as e:
        print('[pdf-import] job ' + job_id + ' JSON error: ' + str(e))
        _write_job(job_id, {
            'status': 'error',
            'error': 'Claude returned invalid JSON: ' + str(e),
            'inspection_id': inspection_id,
            'filename': filename,
        })

    except Exception as e:
        import traceback
        print('[pdf-import] job ' + job_id + ' error: ' + str(e))
        print(traceback.format_exc())
        _write_job(job_id, {
            'status': 'error',
            'error': str(e),
            'inspection_id': inspection_id,
            'filename': filename,
        })


# ── Routes ────────────────────────────────────────────────────────────────────

@pdf_import_bp.route('/pdf-import', methods=['POST'])
@jwt_required()
def pdf_import():
    api_key = os.environ.get('ANTHROPIC_API_KEY')
    if not api_key:
        return jsonify({'error': 'ANTHROPIC_API_KEY not configured on server'}), 503

    # Accept multipart/form-data or legacy JSON
    raw_bytes = None
    pdf_b64 = None

    if request.content_type and 'multipart/form-data' in request.content_type:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        file_obj = request.files['file']
        raw_bytes = file_obj.read()
        if not raw_bytes:
            return jsonify({'error': 'Uploaded file is empty'}), 400
        template_structure = request.form.get('templateStructure') or 'No template - infer structure from PDF'
        inspection_id = request.form.get('inspectionId') or ''
        filename = file_obj.filename or 'report.pdf'
        print('[pdf-import] received file via multipart: ' + repr(filename) + ', ' + str(len(raw_bytes)) + ' bytes, inspection_id=' + repr(inspection_id))
    else:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        pdf_b64 = data.get('pdf')
        template_structure = data.get('templateStructure') or 'No template - infer structure from PDF'
        inspection_id = data.get('inspectionId') or ''
        filename = data.get('filename') or 'report.pdf'
        if not pdf_b64:
            return jsonify({'error': 'No PDF data provided'}), 400
        raw_bytes = base64.b64decode(pdf_b64)

    # ── Store the original PDF on Google Drive, alongside the eventual report ──
    # Non-fatal: extraction must proceed even if Drive isn't connected or the
    # upload fails. The inspection row already exists at this point (created
    # before the file is sent here), so we can attach the file id immediately.
    if inspection_id:
        try:
            from models import db, Inspection
            from services.google_drive import upload_source_pdf, is_drive_connected
            if is_drive_connected():
                insp = Inspection.query.get(int(inspection_id))
                if insp:
                    drive_ok, drive_result = upload_source_pdf(insp, raw_bytes)
                    if drive_ok:
                        insp.source_pdf_drive_file_id = drive_result['file_id']
                        db.session.commit()
                        print(f'[pdf-import] original PDF uploaded to Drive — {drive_result["url"]}')
                    else:
                        print(f'[pdf-import] Drive upload of original PDF failed: {drive_result}')
            else:
                print('[pdf-import] Drive not connected — skipping original PDF upload')
        except Exception as drive_err:
            print(f'[pdf-import] Drive upload error (non-fatal): {drive_err}')

    # Text extraction (page-by-page so the thread can use it for photo mapping)
    page_texts     = _extract_pdf_text_by_page(raw_bytes)
    extracted_text = '\n'.join(page_texts[i] for i in sorted(page_texts))
    use_text_mode  = len(extracted_text) >= MIN_TEXT_CHARS

    if not use_text_mode and pdf_b64 is None:
        pdf_b64 = base64.b64encode(raw_bytes).decode('utf-8')

    # Start background job and return immediately
    job_id = str(uuid.uuid4())
    _write_job(job_id, {
        'status': 'processing',
        'progress': 'Starting…',
        'inspection_id': inspection_id,
        'filename': filename,
    })

    thread = threading.Thread(
        target=_run_import_job,
        args=(job_id, api_key, extracted_text, pdf_b64, template_structure,
              use_text_mode, inspection_id, filename, page_texts, raw_bytes),
        daemon=True,
    )
    thread.start()

    print('[pdf-import] started job ' + job_id + ' (text_len=' + str(len(extracted_text)) + ', chunked=' + str(len(extracted_text) > CHUNK_THRESHOLD) + ')')
    return jsonify({'job_id': job_id})


@pdf_import_bp.route('/pdf-import-status/<job_id>', methods=['GET'])
@jwt_required()
def pdf_import_status(job_id):
    # Validate job_id looks like a UUID
    if not job_id or len(job_id) > 40:
        return jsonify({'error': 'Invalid job ID'}), 400

    job = _read_job(job_id)
    if not job:
        return jsonify({'status': 'not_found'}), 404

    status = job.get('status')
    if status == 'processing':
        return jsonify({
            'status': 'processing',
            'progress': job.get('progress', ''),
            'inspection_id': job.get('inspection_id', ''),
            'filename': job.get('filename', ''),
        })
    elif status == 'done':
        _delete_job(job_id)
        return jsonify({
            'status': 'done',
            'result': job['result'],
            'inspection_id': job.get('inspection_id', ''),
            'filename': job.get('filename', ''),
        })
    else:
        _delete_job(job_id)
        return jsonify({
            'status': 'error',
            'error': job.get('error', 'Unknown error'),
            'inspection_id': job.get('inspection_id', ''),
            'filename': job.get('filename', ''),
        })
