#!/usr/bin/env python3
"""
Compare speech-to-text models (and, optionally, the Claude fill model) on your own recordings.

Nothing here touches production data. Run it wherever OPENAI_API_KEY (and, for --fill,
ANTHROPIC_API_KEY) are set. The recordings are not stored by the app, so record a few
clips first (10-20 is plenty, ideally a mix of rooms, fast/quiet/noisy speech).

Folder layout:
    clips/kitchen-1.webm
    clips/kitchen-1.txt      <- OPTIONAL: what was actually said (reference). Without it the
                                script still reports time and cost, and shows the transcripts
                                side by side so you can judge by eye.
    clips/kitchen-1.item     <- OPTIONAL (--fill only): item label, e.g. "Oven"
    clips/kitchen-1.room     <- OPTIONAL (--fill only): room name, e.g. "Kitchen"

Usage:
    python compare.py clips/                      # speech-to-text models only
    python compare.py clips/ --models whisper-1,gpt-4o-mini-transcribe,gpt-transcribe
    python compare.py clips/ --fill --fill-models claude-haiku-4-5,claude-haiku-5-5

Output: a table on screen plus compare_results.json / compare_results.csv next to the clips.
"""
import argparse, csv, json, os, re, subprocess, sys, time
from pathlib import Path

AUDIO_EXT = {'.webm', '.ogg', '.mp4', '.mp3', '.wav', '.flac', '.m4a', '.aac'}

# USD per minute of audio (list prices, Dec 2026). Token-billed models are OpenAI's own
# per-minute estimates; check the real invoice for the truth.
STT_PER_MIN = {
    'whisper-1': 0.006,
    'gpt-transcribe': 0.0045,
    'gpt-4o-mini-transcribe': 0.003,
    'gpt-4o-transcribe': 0.006,
}
# USD per million tokens (input, output)
CLAUDE_PER_M = {
    'claude-haiku-4-5': (1.00, 5.00),
    'claude-haiku-5-5': (0.10, 0.50),
    'claude-sonnet-5-5': (2.00, 10.00),
}


def norm(text):
    text = text.lower().replace('&', ' and ')
    text = re.sub(r"[^a-z0-9' ]+", ' ', text)
    return text.split()


def wer(ref, hyp):
    """Word error rate via edit distance. Returns None if there is no reference."""
    r, h = norm(ref), norm(hyp)
    if not r:
        return None
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hw in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw))
        prev = cur
    return prev[-1] / len(r)


def audio_seconds(path):
    try:
        out = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
            capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except Exception:
        return 0.0


def transcribe(client, model, path, prompt):
    kwargs = dict(model=model, language='en')
    if prompt:
        kwargs['prompt'] = prompt
    # whisper-1 supports verbose_json; the newer models only json/text.
    if model == 'whisper-1':
        kwargs['response_format'] = 'verbose_json'
    with open(path, 'rb') as f:
        t0 = time.perf_counter()
        resp = client.audio.transcriptions.create(file=f, **kwargs)
        elapsed = time.perf_counter() - t0
    return str(resp.text).strip(), elapsed


def run_stt(clips, models, prompt):
    import openai
    client = openai.OpenAI()
    rows = []
    for clip in clips:
        ref_path = clip.with_suffix('.txt')
        ref = ref_path.read_text().strip() if ref_path.exists() else None
        secs = audio_seconds(clip)
        for model in models:
            try:
                text, took = transcribe(client, model, clip, prompt)
                err = None
            except Exception as e:  # keep going; one model may not accept the format
                text, took, err = '', 0.0, f'{type(e).__name__}: {e}'[:200]
            rows.append({
                'clip': clip.name, 'model': model, 'audio_s': round(secs, 1),
                'seconds': round(took, 2), 'wer': None if (ref is None or err) else round(wer(ref, text), 3),
                'cost_usd': round(secs / 60 * STT_PER_MIN.get(model, 0), 5),
                'transcript': text, 'reference': ref, 'error': err,
            })
            print(f'  {clip.name:28} {model:24} {took:5.2f}s  '
                  f'WER={rows[-1]["wer"]}  {err or ""}', flush=True)
    return rows


