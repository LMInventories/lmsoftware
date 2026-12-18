from routes.transcribe import _drop_unspoken_items

APPLIANCES = [
    {'id': '455', 'name': 'Washing Machine'}, {'id': '457', 'name': 'Dishwasher'},
    {'id': '458', 'name': 'Fridge-Freezer'}, {'id': '459', 'name': 'Extractor'},
    {'id': '463', 'name': 'Boiler'},
]
TRANSCRIPT = 'extractor, chrome integrated extractor, tested for power, boiler, white main boiler, tested for power.'


def test_unspoken_items_are_dropped():
    filled = {i['id']: {'name': i['name'], 'condition': 'Tested for power'} for i in APPLIANCES}
    out = _drop_unspoken_items(filled, TRANSCRIPT, APPLIANCES)
    assert set(out) == {'459', '463'}


def test_mishearing_and_delete_survive():
    items = [{'id': '1', 'name': 'Ceiling'}, {'id': '2', 'name': 'Built-in Storage'}]
    filled = {'1': {'name': 'Ceiling', 'description': 'Painted white'},
              '2': {'name': 'Built-in Storage', '_delete': True}}
    assert set(_drop_unspoken_items(filled, 'sealing, painted white', items)) == {'1', '2'}


def test_delete_item_command_is_normalised():
    from routes.transcribe import _TRANSCRIPT_CORRECTIONS, _detect_edit_mode
    def fix(t):
        for p, r in _TRANSCRIPT_CORRECTIONS:
            t = p.sub(r, t)
        return t
    assert fix('Built-in storage, delete item.') == 'Built-in storage, please delete.'
    assert fix('Smoke alarms, delete this item') == 'Smoke alarms, please delete'
    assert 'delete' in fix('serial number deleted from label')  # bare/other forms untouched
    assert 'please delete' not in fix('serial number deleted from label')
    assert _detect_edit_mode('Delete item')[0] == 'delete'
