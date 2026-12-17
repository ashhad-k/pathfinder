#!/usr/bin/env python3
"""build_page.py - merge the scan with the authored knowledge, check it, and write the Pathfinder page.

    python3 build_page.py --dir <knowledge dir> [--repo PATH] [--out pathfinder.html] [--strict]

Reads from the knowledge dir:
    scan.json     written by scan_repo.py                                   (required)
    notes.json    {"path#exportName": {"s": "...", "cb": "...", "bc": "..."}}  notes on exports
    flows.json    [ {id, title, part, sub, lanes, steps}, ... ]                walk-throughs
    requirements.json  [ {id, title, area, need, how, rules: [{r, is, ev}]}, ... ]  business requirements and the code behind each rule
    overview.json      {what, diagrams: [{id, title, n, e}], run, first, terms, conventions, envs}   the Start here view
    extra.json    hand corrections: routes, events, eventNotes, nodes, code, cfg
Writes:
    snapshot.json       the complete snapshot (also what "Compare with an earlier snapshot" loads)
    pathfinder.html   the page, self-contained
    worklist.md, notes.todo.json   what to read and write next
"""
import argparse, collections, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rp_common as C

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, '..', 'assets', 'pathfinder.template.html')


def load(path, default=None):
    if not os.path.exists(path): return default
    try:
        with open(path, encoding='utf-8') as fh: return json.load(fh)
    except ValueError as e:
        sys.exit(f'{path} is not valid JSON: {e}')


def apply_notes(snap, notes):
    """notes.json keys are "path#name" (add "@line" when a file exports the same name twice)."""
    if not notes: return 0, []
    idx = {}
    for c in snap['code']:
        idx.setdefault(f'{c["p"]}#{c["n"]}', []).append(c); idx[f'{c["p"]}#{c["n"]}@{c["l"]}'] = [c]
    used = 0; missing = []
    for key, val in notes.items():
        if key.startswith('_') or not isinstance(val, dict): continue
        hit = idx.get(key)
        if not hit: missing.append(key); continue
        for c in hit:
            for k in ('s', 'cb', 'bc'):
                if isinstance(val.get(k), str) and val[k].strip(): c[k] = C.squeeze(val[k], C.CAPS[k] + 80)
        used += 1
    return used, missing


