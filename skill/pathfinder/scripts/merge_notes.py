#!/usr/bin/env python3
"""merge_notes.py - join note batches into one notes.json.

    python3 merge_notes.py --dir <knowledge dir> [parts ...]

Parts are JSON files or folders of them; the default is <dir>/notes.d/*.json, read in name order, so several
authors (or parallel helpers) can each write their own batch. Later files win on a duplicate key, and the
duplicate is reported. Entries already in notes.json are kept unless a part overrides them. Reports invalid JSON
with the file name, keys without a "#", and notes long enough to be cut on the page.
"""
import argparse, glob, json, os, sys

LIMIT = {'s': 300, 'bc': 360, 'cb': 300}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--dir', required=True); ap.add_argument('parts', nargs='*'); ap.add_argument('--fresh', action='store_true', help='ignore what is already in notes.json')
    a = ap.parse_args(); d = os.path.abspath(a.dir); dest = os.path.join(d, 'notes.json'); files = []
    for p in a.parts or [os.path.join(d, 'notes.d')]:
        files += sorted(glob.glob(os.path.join(p, '*.json'))) if os.path.isdir(p) else [p]
    files = [f for f in files if os.path.abspath(f) != dest]
    if not files: sys.exit('No note batches found. Put them in <dir>/notes.d/ or name them on the command line.')
    out = {}
    if os.path.exists(dest) and not a.fresh:
        try: out = json.load(open(dest, encoding='utf-8'))
        except ValueError as e: sys.exit(f'{dest}: {e}')
    base = set(out); seen = {}
    for f in files:
        try: part = json.load(open(f, encoding='utf-8'))
        except (OSError, ValueError) as e: sys.exit(f'{f}: {e}')
        if not isinstance(part, dict): sys.exit(f'{f}: expected an object of "path#name" keys')
        for k, v in part.items():
            if '#' not in k: print(f'  {f}: key without "#": {k}')
            if not isinstance(v, dict): print(f'  {f}: {k} is not an object, skipped'); continue
            if k in seen: print(f'  duplicate {k}: {os.path.basename(f)} replaces {os.path.basename(seen[k])}')
            seen[k] = f
            for field, lim in LIMIT.items():
                if isinstance(v.get(field), str) and len(v[field]) > lim: print(f'  long {field} ({len(v[field])} characters): {k}')
            out[k] = dict(out.get(k) or {}, **v) if k in base and k not in seen else v
    with open(dest, 'w', encoding='utf-8') as fh: json.dump(out, fh, indent=1, ensure_ascii=False)
    print(f'{len(out)} notes in {dest} from {len(files)} batches')


if __name__ == '__main__':
    main()
