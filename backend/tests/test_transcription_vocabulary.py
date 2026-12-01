"""Brand and client-name vocabulary, and learning from fixed sections."""
import json
from types import SimpleNamespace

import pytest

import routes.transcribe as tr
import routes.transcription_vocabulary as vocab
from learning import mining
from learning.glossary_mining import build_candidates
from models import Inspection, db

NAMES = ['Yellands Estates Ltd']


def inspection_for(world, company):
    world['client'].company = company
    inspection = Inspection(property_id=world['property'].id, inspection_type='check_in')
    db.session.add(inspection)
    db.session.commit()
    return inspection


@pytest.mark.parametrize('heard,expected', [
    ('Keys collected from yellands estates and returned', 'Keys collected from Yellands Estates and returned'),
    ("Keys collected from Yellen's Estates", 'Keys collected from Yellands Estates'),
    ('Keys returned to Yell and Estates', 'Keys returned to Yellands Estates'),
    ('Keys handed to the Yellands Estate office', 'Keys handed to the Yellands Estates office'),
    ('Keys collected from Yellens and returned to Yellands', 'Keys collected from Yellands and returned to Yellands'),
    ('Managed by yellands estates', 'Managed by Yellands Estates'),
])
def test_client_name_is_corrected(heard, expected):
    assert vocab.correct_names(heard, NAMES) == expected


@pytest.mark.parametrize('text', [
    'Keys collected from tenant and returned to office',
    'Keys collected from client',
    'Keys collected from landlord. Yellow estate car parked outside',
    'Door leads to yellow painted hallway',
    'Scratched from yellowing sealant',
    'Keys collected from Smiths Lettings',
])
def test_other_wording_is_left_alone(text):
    assert vocab.correct_names(text, NAMES) == text


def test_a_generic_client_name_is_never_forced_onto_text():
    assert vocab.correct_names('Keys returned to property', ['Property Lettings']) == 'Keys returned to property'


@pytest.mark.parametrize('heard,brand', [
    ('in desit', 'Indesit'), ('Zanussy', 'Zanussi'), ('beco', 'Beko'), ('bosh', 'Bosch'),
    ('hot point', 'Hotpoint'), ('russel hobs', 'Russell Hobbs'), ('valliant', 'Vaillant'),
    ('Vallaint', 'Vaillant'), ('valiant', 'Vaillant'), ('vail ant', 'Vaillant'), ('vaillant', 'Vaillant'),
    ('bow matic', 'Baumatic'), ('Bomatic', 'Baumatic'), ('boumatik', 'Baumatic'), ('baumatic', 'Baumatic'),
])
def test_misheard_brands_are_corrected_in_transcripts(monkeypatch, heard, brand):
    monkeypatch.setattr(tr, '_load_glossary', lambda: {'rows': [], 'patterns': [], 'vocab': []})
    assert tr._correct_transcript(f'White {heard} oven') == f'White {brand} oven'


def test_ordinary_words_are_not_mistaken_for_brands(monkeypatch):
    monkeypatch.setattr(tr, '_load_glossary', lambda: {'rows': [], 'patterns': [], 'vocab': []})
    text = 'Automatic door, pneumatic closer, hot to the point of use, bar mat, in good order'
    assert tr._correct_transcript(text) == text


def test_approved_auto_replace_entries_actually_replace(monkeypatch):
    monkeypatch.setattr(tr, '_glossary_query_rows', lambda: [
        ('cooke and louis', 'Cooke & Lewis', True, 'brand'), ('chub', 'chubb', False, 'brand')])
    tr.invalidate_glossary_cache()
    try:
        assert tr._correct_transcript('Cooke and Louis hob, chub lock') == 'Cooke & Lewis hob, chub lock'
        assert tr._load_glossary()['vocab'] == ['Cooke & Lewis', 'chubb']
    finally:
        monkeypatch.undo()
        tr.invalidate_glossary_cache()
        tr._glossary_cache.update(rows=[], patterns=[], vocab=[])