def apply_extra(snap, extra):
    if not extra: return []
    log = []; N = snap['modules']['nodes']; byp = {n['p']: n for n in N}
    for p, patch in (extra.get('nodes') or {}).items():                 # {"path": {"g": "...", "a": "...", "sl": "..."}}
        if p in byp: byp[p].update({k: v for k, v in patch.items() if k in ('g', 'a', 'sl', 'ext')})
        else: log.append(f'extra.nodes: {p} is not a scanned file')
    R = snap['routes']
    for r in (extra.get('routes') or []):                               # full route objects; same method and path replaces
        r = dict({'cedar': None, 'how': None, 'expr': None, 'res': None, 'enf': 0, 'owner': None, 'px': 1, 'line': 1}, **r)
        if r.get('cedar') and not r.get('how'): r['how'] = 'route'
        R['list'] = [x for x in R['list'] if not (x['m'] == r['m'] and x['path'] == r['path'])] + [r]
    plog = []
    for patch in (extra.get('routePatches') or []):                     # {"match": {"file": "...", "path": "/x*"}, "set": {"owner": "..."}}
        import fnmatch
        m = patch.get('match') or {}; n = 0
        for x in R['list']:
            if all(str(x.get(k)) == str(v) or fnmatch.fnmatchcase(str(x.get(k)), str(v)) for k, v in m.items()): x.update(patch.get('set') or {}); n += 1
        plog.append((m, n))
    if len(plog) <= 8: log += [f'extra.routePatches: {m} matched {n} routes' for m, n in plog]
    else: log.append(f'extra.routePatches: {len(plog)} patches, {sum(1 for _, n in plog if n)} matched a route' + ''.join(f'; no match: {m}' for m, n in plog if not n)[:400])
    drop = set(extra.get('removeRoutes') or [])
    if drop: R['list'] = [x for x in R['list'] if f'{x["m"]} {x["path"]}' not in drop]
    Ev = snap['events']
    for t in ((extra.get('events') or {}).get('types') or []):
        t = dict({'expr': None, 'resolved': 1, 'label': t.get('type', ''), 'desc': '', 'src': 'unknown', 'line': 0, 'refs': []}, **t)
        Ev['types'] = [x for x in Ev['types'] if x['type'] != t['type']] + [t]
    for s in ((extra.get('events') or {}).get('subscriptions') or []):
        s = dict({'name': s.get('fn', ''), 'types': [], 'enabled': 'true', 'actions': [], 'onboarding': 0, 'l': 1}, **s)
        Ev['subscriptions'] = [x for x in Ev['subscriptions'] if not (x['fn'] == s['fn'] and x['p'] == s['p'])] + [s]
    for c in ((extra.get('events') or {}).get('consumers') or []):
        c = dict({'keys': [], 'actions': [], 'events': [], 'required': []}, **c)
        Ev['consumers'] = [x for x in Ev['consumers'] if x['p'] != c['p']] + [c]
    drop = set((extra.get('events') or {}).get('remove') or [])
    if drop:
        Ev['types'] = [t for t in Ev['types'] if t['type'] not in drop]
        for s in Ev['subscriptions']: s['types'] = [t for t in s['types'] if t not in drop]
        Ev['subscriptions'] = [s for s in Ev['subscriptions'] if s['types']]
        for c in Ev['consumers']: c['events'] = [t for t in c['events'] if t not in drop]
    names = {t['type']: t for t in Ev['types']}
    for name, note in (extra.get('eventNotes') or {}).items():          # {"type": "description"} or {"type": {"label", "desc", "src"}}
        t = names.get(name)
        if not t: log.append(f'extra.eventNotes: no event type {name}'); continue
        if isinstance(note, str): t['desc'] = C.squeeze(note, 260)
        else: t.update({k: C.squeeze(v, 260) for k, v in note.items() if k in ('label', 'desc', 'src')})
    for c in (extra.get('code') or []):                                 # extra exports, same shape as snapshot code entries
        c = dict({'k': 'f', 'l': 1, 's': '', 'cb': '', 'bc': ''}, **c)
        snap['code'] = [x for x in snap['code'] if not (x['p'] == c['p'] and x['n'] == c['n'])] + [c]
    C.deep_merge(snap['cfg'], extra.get('cfg') or {})
    return log


DOC_WORDS = [('glossary', 9), ('requirement', 9), ('how-it-works', 9), ('how_it_works', 9), ('prd', 8), ('spec', 8), ('decision', 8), ('adr', 8), ('methodology', 8), ('policy', 7), ('overview', 7),
             ('architecture', 7), ('design', 6), ('concept', 6), ('selection', 5), ('readme', 4), ('agents', 3), ('claude', 3), ('contributing', 1)]


def product_docs(repo, limit=30):
    """Documents that are likely to state what the product must do: the starting point for requirements.json."""
    if not repo or not os.path.isdir(repo): return []
    skip = {'node_modules', '.git', 'dist', 'build', 'vendor', '.venv', 'venv', '__pycache__', 'coverage', '.next', 'target', '__MACOSX'}; found = []
    for b, dirs, names in os.walk(repo):
        rel = os.path.relpath(b, repo).replace(os.sep, '/'); depth = 0 if rel == '.' else rel.count('/') + 1
        dirs[:] = [x for x in dirs if x not in skip and not x.startswith('.')] if depth < 4 else []
        for n in names:
            low = n.lower()
            if not low.endswith(('.md', '.mdx', '.rst', '.txt', '.html', '.adoc', '.pdf', '.docx')): continue
            if re.match(r'(requirements|constraints)[\w.-]*\.txt$', low) or low in ('license.txt', 'license.md', 'changelog.md', 'robots.txt'): continue      # pip files and boilerplate are not product documents
            score = max([w for k, w in DOC_WORDS if k in low.replace(' ', '-')] + [6 if re.search(r'(^|/)(_?context|docs?/product|product|specs?|rfcs?|adr|decisions?)(/|$)', rel) else 0])
            if score: found.append((-score, depth, (n if rel == '.' else f'{rel}/{n}')))
    return [p for _, _, p in sorted(found)[:limit]]


