"""
backend/learning/mining.py
─────────────────────────────
Daily mining job (wired up to the scheduler in Phase 4) that diffs every new
_transcriptionLog entry (written by the mobile app on each AI fill) against
the current, finished report_data for that inspection, and records the
result in transcription_fill_diffs.

For each inspection whose report_data changed since it was last mined:
  - resolve each new log entry's room (and, for instant mode, item label)
    to a real template item
  - diff every field the AI produced against what's now actually stored
  - upsert one transcription_fill_diffs row per (log entry, item, field)
  - if every field in a room-mode entry came back "unchanged", promote it
    to transcription_golden_fixtures (once only — checked by (inspection_id,
    log_entry_index), never re-promoted)
  - record the new high-water mark in transcription_mined_inspections

Like the other learning/ scripts, this uses a raw SQLAlchemy engine rather
than the Flask-SQLAlchemy `db` object / app context, so it stays runnable
standalone (matches the migrate_*.py convention) — the scheduler wrapper
(Phase 4) can call run_daily_mining() directly, no app context needed.

Safe to run repeatedly: diff upserts are keyed on (inspection_id,
log_entry_hash), and fixture promotion checks for an existing row first.

Usage (run from backend/):
    python -m learning.mining
    python -m learning.mining --pool-size 500
    python -m learning.mining --inspection-id 145      # force re-mine one inspection
"""

import argparse
import difflib
import hashlib
import json
import re
from datetime import datetime

from sqlalchemy import bindparam, text

from learning._db import get_engine

_META_KEYS = {'name', '_delete', '_descAction', '_condAction'}
_ROOM_FILL_FN_BY_TYPE = {
    'check_out':     '_claude_fill_room_checkout',
    'damage_report': '_claude_fill_room_damage',
}
_DEFAULT_ROOM_FILL_FN = '_claude_fill_room'


def _normalize(value) -> str:
    if value is None:
        return ''
    return ' '.join(str(value).casefold().split())


def _to_text(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value)


def _entry_hash(inspection_id, log_entry_index, item_id, field) -> str:
    raw = f'{inspection_id}|{log_entry_index}|{item_id}|{field}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _parse_ts(ts_str):
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(str(ts_str).replace('Z', '+00:00'))
    except (ValueError, TypeError):
        return None


def _deleted_ids(section_data: dict) -> set:
    raw = section_data.get('_deleted')
    if isinstance(raw, list):
        return {str(x) for x in raw}
    if isinstance(raw, dict):
        return {str(k) for k in raw.keys()}
    return set()


def _strip_media(report_data: dict) -> None:
    """In-place removal of embedded photo/audio blobs so a multi-MB
    report_data is never held in memory longer than necessary."""
    for section in report_data.values():
        if not isinstance(section, dict):
            continue
        for item in section.values():
            if isinstance(item, dict):
                item.pop('_photos', None)
                item.pop('audioB64', None)
    log = report_data.get('_transcriptionLog')
    if isinstance(log, list):
        for entry in log:
            if isinstance(entry, dict):
                entry.pop('audioB64', None)


def _candidate_inspections(engine, limit: int):
    """id/updated_at-only query — never touches report_data for inspections
    that haven't changed since they were last mined (or were never mined)."""
    query = text('''
        SELECT i.id
        FROM inspections i
        LEFT JOIN transcription_mined_inspections m ON m.inspection_id = i.id
        WHERE i.status = 'complete'
          AND (m.id IS NULL OR i.updated_at > m.last_inspection_updated_at)
        ORDER BY i.updated_at DESC
        LIMIT :limit
    ''')
    with engine.connect() as conn:
        return [r.id for r in conn.execute(query, {'limit': limit}).fetchall()]


def _load_inspections(engine, ids: list):
    if not ids:
        return []
    query = text(
        'SELECT id, updated_at, template_id, inspection_type, report_data '
        'FROM inspections WHERE id IN :ids'
    ).bindparams(bindparam('ids', expanding=True))
    with engine.connect() as conn:
        return conn.execute(query, {'ids': ids}).fetchall()


