"""
Brand and name vocabulary for dictation: what Whisper is primed with, the known
brand mis-hearings that are corrected outright, and the client-name correction
used on transcripts and in AI Proofread.

Pure functions only (no Flask, database or API clients), so the learning agent
can import it too.
"""
import difflib
import re

# ── Brands ───────────────────────────────────────────────────────────────────
# Most common first: the Whisper prompt has room for only the first few dozen.
BRANDS = {
    'appliance': [
        'Bosch', 'Beko', 'Indesit', 'Hotpoint', 'Zanussi', 'AEG', 'Neff', 'Smeg', 'Siemens',
        'Electrolux', 'Samsung', 'LG', 'Miele', 'Whirlpool', 'Lamona', 'CDA', 'Hisense', 'Haier',
        'Candy', 'Hoover', 'Rangemaster', 'Blomberg', 'Baumatic', 'Bertazzoni', 'Gaggenau',
        'Liebherr', 'Fisher & Paykel', 'Stoves', 'Britannia', 'Leisure', 'Russell Hobbs',
        'Morphy Richards', 'DeLonghi', 'Dualit', 'Breville', 'Kenwood', 'Dyson', 'Tefal',
    ],
    'heating': ['Worcester', 'Vaillant', 'Baxi', 'Ideal', 'Glow-worm', 'Potterton', 'Viessmann',
                'Hive', 'Nest', 'Drayton', 'Honeywell', 'Dimplex'],
    'bathroom': ['Grohe', 'Hansgrohe', 'Mira', 'Triton', 'Aqualisa', 'Bristan', 'Crosswater',
                 'Ideal Standard', 'Armitage Shanks', 'Roca', 'VitrA', 'Hudson Reed', 'Duravit',
                 'Geberit', 'Merlyn'],
    'locks': ['Yale', 'Chubb', 'Union', 'Banham', 'ERA', 'Ingersoll', 'Abus', 'Mul-T-Lock', 'Ultion'],
    'alarms': ['Aico', 'FireAngel', 'Kidde', 'Honeywell', 'Ei Electronics'],
}
ALL_BRANDS = list(dict.fromkeys(b for group in BRANDS.values() for b in group))
# Reported by clerks as regularly wrong: always given a place in the Whisper prompt
_OFTEN_MISHEARD = ['Baumatic', 'Vaillant']

# Brand names that are also ordinary words: seeing one proves nothing.
_AMBIGUOUS = {'candy', 'hoover', 'leisure', 'stoves', 'nest', 'hive', 'ideal', 'union', 'era', 'mira'}

# Speech-to-text mis-hearings that never mean anything else in an inventory, so they are safe to
# correct outright ("valiant" is a real word, but not one a property report uses).
BRAND_MISHEARINGS = [(re.compile(pattern, re.I), brand) for pattern, brand in (
    (r'\bin[\s-]?d[ei]s+[ei]t\b|\bindasit\b|\bindecit\b', 'Indesit'),
    (r'\bzan+u[sz]+(?:i|y|ie|ee)\b', 'Zanussi'),
    (r'\bbec(?:k)?o\b', 'Beko'),
    (r'\bbosh\b', 'Bosch'),
    (r'\bhot[\s-]point\b', 'Hotpoint'),
    (r'\belectro[\s-]lux\b', 'Electrolux'),
    (r'\brange[\s-]master\b', 'Rangemaster'),
    (r'\brussel+[\s-]?hob+s?\b', 'Russell Hobbs'),
    (r'\bmorph(?:y|ey|ie)[\s-]richard\'?s?\b', 'Morphy Richards'),
    (r'\bmeile\b', 'Miele'),
    (r'\bhans[\s-]gro(?:he|hay|w)\b|\bhansgrow\b', 'Hansgrohe'),
    (r'\b(?:vaill?ant|vaill?aint|vaillent|vailiant|vall?iant|vall?aint|vallant|valient|veillant|vaylant)\b'
     r'|\b(?:vale|vail|val)[\s-](?:ant|iant|lant|liant)\b', 'Vaillant'),
    (r'\b(?:bau|bou|bow|boa|boo|bo|baw|bar)[\s-]?m[ae]tt?[iy](?:c|ck|k|que)\b', 'Baumatic'),
    (r'\bfire[\s-]angel\b', 'FireAngel'),
)]