def requirements_worklist(snap, repo):
    reqs = snap.get('reqs') or []; docs = product_docs(repo)
    out = ['', '## Business requirements (requirements.json)', '',
           'What the product must do, the rules that follow, and the code behind each rule. Follow references/requirements.md: start from what the business wrote, not from the code.', '']
    if reqs:
        bad = [(q['id'], r['r']) for q in reqs for r in q['rules'] for e in r.get('ev') or [] if e.get('st') in ('located', 'unverified')]
        out += [f'{len(reqs)} written. ' + (f'{len(bad)} references need re-reading (the cited text moved or is gone, so the verdict may no longer hold):' if bad else 'Every reference was found.')] + [f'- {i}: {r}' for i, r in bad[:20]] + ['']
    if docs: out += ['Documents in the repository that may state requirements, most likely first:', ''] + [f'- `{p}`' for p in docs] + ['']
    else: out += ['No product documents were found in the repository. Ask the user what the system must do, and use test names and the docstrings of central functions as stated intent.', '']
    slices = collections.Counter(n.get('sl') for n in snap['modules']['nodes'] if n.get('sl'))
    if not reqs and slices: out += ['Product areas by size, as candidates for one requirement each: ' + ', '.join(f'{k} ({v})' for k, v in slices.most_common(10)) + '.', '']
    return '\n'.join(out)


def order_flows(flows):
    """The page groups consecutive flows with the same part, so keep each part together, in order of first appearance."""
    parts = list(dict.fromkeys(f.get('part', '') for f in flows))
    return sorted(flows, key=lambda f: parts.index(f.get('part', '')))


def describe(snap):
    n = len(snap['modules']['nodes']); name = snap['cfg'].get('name', 'the codebase')
    bits = ['the code laid out by layer with files ranked for review and the reason for each rank', 'a 3D code city', 'snapshot comparison']
    if snap['flows']: bits.append(f'{len(snap["flows"])} walk-throughs of key flows with links to the code behind each step and a quiz')
    if snap['routes']['list']: bits.append(f'{len(snap["routes"]["list"])} API routes with their permission check and owner')
    if snap['events']['types']: bits.append(f'{len(snap["events"]["types"])} event types with their subscriptions and consumers')
    bits += [f'the import graph of {n} files', 'exported functions searchable by their notes']
    return f'A Pathfinder map of the {name} codebase: ' + ', '.join(bits) + '.'


BOILER = re.compile(r'(^|/)(__init__|apps|admin|swagger_params|conftest|setup|manage|wsgi|asgi)\.py$')


def split_other(snap, prof):
    """Python files the kind rules left as 'other' are either framework boilerplate or the application's own logic.
    Rules in profile.json (kinds.rules) run first in the scanner; set kinds.splitOther to false there to keep 'other'."""
    if (prof.get('kinds') or {}).get('splitOther') is False: return 0
    n = 0
    for x in snap['modules']['nodes']:
        if x.get('g') == 'other' and x['p'].endswith('.py'):
            x['g'] = 'boilerplate' if BOILER.search(x['p']) or not x.get('loc') else 'app logic'; n += 1
    if n:
        ks = snap['cfg'].setdefault('kinds', []); present = {x['g'] for x in snap['modules']['nodes']}
        for k in ('app logic', 'boilerplate'):
            if k in present and k not in ks: ks.insert(ks.index('other') if 'other' in ks else len(ks), k)
        if 'other' not in present and 'other' in ks: ks.remove('other')
    return n


DOC_EXT = ('.md', '.mdx', '.rst', '.txt')