def _ledger_start_indices(engine, ids: list) -> dict:
    """{inspection_id: last_log_entry_count} for all given ids in one round trip."""
    if not ids:
        return {}
    query = text(
        'SELECT inspection_id, last_log_entry_count FROM transcription_mined_inspections '
        'WHERE inspection_id IN :ids'
    ).bindparams(bindparam('ids', expanding=True))
    with engine.connect() as conn:
        rows = conn.execute(query, {'ids': ids}).fetchall()
    return {r.inspection_id: r.last_log_entry_count for r in rows}


def _upsert_ledger(conn, inspection_id: int, log_entry_count: int, updated_at):
    conn.execute(text('''
        INSERT INTO transcription_mined_inspections
            (inspection_id, last_log_entry_count, last_inspection_updated_at, last_mined_at)
        VALUES (:iid, :count, :updated_at, now())
        ON CONFLICT (inspection_id) DO UPDATE SET
            last_log_entry_count = EXCLUDED.last_log_entry_count,
            last_inspection_updated_at = EXCLUDED.last_inspection_updated_at,
            last_mined_at = now()
    '''), {'iid': inspection_id, 'count': log_entry_count, 'updated_at': updated_at})


def _sections_for_template(engine, template_id: int):
    """{name.lower(): (section_id_str, section_type)} for one template."""
    query = text('SELECT id, name, section_type FROM sections WHERE template_id = :tid')
    with engine.connect() as conn:
        rows = conn.execute(query, {'tid': template_id}).fetchall()
    return {r.name.strip().lower(): (str(r.id), r.section_type) for r in rows}


def _items_for_section(engine, section_id: int):
    query = text('SELECT id, name FROM items WHERE section_id = :sid ORDER BY order_index')
    with engine.connect() as conn:
        rows = conn.execute(query, {'sid': section_id}).fetchall()
    return [{'id': str(r.id), 'name': r.name} for r in rows]


# ── Fixed sections (meters, keys, alarms ...) ────────────────────────────────
# They aren't template sections: report_data keys them fs_{section}_{slug}, with rows fs_{section}_{row},
# built from the section settings for the inspection type.
_FIXED_SETTING_BY_TYPE = {'midterm': 'midterm_sections', 'heads_up': 'heads_up_sections'}


def _fixed_sections_from(sections: list) -> dict:
    """{report_data key: {'name', 'type', 'items': {row id: label}}} from the settings list."""
    from routes.pdf_generator import _infer_type
    out = {}
    enabled = [s for s in sections or [] if s.get('enabled', True)]
    for idx, section in enumerate(enabled):
        name = section.get('name') or ''
        key = f'fs_{idx}_' + re.sub(r'[^a-z0-9]', '_', name.lower())
        out[key] = {
            'name': name,
            'type': _infer_type(section.get('columns') or [], name),
            'items': {f'fs_{idx}_{row}': item.get('name') or item.get('question') or ''
                      for row, item in enumerate(section.get('items') or [])},
        }
    return out


def _load_fixed_sections(engine, inspection_type: str) -> dict:
    from routes import fixed_sections as defaults
    setting = _FIXED_SETTING_BY_TYPE.get(inspection_type, 'fixed_sections')
    with engine.connect() as conn:
        row = conn.execute(text('SELECT value FROM system_settings WHERE key = :k'), {'k': setting}).fetchone()
    try:
        sections = json.loads(row.value) if row and row.value else None
    except ValueError:
        sections = None
    if sections is None:
        sections = {
            'midterm_sections': defaults.DEFAULT_MIDTERM_SECTIONS,
            'heads_up_sections': defaults.DEFAULT_HEADS_UP_SECTIONS,
        }.get(setting, defaults.DEFAULT_FIXED_SECTIONS)
    return _fixed_sections_from(sections)


def _fixed_section_key(entry: dict, fixed: dict):
    """The fixed section a log entry belongs to, or None if it isn't one. Newer app builds log the
    key; older entries are matched by section name."""
    key = str(entry.get('sectionKey') or '')
    if key.startswith('fs_'):
        return key
    if key:
        return None
    room = (entry.get('room') or '').strip().lower()
    return next((k for k, s in fixed.items() if s['name'].strip().lower() == room), None)