BRAND_RULE = (
    ' BRAND NAMES: speech-to-text often mangles makes. Where a word or phrase sits where a make '
    'would be named (beside an appliance, tap, shower, boiler, lock or alarm) and is clearly a '
    'mis-hearing of one of these (e.g. "bow matic" is Baumatic, "valiant" is Vaillant), write the '
    'brand correctly: ' + ', '.join(ALL_BRANDS) + '. '
    'Never add a brand that was not said, and leave the words as they are if unsure.'
)


def brands_for(section_type: str = '', section_name: str = '') -> list:
    """The brands most likely to be said in this section."""
    section_type = section_type or ''
    name = (section_name or '').lower()
    if section_type == 'keys':
        groups = ['locks']
    elif section_type in ('smoke_alarms', 'fire_door_safety', 'health_safety'):
        groups = ['alarms', 'heating']
    elif section_type == 'meter_readings':
        groups = []
    elif re.search(r'bath|shower|en[\s-]?suite|\bwc\b|toilet|cloak', name):
        groups = ['bathroom']
    elif re.search(r'kitchen|utility|laundry', name):
        groups = ['appliance', 'heating']
    else:
        groups = ['appliance', 'locks', 'heating']
    brands = [b for g in groups for b in BRANDS[g]]
    return list(dict.fromkeys([b for b in _OFTEN_MISHEARD if b in brands or 'appliance' in groups] + brands))


def is_brand(phrase: str) -> bool:
    """True if the phrase contains an unmistakable brand name."""
    text = ' '.join(str(phrase or '').casefold().split())
    return any(
        re.search(r'(?<!\w)' + re.escape(b.casefold()) + r'(?!\w)', text)
        for b in ALL_BRANDS if b.casefold() not in _AMBIGUOUS
    )


def find_brand_corrections(text: str) -> list:
    """[(start, end, brand)] for known mis-hearings that aren't already spelt correctly."""
    return [
        (m.start(), m.end(), brand)
        for pattern, brand in BRAND_MISHEARINGS
        for m in pattern.finditer(text or '')
        if m.group(0) != brand
    ]


# ── Client names ─────────────────────────────────────────────────────────────
_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*|&")
_JOINED_RE = re.compile(r"^[ \t\-'’]*$")          # words of one name have nothing else between them
_SUFFIX_RE = re.compile(r'[\s,]+(?:ltd|limited|llp|plc)\.?\s*$', re.I)
_SENTENCE_END_RE = re.compile(r'[.!?;\n]')
# A mis-heard name is only corrected in a sentence about handing keys over, straight after one of
# the words that introduces who they went to or came from.
_HANDOVER_RE = re.compile(r'\b(?:keys?|fobs?|collect(?:ed|ion)?|return(?:ed)?|handed|received|dropped)\b', re.I)
_CUES = {'from', 'to', 'by', 'with', 'at', 'via'}
_CONNECTORS = {'and', 'on', 'the', 'at', 'to', 'from', 'by', 'with', 'of', 'in', 'for'}
_GENERIC = _CONNECTORS | {
    'tenant', 'tenants', 'landlord', 'landlords', 'office', 'client', 'clients', 'agent', 'agents',
    'agency', 'property', 'properties', 'manager', 'management', 'concierge', 'reception',
    'estate', 'estates', 'lettings', 'letting', 'homes', 'home', 'house', 'london', 'group',
}
_NAME_THRESHOLD = 0.84
_SHORT_NAME_THRESHOLD = 0.8   # one word has less to compare, so one slip costs it more


def _squash(text: str) -> str:
    return re.sub(r'[^a-z0-9]', '', text.lower().replace('&', 'and'))


def _name_forms(names) -> list:
    """[(correct spelling, squashed, word count, is_full_name)]. A multi-word name is also matched
    by its distinctive first word, since clerks often say just that."""
    forms = []
    for name in names or []:
        full = _SUFFIX_RE.sub('', ' '.join(str(name or '').split()))
        words = _WORD_RE.findall(full)
        if len(_squash(full)) < 4 or all(w.lower() in _GENERIC for w in words):
            continue
        forms.append((full, _squash(full), len(words), True))
        if len(words) > 1 and len(words[0]) >= 5 and words[0].lower() not in _GENERIC:
            forms.append((words[0], _squash(words[0]), 1, False))
    return forms


def _in_handover_sentence(text: str, start: int) -> bool:
    before = _SENTENCE_END_RE.split(text[:start])[-1]
    after = _SENTENCE_END_RE.split(text[start:])[0]
    return bool(_HANDOVER_RE.search(before + after))