def embed_docs(snap, repo, each=200_000, total=900_000):
    """The text of every document the requirements and the overview say they were written from, so the page can show it."""
    paths = []
    for r in snap.get('reqs') or []: paths += r.get('sources') or []
    paths += (snap.get('overview') or {}).get('sources') or []
    out, used, root = {}, 0, os.path.realpath(repo)
    for p in dict.fromkeys(x for x in paths if isinstance(x, str) and x.lower().endswith(DOC_EXT)):
        full = os.path.realpath(os.path.join(root, p))
        if not full.startswith(root + os.sep) or not os.path.isfile(full): continue
        try:
            with open(full, encoding='utf-8', errors='replace') as fh: text = fh.read(each + 1)
        except OSError: continue
        if len(text) > each: text = text[:each] + '\n\n[cut here: the document is longer than the page embeds]\n'
        if used + len(text) > total: break
        out[p] = text; used += len(text)
    return out


def render(snap, template, out):
    with open(template, encoding='utf-8') as fh: t = fh.read()
    for mark in ('__REVIEW_PLANE_DATA__', '__REVIEW_PLANE_TITLE__', '__REVIEW_PLANE_DESC__'):
        if mark not in t: sys.exit(f'{template} is not a Pathfinder template: {mark} is missing')
    esc = lambda s: str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
    blob = json.dumps(snap, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/').replace('<!--', '<\\u0021--').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    head, rest = t.split('__REVIEW_PLANE_DATA__', 1)
    head = head.replace('__REVIEW_PLANE_TITLE__', esc(snap['cfg'].get('name', 'Codebase')) + ' Pathfinder').replace('__REVIEW_PLANE_DESC__', esc(describe(snap)))
    with open(out, 'w', encoding='utf-8') as fh: fh.write(head + blob + rest)
    return len(head) + len(blob) + len(rest)


def main():
    ap = argparse.ArgumentParser(description='Build the Pathfinder page from a scan and the authored knowledge.')
    ap.add_argument('--dir', required=True, help='knowledge folder holding scan.json'); ap.add_argument('--repo', help='working tree to verify walk-through references against (default: the repository the scan was made from)')
    ap.add_argument('--out'); ap.add_argument('--template', default=TEMPLATE); ap.add_argument('--strict', action='store_true', help='exit with an error while any area is thin or empty')
    ap.add_argument('--check', action='store_true', help='report only: write no page')
    ap.add_argument('--no-source', action='store_true', help='do not embed source lines in the page (functions then show notes and a link only)')
    a = ap.parse_args(); d = os.path.abspath(a.dir)
    snap = load(os.path.join(d, 'scan.json')) or sys.exit(f'No scan.json in {d}. Run scan_repo.py first.')
    scan = snap.get('scan') or {}
    repo = os.path.abspath(a.repo) if a.repo else (os.path.dirname(d) if os.path.basename(d) in ('.pathfinder', '.reviewplane') else scan.get('repo') if scan.get('repo') and os.path.isdir(scan['repo']) else None)
    used, missing = apply_notes(snap, load(os.path.join(d, 'notes.json'), {}))
    log = apply_extra(snap, load(os.path.join(d, 'extra.json'), {}))
    flows = load(os.path.join(d, 'flows.json'), []) or []
    if isinstance(flows, dict): flows = flows.get('flows', [])
    fe, fw = C.validate_flows(flows, {n['p'] for n in snap['modules']['nodes']})
    if fe:
        print('flows.json has problems that would break the page:'); [print('  -', x) for x in fe]; sys.exit(1)
    tally = None
    if flows and repo and os.path.isdir(repo): tally = C.verify_flows(flows, repo)
    elif flows: fw.append('walk-through references were not checked: pass --repo so each one can be looked up in the working tree')
    snap['flows'] = order_flows(flows)
    reqs = load(os.path.join(d, 'requirements.json'), []) or []
    if isinstance(reqs, dict): reqs = reqs.get('requirements', [])
    re_, rw = C.validate_reqs(reqs, {n['p'] for n in snap['modules']['nodes']}, {f.get('id') for f in flows})
    if re_:
        print('requirements.json has problems that would break the page:'); [print('  -', x) for x in re_]; sys.exit(1)
    rtally = C.verify_reqs(reqs, repo) if reqs and repo and os.path.isdir(repo) else None
    fw += rw; snap['reqs'] = reqs
    ov = load(os.path.join(d, 'overview.json'), {}) or {}
    oe, ow = C.validate_overview(ov, {n['p'] for n in snap['modules']['nodes']}, {f.get('id') for f in flows})
    if oe:
        print('overview.json has problems that would break the page:'); [print('  -', x) for x in oe]; sys.exit(1)
    fw += ow; snap['overview'] = ov
    ev = snap['cfg'].setdefault('events', {})
    if snap['events']['types'] and not ev.get('flow'):
        hit = next((f['id'] for f in flows if f['id'] == 'eventflow' or 'event' in f['id']), None)
        if hit: ev['flow'] = hit
    if snap['events']['types'] and not ev.get('defaultType'):
        ev['defaultType'] = max(snap['events']['types'], key=lambda t: len(t['refs']))['type']
    prof0 = {}
    try:
        with open(os.path.join(d, 'profile.json'), encoding='utf-8') as fh: prof0 = json.load(fh)
    except (OSError, ValueError): pass
    split_other(snap, prof0)
    errs, warns = C.validate(snap)
    if errs:
        print('The snapshot would break the page:'); [print('  -', x) for x in errs[:40]]; sys.exit(1)
    if repo and os.path.isdir(repo):
        import rp_facts
        prof = {}
        try:
            with open(os.path.join(d, 'profile.json'), encoding='utf-8') as fh: prof = json.load(fh)
        except (OSError, ValueError): pass
        if a.no_source: prof = dict(prof, facts=dict(prof.get('facts') or {}, source=False))
        S0 = C.signals(snap); print(rp_facts.enrich(snap, repo, prof, [snap['modules']['nodes'][i]['p'] for i in S0['order']]))
        if not a.no_source:
            snap['docs'] = embed_docs(snap, repo)
            if snap['docs']: print(f"Source documents embedded: {len(snap['docs'])} ({sum(len(v) for v in snap['docs'].values()) // 1000} KB)")
        import rp_services
        snap['services'] = rp_services.detect(snap, repo); print(rp_services.report(snap['services']))
    snap.setdefault('services', {'kinds': [], 'list': []})
    report = C.coverage_report(snap)
    wl, todo = C.worklist(snap)
    wl += requirements_worklist(snap, repo)
    wording = C.wording_report(snap)
    wl += '\n## Wording\n\n```\n' + wording + '\n```\n'
    with open(os.path.join(d, 'worklist.md'), 'w', encoding='utf-8') as fh: fh.write(wl + '\n## Coverage\n\n```\n' + report + '\n```\n')
    with open(os.path.join(d, 'notes.todo.json'), 'w', encoding='utf-8') as fh: json.dump(todo, fh, indent=1, ensure_ascii=False)
    final = dict(snap); final['scan'] = {k: scan.get(k) for k in ('version', 'when', 'languages') if k in scan}
    if final.get('src'):                          # source lines compress about five to one; the page unpacks them before its first render
        import base64, gzip
        raw = json.dumps(final.pop('src'), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        final['srcz'] = base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode('ascii')
    if not a.check:
        with open(os.path.join(d, 'snapshot.json'), 'w', encoding='utf-8') as fh: json.dump(final, fh, ensure_ascii=False, separators=(',', ':'))
        out = os.path.abspath(a.out or os.path.join(d, 'pathfinder.html')); size = render(final, a.template, out)
        print(f'Wrote {out} ({size / 1e6:.1f} MB) and {os.path.join(d, "snapshot.json")}')
    print(f'notes.json: {used} entries applied' + (f', {len(missing)} keys matched no export: ' + ', '.join(missing[:6]) + (' ...' if len(missing) > 6 else '') if missing else ''))
    if rtally is not None: print('requirement references: ' + ', '.join(f'{k} {rtally[k]}' for k in C.STATUSES if rtally.get(k)))
    if tally is not None: print('walk-through references: ' + ', '.join(f'{k} {tally[k]}' for k in C.STATUSES if tally.get(k)))
    for x in list(dict.fromkeys(log + fw + warns))[:40]: print('  note:', x)
    print(); print(report); print(); print(wording); print(f'\nWorklist: {os.path.join(d, "worklist.md")}')
    rows, _ = C.coverage(snap)
    if a.strict and any(st != 'ok' for _, st, _, _ in rows): sys.exit(2)


if __name__ == '__main__':
    main()