def _diff_fixed_entry(entry: dict, report_data: dict, key: str, fixed: dict):
    section = fixed.get(key) or {}
    section_type = entry.get('sectionType') if entry.get('sectionType') not in (None, 'fixed') else None
    section_type = section_type or section.get('type') or 'fixed'
    data = report_data.get(key) or {}
    extras = {str(e.get('_eid')): e for e in data.get('_extra') or [] if isinstance(e, dict)}
    names = {**section.get('items', {}), **{i: e.get('name') or '' for i, e in extras.items()},
             **(data.get('_names') or {})}
    hidden = {str(x) for x in data.get('_hidden') or []} | _deleted_ids(data)
    filled = entry.get('filled') or {}
    instant = entry.get('mode') == 'instant'

    if instant:
        item_id = str(entry.get('itemId') or '')
        if not item_id:
            label = (entry.get('item') or '').strip().lower()
            matches = [i for i, n in names.items() if label and str(n).strip().lower() == label]
            item_id = matches[0] if len(matches) == 1 else ''
        if not item_id:
            return None
        filled = {item_id: filled}

    fill_fn_name = '_claude_fill_item' if instant else '_claude_fill_fixed_section'
    all_diffs = []
    for item_id, fields in filled.items():
        if not isinstance(fields, dict):
            continue
        fields = dict(fields)
        if section_type == 'cleaning_summary' and 'notes' in fields:   # stored under cleanlinessNotes
            fields['cleanlinessNotes'] = fields.pop('notes')
        row = data.get(item_id)
        if item_id in extras:   # web edits to an added row live on the _extra entry itself
            row = {**(row or {}), **{k: v for k, v in extras[item_id].items() if v}}
        diffs = _diff_item_fields(fields, row, hidden, item_id, fill_fn_name)
        for d in diffs:
            d['item_id'] = item_id
            d['item_name'] = names.get(item_id) or fields.get('name') or entry.get('item')
            if instant and not entry.get('itemId'):
                d['match_confidence'] = 'similar'   # row found by its label
        all_diffs.extend(diffs)
    return {'section_id': key, 'section_type': section_type, 'fill_fn_name': fill_fn_name, 'diffs': all_diffs}


def _infer_fill_fn_name(entry: dict, inspection_type: str, section_type: str) -> str:
    if entry.get('mode') == 'instant':
        return '_claude_fill_item'
    if section_type != 'room':
        return '_claude_fill_fixed_section'
    return _ROOM_FILL_FN_BY_TYPE.get(inspection_type, _DEFAULT_ROOM_FILL_FN)


def _classify(ai_value, final_value) -> str:
    if _normalize(ai_value) == _normalize(final_value):
        return 'unchanged'
    if not _normalize(final_value):
        return 'deleted'
    return 'edited'


_SUB_MATCH_THRESHOLD = 0.45


def _sub_signature(sub: dict) -> str:
    return ' | '.join(
        _normalize(v) for k, v in sorted(sub.items())
        if k != '_sid' and not k.startswith('_') and isinstance(v, (str, int, float)) and _normalize(v)
    )


def _match_subs_by_similarity(ai_subs: list, current_subs: list) -> dict:
    """{ai_index: current_index}, one-to-one, best similarity first."""
    scored = []
    for i, a in enumerate(ai_subs):
        sig_a = _sub_signature(a)
        for j, c in enumerate(current_subs):
            ratio = difflib.SequenceMatcher(None, sig_a, _sub_signature(c)).ratio()
            if ratio >= _SUB_MATCH_THRESHOLD:
                scored.append((ratio, i, j))
    scored.sort(reverse=True)
    pairs, used_c = {}, set()
    for _ratio, i, j in scored:
        if i in pairs or j in used_c:
            continue
        pairs[i] = j
        used_c.add(j)
    return pairs


