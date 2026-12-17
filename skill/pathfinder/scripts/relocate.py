#!/usr/bin/env python3
"""relocate.py - write the line numbers the build found back into flows.json and requirements.json.

    python3 relocate.py --dir <knowledge dir> [--all]

After a build, a reference whose symbol moved a few lines is marked "relocated" in snapshot.json and the page
already links to the right line. This copies those lines into the authored files so the next build verifies
them. References marked "located" (found far from the cited line) are listed but not changed unless --all is
given: read each one first, because the same text may occur in a different function. "unverified" references
are always left for you to fix.
"""
import argparse, json, os, sys


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--dir', required=True); ap.add_argument('--all', action='store_true', help='also accept references found elsewhere in the file')
    a = ap.parse_args(); d = os.path.abspath(a.dir)
    try: snap = json.load(open(os.path.join(d, 'snapshot.json'), encoding='utf-8'))
    except OSError: sys.exit('No snapshot.json: run build_page.py with --repo first.')
    take = ('relocated', 'located') if a.all else ('relocated',)
    for name, built, groups in (('flows.json', snap.get('flows') or [], lambda x: x.get('steps') or []), ('requirements.json', snap.get('reqs') or [], lambda x: x.get('rules') or [])):
        path = os.path.join(d, name)
        if not os.path.exists(path) or not built: continue
        doc = json.load(open(path, encoding='utf-8')); items = doc if isinstance(doc, list) else next(iter(v for v in doc.values() if isinstance(v, list)), [])
        by = {x.get('id'): x for x in built}; moved = 0; todo = []
        for it in items:
            b = by.get(it.get('id'))
            if not b: continue
            for g, bg in zip(groups(it), groups(b)):
                for e, be in zip(g.get('ev') or [], bg.get('ev') or []):
                    st = be.get('st')
                    if st in take and e.get('l') != be.get('l'): e['l'] = be['l']; moved += 1
                    elif st in ('located', 'unverified'): todo.append(f"  {st:10s} {it.get('id')}: {e.get('p')}:{e.get('l')}  {e.get('s')!r}" + (f"  (found at line {be.get('l')})" if st == 'located' else ''))
        if moved:
            with open(path, 'w', encoding='utf-8') as fh: json.dump(doc, fh, indent=1, ensure_ascii=False)
        print(f'{name}: {moved} line numbers updated' + (f', {len(todo)} to read by hand:' if todo else '')); print('\n'.join(todo[:40]) if todo else '', end='\n' if todo else '')


if __name__ == '__main__':
    main()