def run_fill(clips, fill_models, stt_rows, stt_model):
    """Re-run the Claude fill step with each model over the same transcripts."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
    import routes.transcribe as T
    by_clip = {r['clip']: r for r in stt_rows if r['model'] == stt_model and not r['error']}
    rows = []
    for clip in clips:
        base = by_clip.get(clip.name)
        if not base:
            continue
        transcript = base['reference'] or base['transcript']
        label = clip.with_suffix('.item').read_text().strip() if clip.with_suffix('.item').exists() else 'Item'
        room = clip.with_suffix('.room').read_text().strip() if clip.with_suffix('.room').exists() else ''
        for m in fill_models:
            T.CLAUDE_FILL_MODEL = m
            t0 = time.perf_counter()
            result, usage, err = {}, None, None
            try:
                out = T._claude_fill_item(transcript, label, room)
                result, message = out if isinstance(out, tuple) else (out, None)
                usage = getattr(message, 'usage', None)
            except Exception as e:  # e.g. a model that rejects the app's JSON prefill
                err = f'{type(e).__name__}: {e}'[:200]
            took = time.perf_counter() - t0
            tin = getattr(usage, 'input_tokens', 0) or 0
            tout = getattr(usage, 'output_tokens', 0) or 0
            pin, pout = CLAUDE_PER_M.get(m, (0, 0))
            rows.append({
                'clip': clip.name, 'fill_model': m, 'seconds': round(took, 2),
                'description': (result or {}).get('description'), 'condition': (result or {}).get('condition'),
                'cost_usd': round(tin / 1e6 * pin + tout / 1e6 * pout, 6), 'error': err,
            })
            print(f'  {clip.name:28} {m:20} {took:5.2f}s  {err or ""}', flush=True)
    return rows


def summarise(rows, key):
    out = {}
    for r in rows:
        s = out.setdefault(r[key], {'n': 0, 'seconds': 0.0, 'cost': 0.0, 'wer': [], 'errors': 0})
        s['n'] += 1
        s['seconds'] += r['seconds']
        s['cost'] += r['cost_usd']
        s['errors'] += 1 if r['error'] else 0
        if r.get('wer') is not None:
            s['wer'].append(r['wer'])
    print(f'\n{key:26} clips  avg s   total $     avg WER   errors')
    for k, s in out.items():
        avg_wer = f'{sum(s["wer"]) / len(s["wer"]):.3f}' if s['wer'] else '  n/a'
        print(f'{k:26} {s["n"]:5}  {s["seconds"] / max(s["n"], 1):5.2f}  {s["cost"]:9.5f}  {avg_wer:>8}  {s["errors"]:6}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--models', default='whisper-1,gpt-transcribe,gpt-4o-mini-transcribe')
    ap.add_argument('--prompt', default='', help='Optional vocabulary prompt, as the app sends to Whisper')
    ap.add_argument('--fill', action='store_true', help='Also compare Claude fill models')
    ap.add_argument('--fill-models', default='claude-haiku-4-5,claude-haiku-5-5')
    a = ap.parse_args()

    folder = Path(a.folder)
    clips = sorted(p for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXT)
    if not clips:
        sys.exit(f'No audio files found in {folder}')
    if not os.environ.get('OPENAI_API_KEY'):
        sys.exit('OPENAI_API_KEY is not set')

    models = [m.strip() for m in a.models.split(',') if m.strip()]
    print(f'{len(clips)} clips x {len(models)} models')
    rows = run_stt(clips, models, a.prompt)
    summarise(rows, 'model')

    fill_rows = []
    if a.fill:
        if not os.environ.get('ANTHROPIC_API_KEY'):
            sys.exit('ANTHROPIC_API_KEY is not set (needed for --fill)')
        fill_rows = run_fill(clips, [m.strip() for m in a.fill_models.split(',')], rows, models[0])
        for r in fill_rows:
            r['wer'] = None
        summarise(fill_rows, 'fill_model')

    (folder / 'compare_results.json').write_text(json.dumps({'stt': rows, 'fill': fill_rows}, indent=2))
    with open(folder / 'compare_results.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f'\nSaved {folder}/compare_results.json and .csv')


if __name__ == '__main__':
    main()