def _diff_subs(ai_subs, current_subs, fill_fn_name: str) -> list[dict]:
    """
    Checkout mode: the AI's _subs entries carry a real, stable _sid (they
    target an existing sub-item), so match by that id — match_confidence='exact'.
    Room/damage mode: a NEW sub-item's _sid is only assigned client-side after
    the AI call, so the AI's output has no id to match on — fall back to
    positional matching, flagged match_confidence='fuzzy'.
    """
    diffs = []
    current_subs = current_subs or []
    ai_subs = ai_subs or []

    if fill_fn_name == '_claude_fill_room_checkout':
        current_by_sid = {s.get('_sid'): s for s in current_subs if isinstance(s, dict)}
        for i, ai_sub in enumerate(ai_subs):
            current = current_by_sid.get(ai_sub.get('_sid'))
            for key, ai_value in ai_sub.items():
                if key == '_sid':
                    continue
                final_value = current.get(key) if current else None
                edit_type = 'deleted' if current is None else _classify(ai_value, final_value)
                diffs.append({
                    'field': f'_subs.{i}.{key}', 'ai_value': ai_value, 'final_value': final_value,
                    'edit_type': edit_type, 'match_confidence': 'exact',
                })
    else:
        # A NEW sub-item's _sid is only assigned client-side after the AI call,
        # so there is no id to join on. Match by content similarity (not list
        # position — a clerk deleting or inserting one sub-item used to shift
        # every later one and mis-pair them), greedy best-first.
        current_dicts = [c for c in current_subs if isinstance(c, dict)]
        pairs = _match_subs_by_similarity(ai_subs, current_dicts)
        matched_current = set(pairs.values())
        for i, ai_sub in enumerate(ai_subs):
            j = pairs.get(i)
            current = current_dicts[j] if j is not None else None
            for key, ai_value in ai_sub.items():
                if key == '_sid':
                    continue
                if current is None:
                    # The AI created it and no similar sub-item survives: the clerk removed it.
                    diffs.append({'field': f'_subs.{i}.{key}', 'ai_value': ai_value, 'final_value': None,
                                  'edit_type': 'deleted', 'match_confidence': 'fuzzy'})
                else:
                    final_value = current.get(key)
                    diffs.append({'field': f'_subs.{i}.{key}', 'ai_value': ai_value, 'final_value': final_value,
                                  'edit_type': _classify(ai_value, final_value), 'match_confidence': 'similar'})
        # Sub-items present in the final report that no AI sub-item matches: the
        # clerk added them (the AI missed or never produced them).
        for n, j in enumerate(k for k in range(len(current_dicts)) if k not in matched_current):
            for key, final_value in current_dicts[j].items():
                if key == '_sid' or key.startswith('_') or not _normalize(final_value):
                    continue
                diffs.append({'field': f'_subs.new{n}.{key}', 'ai_value': None, 'final_value': final_value,
                              'edit_type': 'added', 'match_confidence': 'fuzzy'})
    return diffs


def _diff_item_fields(ai_fields: dict, current_row, deleted_ids: set, item_id: str, fill_fn_name: str) -> list[dict]:
    diffs = []

    if item_id in deleted_ids:
        for key, ai_value in ai_fields.items():
            if key in _META_KEYS or key == '_subs':
                continue
            diffs.append({'field': key, 'ai_value': ai_value, 'final_value': None,
                          'edit_type': 'deleted', 'match_confidence': 'exact'})
        return diffs

    if not isinstance(current_row, dict):
        for key, ai_value in ai_fields.items():
            if key in _META_KEYS or key == '_subs':
                continue
            diffs.append({'field': key, 'ai_value': ai_value, 'final_value': None,
                          'edit_type': 'unresolved', 'match_confidence': 'fuzzy'})
        return diffs

    for key, ai_value in ai_fields.items():
        if key in _META_KEYS:
            continue
        if key == '_subs':
            diffs.extend(_diff_subs(ai_value, current_row.get('_subs'), fill_fn_name))
            continue
        final_value = current_row.get(key)
        diffs.append({'field': key, 'ai_value': ai_value, 'final_value': final_value,
                      'edit_type': _classify(ai_value, final_value), 'match_confidence': 'exact'})
    return diffs