def find_name_corrections(text: str, names) -> list:
    """[(start, end, correct name)] where `text` has a client name misspelt, mis-heard or
    mis-capitalised. Non-overlapping, in order."""
    forms = _name_forms(names)
    if not text or not forms:
        return []
    words = list(_WORD_RE.finditer(text))
    out, taken_to = [], 0
    for i, word in enumerate(words):
        if word.start() < taken_to:
            continue
        prior = [w.group(0).lower() for w in words[max(i - 2, 0):i]]
        cued = bool(prior) and (prior[-1] in _CUES or (prior[-1] == 'the' and len(prior) > 1 and prior[0] in _CUES))
        cued = cued and _in_handover_sentence(text, word.start())
        best = None   # (full name, score, exact word count, end, correct)
        for correct, target, count, is_full in forms:
            for size in ((count, count - 1, count + 1) if is_full else (1,)):
                window = words[i:i + size] if size > 0 else []
                if len(window) != size or not window:
                    continue
                if any(not _JOINED_RE.match(text[a.end():b.start()]) for a, b in zip(window, window[1:])):
                    continue
                lowered = [w.group(0).lower() for w in window]
                if lowered[0] in _CONNECTORS or lowered[-1] in _CONNECTORS or all(w in _GENERIC for w in lowered):
                    continue
                end = window[-1].end()
                heard = _squash(text[word.start():end])
                if heard == target:
                    # Exactly the name: fix its capitals/punctuation. Anywhere for a full
                    # multi-word name, otherwise only where a name is clearly meant.
                    if not (cued or (is_full and count > 1)):
                        continue
                    score = 1.0
                else:
                    if not cued or len(target) < 5:
                        continue
                    score = difflib.SequenceMatcher(None, heard, target).ratio()
                    if score < (_NAME_THRESHOLD if is_full else _SHORT_NAME_THRESHOLD):
                        continue
                # The full name beats its first word alone: "Yellands Estate" means the company
                candidate = (is_full, score, size == count, end, correct)
                if best is None or candidate[:3] > best[:3]:
                    best = candidate
        if best:
            *_rank, end, correct = best
            taken_to = end
            if text[word.start():end] != correct:
                out.append((word.start(), end, correct))
    return out


def apply_corrections(text: str, corrections: list) -> str:
    for start, end, replacement in sorted(corrections, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def correct_names(text: str, names) -> str:
    return apply_corrections(text, find_name_corrections(text, names))


def names_rule(names) -> str:
    if not names:
        return ''
    listed = ', '.join(f'"{n}"' for n in names)
    return (f' NAMES FOR THIS INSPECTION: the client is {listed}. Whenever the clerk names them, '
            'including anything that sounds like a mis-hearing of the name, spell it exactly like '
            'that. Never insert a name that was not said, and keep words such as "client" or '
            '"landlord" when that is what was said.')


# ── Whisper prompt ───────────────────────────────────────────────────────────
# Whisper reads only the last ~224 tokens of its prompt, so it is kept short and ordered with the
# least important text first.
_WHISPER_PROMPT_CHARS = 760
_WHISPER_BASE = (
    'UK property inventory inspection dictation. '
    'Vocabulary: serial number, skirting board, coving, architrave, induction hob, extractor fan, '
    'UPVC, double glazed, thermostatic, TRV, fair wear and tear, in good order. '
    'Commands to preserve exactly: "Delete item", "Please Delete", "Add sub item", "Additional item", '
    '"Add additional item", "Return to", "Amend description", "Amend condition", '
    '"Add to description", "Add to condition", "Amend", "Add".'
)


def build_whisper_prompt(section_type: str = '', section_name: str = '', learned=(), names=()) -> str:
    """Base vocabulary and commands, then as many brands as fit (approved learned spellings
    first), then this inspection's client names."""
    tail = f' Names: {", ".join(names)}.' if names else ''
    room = _WHISPER_PROMPT_CHARS - len(_WHISPER_BASE) - len(tail) - len(' Brands: .')
    picked = []
    for term in dict.fromkeys([*learned, *brands_for(section_type, section_name)]):
        if len(', '.join(picked + [term])) <= room:
            picked.append(term)
    brands = f' Brands: {", ".join(picked)}.' if picked else ''
    return _WHISPER_BASE + brands + tail