def test_whisper_prompt_keeps_commands_brands_and_names_within_budget():
    prompt = vocab.build_whisper_prompt('room', 'Kitchen', learned=['Cooke & Lewis'], names=NAMES)
    assert '"Please Delete"' in prompt and 'Cooke & Lewis, Baumatic, Vaillant, Bosch' in prompt
    assert prompt.endswith('Names: Yellands Estates Ltd.')
    assert len(prompt) <= vocab._WHISPER_PROMPT_CHARS
    assert 'Chubb' in vocab.build_whisper_prompt('keys', 'Keys')
    assert 'Grohe' in vocab.build_whisper_prompt('room', 'En-suite Shower Room')
    for room in ('Kitchen', 'Hallway'):
        assert 'Brands: Baumatic, Vaillant,' in vocab.build_whisper_prompt('room', room)
    assert 'Baumatic' not in vocab.build_whisper_prompt('keys', 'Keys')


def test_rows_added_to_fixed_sections_print_their_values():
    from routes.pdf_generator import _PDFBuilder
    report = SimpleNamespace(rd={'fs_6_meters': {
        '_extra': [{'_eid': 'phone', 'name': 'Solar'}, {'_eid': 'web', 'name': 'Oil', 'reading': '55'},
                   {'_eid': 'both', 'name': 'Heat', 'reading': '', 'locationSerial': 'Loft'}],
        'phone': {'reading': '100', 'locationSerial': 'Garage'},
        'both': {'reading': '7', 'locationSerial': 'Cellar'},
    }})
    rows = _PDFBuilder._extra(report, 'fs_6_meters')
    assert [(r['name'], r['reading'], r.get('locationSerial')) for r in rows] == [
        ('Solar', '100', 'Garage'), ('Oil', '55', None), ('Heat', '7', 'Loft')]
    assert report.rd['fs_6_meters']['_extra'][0] == {'_eid': 'phone', 'name': 'Solar'}   # not mutated


def test_fill_prompts_carry_brands_and_this_inspections_client(app, world, monkeypatch):
    monkeypatch.setattr(tr, '_load_glossary', lambda: {'rows': [], 'patterns': [], 'vocab': []})
    inspection = inspection_for(world, 'Yellands Estates')
    with app.test_request_context():
        tr._set_transcription_context(inspection.id, 'keys', 'Keys')
        prompt = tr._glossary_prompt()
        assert '"Yellands Estates"' in prompt and 'Indesit' in prompt
        filled = tr._correct_names_in({'70': {'description': 'Keys collected from Yellens Estates',
                                              '_subs': [{'_sid': 's1', 'condition': 'Good'}]}})
        assert filled['70']['description'] == 'Keys collected from Yellands Estates'
        assert filled['70']['_subs'] == [{'_sid': 's1', 'condition': 'Good'}]


def test_brand_corrections_are_proposed_after_two_edits():
    from types import SimpleNamespace
    row = lambda i, ai, final: SimpleNamespace(id=i, inspection_id=10, item_name=f'item{i}', field='description',
                                               inspector_id=1, ai_value=ai, final_value=final,
                                               transcript_excerpt=None)
    brand = [row(1, 'lamoner oven', 'lamona oven'), row(2, 'lamoner hob', 'lamona hob')]
    plain = [row(3, 'dado rale', 'dado rail'), row(4, 'dado rale', 'dado rail')]
    assert [key for key, _c in build_candidates(brand + plain, set())] == [('lamoner', 'lamona')]


FIXED = mining._fixed_sections_from([
    {'name': 'Keys', 'columns': ['name', 'description'], 'items': [{'name': 'Access at Check In'}]},
    {'name': 'Off', 'enabled': False, 'columns': ['name']},
    {'name': 'Cleaning Summary', 'columns': ['name', 'cleanliness', 'additional_notes'], 'items': [{'name': 'Oven'}]},
])