def _diff_room_mode_entry(entry: dict, report_data: dict, section_map: dict, inspection_type: str):
    room = (entry.get('room') or '').strip().lower()
    if room not in section_map:
        return None   # room renamed/removed since the entry was logged — nothing to diff against
    section_id, section_type = section_map[room]
    section_data = report_data.get(section_id) or {}
    deleted_ids = _deleted_ids(section_data)
    fill_fn_name = _infer_fill_fn_name(entry, inspection_type, section_type)

    filled = entry.get('filled') or {}
    all_diffs = []
    for item_id, item_fields in filled.items():
        if not isinstance(item_fields, dict):
            continue
        item_diffs = _diff_item_fields(item_fields, section_data.get(item_id), deleted_ids, item_id, fill_fn_name)
        for d in item_diffs:
            d['item_id'] = item_id
            d['item_name'] = item_fields.get('name')
        all_diffs.extend(item_diffs)

    return {'section_id': section_id, 'section_type': section_type, 'fill_fn_name': fill_fn_name, 'diffs': all_diffs}


def _diff_instant_mode_entry(entry: dict, report_data: dict, section_map: dict, engine, items_cache: dict):
    """
    No item_id in instant-mode logs — only a room/item label string. Resolve
    via case-insensitive (then singular/plural-normalised) match against the
    section's current Item.name. 0 or >1 match -> edit_type='unresolved',
    stored for audit but excluded from golden-fixture promotion and, by
    default, pattern mining.
    """
    room = (entry.get('room') or '').strip().lower()
    item_label = (entry.get('item') or '').strip().lower()
    filled = entry.get('filled') or {}
    if room not in section_map or not item_label:
        return None
    section_id, section_type = section_map[room]

    if section_id not in items_cache:
        items_cache[section_id] = _items_for_section(engine, int(section_id))
    items = items_cache[section_id]

    matches = [i for i in items if i['name'].strip().lower() == item_label]
    if len(matches) != 1:
        matches = [i for i in items if i['name'].strip().lower().rstrip('s') == item_label.rstrip('s')]

    if len(matches) != 1:
        diffs = [
            {'field': k, 'ai_value': v, 'final_value': None, 'edit_type': 'unresolved',
             'match_confidence': 'fuzzy', 'item_id': None, 'item_name': entry.get('item')}
            for k, v in filled.items() if k not in _META_KEYS and k != '_subs'
        ]
        return {'section_id': section_id, 'section_type': section_type, 'fill_fn_name': '_claude_fill_item', 'diffs': diffs}

    item_id = matches[0]['id']
    section_data = report_data.get(section_id) or {}
    deleted_ids = _deleted_ids(section_data)
    diffs = _diff_item_fields(filled, section_data.get(item_id), deleted_ids, item_id, '_claude_fill_item')
    for d in diffs:
        d['item_id'] = item_id
        d['item_name'] = matches[0]['name']
        d['match_confidence'] = 'fuzzy'   # the label->item resolution itself is fuzzy, even if values matched exactly
    return {'section_id': section_id, 'section_type': section_type, 'fill_fn_name': '_claude_fill_item', 'diffs': diffs}


_DIFF_ROW_COLUMNS = [
    'inspection_id', 'log_entry_index', 'log_entry_hash', 'log_entry_ts', 'mode', 'fill_fn_name',
    'section_type', 'room', 'item_id', 'item_name', 'field', 'transcript_excerpt',
    'ai_value', 'final_value', 'edit_type', 'match_confidence',
]


def _build_diff_row_params(inspection_id, log_entry_index, log_entry_ts, mode, fill_fn_name, section_type, room, transcript, diffs) -> list[dict]:
    """Build the flat param dicts for a log entry's diffs — collected across
    (potentially) many entries/inspections and flushed via one batched
    multi-VALUES INSERT (_flush_diff_rows) instead of one round trip per row,
    which is what made the very first mining run against ~600 inspections
    take upwards of 20 minutes (one INSERT per diffed field)."""
    excerpt = (transcript or '')[:500]
    rows = []
    for d in diffs:
        rows.append({
            'inspection_id': inspection_id, 'log_entry_index': log_entry_index,
            'log_entry_hash': _entry_hash(inspection_id, log_entry_index, d.get('item_id'), d['field']),
            'log_entry_ts': log_entry_ts, 'mode': mode, 'fill_fn_name': fill_fn_name,
            'section_type': section_type, 'room': room, 'item_id': d.get('item_id'), 'item_name': d.get('item_name'),
            'field': d['field'], 'transcript_excerpt': excerpt,
            'ai_value': _to_text(d.get('ai_value')), 'final_value': _to_text(d.get('final_value')),
            'edit_type': d['edit_type'], 'match_confidence': d['match_confidence'],
        })
    return rows


def _flush_diff_rows(conn, rows: list[dict], batch_size: int = 200) -> None:
    """One multi-VALUES INSERT per batch instead of one INSERT per row."""
    for start in range(0, len(rows), batch_size):
        chunk = rows[start:start + batch_size]
        value_groups, params = [], {}
        for i, row in enumerate(chunk):
            value_groups.append('(' + ', '.join(f':{col}_{i}' for col in _DIFF_ROW_COLUMNS) + ', now())')
            for col in _DIFF_ROW_COLUMNS:
                params[f'{col}_{i}'] = row[col]
        sql = (
            'INSERT INTO transcription_fill_diffs (' + ', '.join(_DIFF_ROW_COLUMNS) + ', mined_at) VALUES '
            + ', '.join(value_groups) +
            ' ON CONFLICT (inspection_id, log_entry_hash) DO UPDATE SET '
            'final_value = EXCLUDED.final_value, edit_type = EXCLUDED.edit_type, '
            'match_confidence = EXCLUDED.match_confidence, mined_at = now()'
        )
        conn.execute(text(sql), params)


def _promote_if_fully_unchanged(conn, inspection_id, log_entry_index, entry, fill_fn_name, section_type, room, items_snapshot) -> bool:
    existing = conn.execute(text('''
        SELECT id FROM transcription_golden_fixtures
        WHERE source_inspection_id = :iid AND log_entry_index = :idx
    '''), {'iid': inspection_id, 'idx': log_entry_index}).fetchone()
    if existing:
        return False

    filled = entry.get('filled') or {}
    expected = {
        item_id: {k: v for k, v in item_fields.items() if k not in _META_KEYS}
        for item_id, item_fields in filled.items() if isinstance(item_fields, dict)
    }

    conn.execute(text('''
        INSERT INTO transcription_golden_fixtures
            (source_inspection_id, log_entry_index, fill_fn_name, section_type, room_name,
             transcript, items_snapshot_json, expected_filled_json, is_active, created_at)
        VALUES (:iid, :idx, :fn, :st, :room, :transcript, :items, :expected, true, now())
    '''), {
        'iid': inspection_id, 'idx': log_entry_index, 'fn': fill_fn_name, 'st': section_type,
        'room': room, 'transcript': entry.get('transcript') or '',
        'items': json.dumps(items_snapshot), 'expected': json.dumps(expected),
    })
    return True