def test_fixed_section_keys_match_the_reports():
    assert list(FIXED) == ['fs_0_keys', 'fs_1_cleaning_summary']


def test_a_fixed_room_fill_is_diffed_against_the_finished_report():
    entry = {'mode': 'room', 'room': 'Keys', 'sectionKey': 'fs_0_keys', 'sectionType': 'keys',
             'filled': {'fs_0_0': {'name': 'Access at Check In', 'description': 'Keys from Yellens'}}}
    report = {'fs_0_keys': {'fs_0_0': {'description': 'Keys from Yellands'}}}
    result = mining._diff_fixed_entry(entry, report, mining._fixed_section_key(entry, FIXED), FIXED)
    [diff] = result['diffs']
    assert (diff['field'], diff['edit_type'], diff['match_confidence']) == ('description', 'edited', 'exact')
    assert result['section_type'] == 'keys' and diff['item_name'] == 'Access at Check In'


def test_older_instant_entries_are_matched_by_section_and_row_name():
    entry = {'mode': 'instant', 'room': 'Cleaning Summary', 'item': 'oven', 'filled': {'notes': 'Greesy'}}
    report = {'fs_1_cleaning_summary': {'fs_1_0': {'cleanlinessNotes': 'Greasy'}}}
    key = mining._fixed_section_key(entry, FIXED)
    [diff] = mining._diff_fixed_entry(entry, report, key, FIXED)['diffs']
    assert (diff['field'], diff['final_value'], diff['match_confidence']) == ('cleanlinessNotes', 'Greasy', 'similar')


def test_hidden_fixed_rows_count_as_deleted_and_rooms_are_not_fixed_sections():
    entry = {'mode': 'room', 'sectionKey': 'fs_0_keys', 'filled': {'fs_0_0': {'description': 'x'}}}
    result = mining._diff_fixed_entry(entry, {'fs_0_keys': {'_hidden': ['fs_0_0']}}, 'fs_0_keys', FIXED)
    assert result['diffs'][0]['edit_type'] == 'deleted'
    assert mining._fixed_section_key({'room': 'Kitchen'}, FIXED) is None
    assert mining._fixed_section_key({'room': 'Keys', 'sectionKey': '123'}, FIXED) is None


def test_mining_run_covers_fixed_sections(monkeypatch):
    """The whole job, on an in-memory database: a fixed entry produces diff rows."""
    from sqlalchemy import create_engine, text
    engine = create_engine('sqlite://')
    log = [{'mode': 'room', 'room': 'Keys', 'sectionKey': 'fs_0_keys', 'sectionType': 'keys', 'transcript': 't',
            'filled': {'fs_0_0': {'description': 'Yellens'}}}]
    report = {'_transcriptionLog': log, 'fs_0_keys': {'fs_0_0': {'description': 'Yellens'}}}
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE system_settings (key TEXT, value TEXT)'))
        conn.execute(text('INSERT INTO system_settings VALUES (:k, :v)'), {
            'k': 'fixed_sections', 'v': json.dumps([{'name': 'Keys', 'columns': ['name', 'description']}])})
        conn.execute(text('CREATE TABLE sections (id INTEGER, name TEXT, section_type TEXT, template_id INTEGER)'))
    written = []
    monkeypatch.setattr(mining, 'get_engine', lambda: engine)
    monkeypatch.setattr(mining, '_load_inspections', lambda e, ids: [__import__('types').SimpleNamespace(
        id=1, updated_at=None, template_id=1, inspection_type='check_in', report_data=json.dumps(report))])
    monkeypatch.setattr(mining, '_flush_diff_rows', lambda conn, rows: written.extend(rows))
    monkeypatch.setattr(mining, '_upsert_ledger', lambda *a: None)
    stats = mining.run_daily_mining(force_inspection_id=1)
    assert stats['diffs_written'] == 1 and stats['fixtures_promoted'] == 0
    assert (written[0]['section_type'], written[0]['edit_type']) == ('keys', 'unchanged')