def run_daily_mining(pool_size: int = 200, force_inspection_id: int | None = None) -> dict:
    engine = get_engine()
    stats = {'inspections_scanned': 0, 'entries_mined': 0, 'diffs_written': 0,
              'fixtures_promoted': 0, 'unresolved_fields': 0}

    ids = [force_inspection_id] if force_inspection_id else _candidate_inspections(engine, pool_size)
    inspections = _load_inspections(engine, ids)
    if not inspections:
        return stats

    ledger_starts = {} if force_inspection_id else _ledger_start_indices(engine, [i.id for i in inspections])

    section_cache = {}   # template_id -> {name.lower(): (id, type)}
    fixed_cache = {}     # inspection_type -> {report_data key: fixed section}
    items_cache = {}     # section_id -> items list

    with engine.connect() as conn:
        for insp in inspections:
            stats['inspections_scanned'] += 1
            if not insp.report_data:
                continue
            try:
                report_data = json.loads(insp.report_data)
            except (json.JSONDecodeError, TypeError):
                continue
            _strip_media(report_data)

            log = report_data.get('_transcriptionLog') or []
            if not log:
                continue

            start_idx = ledger_starts.get(insp.id, 0)
            new_entries = list(enumerate(log))[start_idx:]
            if not new_entries:
                continue

            if insp.template_id not in section_cache:
                section_cache[insp.template_id] = _sections_for_template(engine, insp.template_id)
            section_map = section_cache[insp.template_id]
            if insp.inspection_type not in fixed_cache:
                fixed_cache[insp.inspection_type] = _load_fixed_sections(engine, insp.inspection_type)
            fixed = fixed_cache[insp.inspection_type]

            pending_rows = []
            for idx, entry in new_entries:
                mode = entry.get('mode')
                if mode not in ('room', 'instant'):
                    continue
                # A template room wins over a fixed section of the same name
                fixed_key = _fixed_section_key(entry, fixed)
                if fixed_key and not entry.get('sectionKey') and (entry.get('room') or '').strip().lower() in section_map:
                    fixed_key = None
                if fixed_key:
                    result = _diff_fixed_entry(entry, report_data, fixed_key, fixed)
                elif mode == 'room':
                    result = _diff_room_mode_entry(entry, report_data, section_map, insp.inspection_type)
                else:
                    result = _diff_instant_mode_entry(entry, report_data, section_map, engine, items_cache)
                if result is None or not result['diffs']:
                    continue

                stats['entries_mined'] += 1
                stats['unresolved_fields'] += sum(1 for d in result['diffs'] if d['edit_type'] == 'unresolved')

                pending_rows.extend(_build_diff_row_params(
                    insp.id, idx, _parse_ts(entry.get('timestamp')), mode,
                    result['fill_fn_name'], result['section_type'], entry.get('room'),
                    entry.get('transcript'), result['diffs'],
                ))
                stats['diffs_written'] += len(result['diffs'])

                all_unchanged = all(d['edit_type'] == 'unchanged' and d['match_confidence'] == 'exact' for d in result['diffs'])
                # Fixed sections aren't promoted: their fills depend on the inspection's client names,
                # which the eval harness doesn't have.
                if all_unchanged and mode == 'room' and not fixed_key:
                    section_id = result['section_id']
                    if section_id not in items_cache:
                        items_cache[section_id] = _items_for_section(engine, int(section_id))
                    if _promote_if_fully_unchanged(
                        conn, insp.id, idx, entry, result['fill_fn_name'],
                        result['section_type'], entry.get('room'), items_cache[section_id],
                    ):
                        stats['fixtures_promoted'] += 1

            if pending_rows:
                _flush_diff_rows(conn, pending_rows)
            _upsert_ledger(conn, insp.id, len(log), insp.updated_at)
            conn.commit()

    return stats


def main():
    parser = argparse.ArgumentParser(description='Mine _transcriptionLog vs report_data into transcription_fill_diffs')
    parser.add_argument('--pool-size', type=int, default=200, help='Max inspections to scan per run')
    parser.add_argument('--inspection-id', type=int, default=None, help='Force re-mine a single inspection, ignoring its ledger high-water mark')
    parser.add_argument('--reset-ledger', action='store_true',
                        help='Forget every high-water mark first so ALL completed inspections are re-diffed '
                             '(backfill after changing the diff logic; upserts are idempotent)')
    args = parser.parse_args()

    if args.reset_ledger:
        with get_engine().connect() as conn:
            conn.execute(text('DELETE FROM transcription_mined_inspections'))
            conn.commit()
        print('Ledger cleared — re-mining everything.')

    stats = run_daily_mining(pool_size=args.pool_size, force_inspection_id=args.inspection_id)
    print(
        f"Scanned {stats['inspections_scanned']} inspections, mined {stats['entries_mined']} log entries, "
        f"wrote {stats['diffs_written']} diff rows ({stats['unresolved_fields']} unresolved fields), "
        f"promoted {stats['fixtures_promoted']} new golden fixtures."
    )


if __name__ == '__main__':
    main()
