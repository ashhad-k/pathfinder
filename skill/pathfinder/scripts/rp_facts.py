#!/usr/bin/env python3
"""rp_facts.py - things the page shows that need the source files themselves.

  snapshot['src']    the few lines behind every flow citation, exported function and route, so the page can
                     show (and type out) the code that matters without a round trip to the code host
  snapshot['facts']  per file: database tables it reads or writes, settings it reads from the environment,
                     and the test files that import it

Called by build_page.py when --repo is given. profile.json may set
  "facts": {"tablesFrom": ["db/migrations"], "ownSchema": "^services/modules/([^/]+)/", "source": true, "sourceLines": 160000}
With no SQL schema, Django model classes are used as tables, named app.Model, and a file touching a model of
another app is flagged as crossing ("orm": false turns this off). `tablesFrom` is one folder or a list of folders or files holding CREATE TABLE statements (.sql, schema.prisma, schema.rb);
when it is missing the usual places are tried. `ownSchema` is a regex on the file path whose group 1 is the schema
(or table-name prefix) a file is expected to stay inside. `"source": false` (or build_page.py --no-source) keeps
source lines out of the page. `sourceLines` is the budget for function excerpts, spent on the highest-ranked files first.
"""
import bisect, os, re

MAXLEN = 170
TEST_FILE = re.compile(r'(\.(test|spec)\.[cm]?[jt]sx?$|(^|/)tests?/.*\.[cm]?[jt]sx?$|(^|/)test_[^/]+\.py$|_test\.(py|go)$)')
SKIP = {'node_modules', 'dist', 'build', 'cdk.out', '.git', 'coverage', 'vendor'}
ENV = re.compile(r'process\.env\.([A-Z][A-Z0-9_]{2,})|process\.env\[\s*[\'"]([A-Z][A-Z0-9_]{2,})[\'"]|import\.meta\.env\.([A-Z][A-Z0-9_]{2,})|os\.environ(?:\.get\(|\[)\s*[\'"]([A-Z][A-Z0-9_]{2,})[\'"]|os\.getenv\(\s*[\'"]([A-Z][A-Z0-9_]{2,})[\'"]')
WRITE = re.compile(r'(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?|ALTER\s+TABLE)\s+(?:ONLY\s+)?$', re.I)


def _read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh: return fh.read()
    except OSError: return None


DEFAULT_TABLE_DIRS = ['db/migrations', 'migrations', 'db/migrate', 'db', 'sql', 'schema', 'prisma', 'database/migrations', 'supabase/migrations', 'drizzle']
CREATE = re.compile(r'CREATE\s+(?:UNLOGGED\s+|TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"\[]?([A-Za-z_][\w]*)[`"\]]?(?:\.[`"\[]?([A-Za-z_][\w]*)[`"\]]?)?', re.I)
PRISMA_MAP = re.compile(r'@@map\(\s*"([^"]+)"')
RAILS = re.compile(r'create_table\s+[:"\']([\w.]+)')
SQL_WORD = r'(?:FROM|JOIN|INTO|UPDATE|TABLE|REFERENCES)\s+(?:ONLY\s+)?[`"]?'


def tables_from(repo, where):
    """Returns (qualified, bare): schema.table names, and unqualified names that are only matched after an SQL keyword."""
    qual, bare = set(), set()
    places = [where] if isinstance(where, str) else list(where or [])
    files = []
    for folder in places or DEFAULT_TABLE_DIRS:
        base = os.path.join(repo, folder)
        if os.path.isfile(base): files.append(base)
        elif os.path.isdir(base):
            for b, dirs, names in os.walk(base):
                dirs[:] = [d for d in dirs if d not in SKIP]
                files += [os.path.join(b, n) for n in names if n.endswith(('.sql', '.prisma')) or n == 'schema.rb']
        if files and not places: break                     # defaults: the first folder that has any
    for f in files[:4000]:
        text = _read(f) or ''
        for m in CREATE.finditer(text):
            if m.group(2): qual.add(f'{m.group(1).lower()}.{m.group(2).lower()}')
            elif len(m.group(1)) > 2: bare.add(m.group(1).lower())
        for m in PRISMA_MAP.finditer(text) if f.endswith('.prisma') else (): bare.add(m.group(1).lower())
        for m in RAILS.finditer(text) if f.endswith('.rb') else (): bare.add(m.group(1).lower())
    return qual, bare


MODEL_CLASS = re.compile(r'^class (\w+)\(([^)]*)\):', re.M)
ORM_WRITE = r'\b%s\.objects\.(?:create|bulk_create|get_or_create|update_or_create|bulk_update)\b|\b%s\(\s*\w+\s*=|\.objects\.filter\([^\n]*\)\.(?:update|delete)\('


def django_models(repo, known):
    """Django model classes as tables: {"app.Model": (class name, app folder)}. Abstract bases are left out."""
    out = {}
    for p in sorted(known):
        if not (p.endswith('/models.py') or '/models/' in p) or not p.endswith('.py'): continue
        text = _read(os.path.join(repo, p)) or ''
        if 'models.' not in text and 'Model' not in text: continue
        app_dir = p.split('/models')[0]; app = app_dir.split('/')[-1]
        ms = list(MODEL_CLASS.finditer(text))
        for k, m in enumerate(ms):
            name, bases = m.group(1), m.group(2)
            if not re.search(r'Model\b', bases) or re.search(r'Manager|QuerySet|Choices|Admin|Form|Serializer', bases): continue
            body = text[m.end():ms[k + 1].start() if k + 1 < len(ms) else len(text)]
            if re.search(r'^\s+abstract\s*=\s*True', body, re.M): continue
            if not re.search(r'=\s*models\.\w+\(|ForeignKey|Field\(', body) and 'class Meta' not in body: continue
            out[f'{app}.{name}'] = (name, app_dir)
    return out


def enrich(snap, repo, profile=None, order=None):
    cfg = (profile or {}).get('facts') or {}; nodes = snap['modules']['nodes']; known = {n['p'] for n in nodes}
    want = {}                                    # path -> set of line numbers
    def need(p, a, b):
        if p in known or os.path.isfile(os.path.join(repo, p)): want.setdefault(p, set()).update(range(max(1, a), b + 1))
    for f in snap.get('flows', []):
        for s in f['steps']:
            for e in s['ev']:
                if e.get('p') and e.get('l'): need(e['p'], e['l'] - 4, e['l'] + 9)
    for r in snap['routes']['list']: need(r['file'], r['line'], r['line'] + 2)
    for q in snap.get('reqs') or []:
        for r in q.get('rules') or []:
            for e in r.get('ev') or []:
                if e.get('p') and e.get('l'): need(e['p'], e['l'] - 4, e['l'] + 9)
    # Function excerpts are the bulk. Spend a line budget on the highest-ranked files first, so a very large
    # repository still gives a page of reasonable size; functions past the budget show notes and a link.
    budget = int(cfg.get('sourceLines', 160000)); order = order or [n['p'] for n in nodes]; by = {}
    for c in snap['code']:
        if c['k'] in ('f', 'c'): by.setdefault(c['p'], []).append(c['l'])
    total_fn = sum(len(v) for v in by.values()); done_fn = 0
    for p in order:
        if p not in by: continue
        before = len(want.get(p, ()))
        for l in by[p]: need(p, l, l + 13)
        budget -= len(want.get(p, ())) - before; done_fn += len(by[p])
        if budget <= 0: break

    qual, bare = tables_from(repo, cfg.get('tablesFrom')); tables = qual | bare
    trx = None
    if qual or bare:
        parts = []
        if qual: parts.append(r'(?<![\w.])(' + '|'.join(sorted((re.escape(t) for t in qual), key=len, reverse=True)) + r')(?![\w.])')
        if bare: parts.append(SQL_WORD + '(' + '|'.join(sorted((re.escape(t) for t in bare), key=len, reverse=True)) + r')(?![\w.])')
        trx = re.compile('|'.join(parts), re.I if bare and not qual else 0)
    keep_src = cfg.get('source', True) is not False
    orm = django_models(repo, known) if cfg.get('orm', True) is not False else {}
    orm_by_app = {}
    for t, (cls, app_dir) in orm.items(): orm_by_app.setdefault(app_dir, []).append((t, cls, re.compile(r'(?<![\w.])%s(?![\w])' % re.escape(cls)), re.compile(ORM_WRITE % (re.escape(cls), re.escape(cls)))))
    own = re.compile(cfg['ownSchema']) if cfg.get('ownSchema') else None
    src = {}; files = {}; tindex = {}
    for p in sorted(known | set(want)):
        text = _read(os.path.join(repo, p))
        if text is None: continue
        lines = text.split('\n')
        if keep_src and p in want: src[p] = {str(k): lines[k - 1].rstrip()[:MAXLEN].replace('\t', '  ') for k in sorted(want[p]) if k <= len(lines)}
        if p not in known: continue
        fact = {}
        if trx:
            seen = {}; om = own.search(p) if own else None
            offs = None
            for m in trx.finditer(text):
                t = (m.group(1) or m.group(m.lastindex)).lower(); st = m.start(m.lastindex); w = bool(WRITE.search(text[max(0, st - 40):st]))
                if offs is None:
                    offs = [0]
                    for ln in lines: offs.append(offs[-1] + len(ln) + 1)
                rec = seen.setdefault(t, {'r': 0, 'w': 0, 'l': bisect.bisect_right(offs, st)})
                rec['w' if w else 'r'] += 1
            if seen:
                fact['t'] = [[t, ('w' if v['w'] else '') + ('r' if v['r'] else ''), v['l'], 1 if (om and not (t.split('.')[0] == om.group(1) if '.' in t else t.startswith(om.group(1)))) else 0] for t, v in sorted(seen.items())]
                for t, v in seen.items(): tindex.setdefault(t, []).append(p)
        if orm and p.endswith('.py') and '/migrations/' not in p:
            oseen = {}; offs2 = None
            for app_dir, models in orm_by_app.items():
                app = app_dir.split('/')[-1]; same = p.startswith(app_dir + '/')
                if not same and not re.search(r'\b%s\.models\b|from\s+%s\s+import\s+models|\b%s\.\w+\s+import' % (re.escape(app), re.escape(app), re.escape(app)), text): continue
                for t, cls, rx, wx in models:
                    m = rx.search(text)
                    if not m or (same and p.endswith('models.py') and re.search(r'^class %s\(' % re.escape(cls), text, re.M) and len(rx.findall(text)) == 1): continue
                    if offs2 is None:
                        offs2 = [0]
                        for ln in lines: offs2.append(offs2[-1] + len(ln) + 1)
                    oseen[t] = {'r': 1, 'w': 1 if wx.search(text) else 0, 'l': bisect.bisect_right(offs2, m.start()), 'x': 0 if same else 1}
            if oseen:
                fact['t'] = fact.get('t', []) + [[t, ('w' if v['w'] else '') + 'r', v['l'], v['x']] for t, v in sorted(oseen.items())]
                for t in oseen: tindex.setdefault(t, []).append(p)
        env = sorted({next(g for g in m.groups() if g) for m in ENV.finditer(text)})
        if env: fact['env'] = env
        if fact: files[p] = fact

    # tests that import a scanned file
    ntests = 0; pysuffix = {}
    for p in known:
        if p.endswith('.py'):
            parts = p.split('/')
            for k in range(len(parts)): pysuffix.setdefault('/'.join(parts[k:]), []).append(p)
    pysuffix = {k: v for k, v in pysuffix.items() if len(v) == 1}
    for b, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith('.')]
        rel = os.path.relpath(b, repo).replace(os.sep, '/')
        for n in names:
            tp = n if rel == '.' else f'{rel}/{n}'
            if tp in known or not TEST_FILE.search(tp): continue
            text = _read(os.path.join(b, n))
            if text is None: continue
            ntests += 1; hit = set()
            for m in re.finditer(r'(?:from\s*|import\s*\(\s*|require\(\s*|import\s+)[\'"](\.{1,2}/[^\'"\n]+)[\'"]', text):
                base = os.path.normpath(os.path.join(rel, m.group(1))).replace(os.sep, '/'); base = re.sub(r'\.(js|mjs)$', '', base)
                for cand in (base, base + '.ts', base + '.tsx', base + '.js', base + '.mjs', base + '.jsx', base + '/index.ts', base + '/index.tsx', base + '/index.js', m.group(1) and os.path.normpath(os.path.join(rel, m.group(1))).replace(os.sep, '/')):
                    if cand in known: hit.add(cand); break
            if tp.endswith('.py'):
                for m in re.finditer(r'^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))', text, re.M):
                    mod = (m.group(1) or m.group(2)).lstrip('.').replace('.', '/')
                    if not mod: continue
                    for cand in pysuffix.get(mod + '.py', ()) or pysuffix.get(mod + '/__init__.py', ()): hit.add(cand)
            for p in sorted(hit): files.setdefault(p, {}).setdefault('tests', []).append(tp)
    for f in files.values():                      # a hub file can be imported by hundreds of tests: keep the count and a sample
        if len(f.get('tests', ())) > 12: f['nt'] = len(f['tests']); f['tests'] = f['tests'][:12]
    snap['src'] = src
    snap['facts'] = {'files': files, 'tables': {t: sorted(ps) for t, ps in sorted(tindex.items())}, 'ntables': len(tables) + len(orm), 'ntests': ntests,
                     'has': {'tables': bool(tables) or bool(orm), 'tests': ntests > 0, 'own': bool(own), 'src': bool(src)}, 'srcFn': [done_fn, total_fn]}
    nl = sum(len(v) for v in src.values())
    return ((f'code excerpts: {nl} lines from {len(src)} files' + (f' (functions of the highest-ranked files only: {done_fn} of {total_fn}; raise facts.sourceLines in the profile for more)' if done_fn < total_fn else '') if keep_src else 'code excerpts: left out (source lines are not embedded)') + f'; tables: {len(tindex)} of {len(tables) + len(orm)} defined tables or models are named in code; '
            f'settings: {sum(1 for f in files.values() if f.get("env"))} files read the environment; tests: {ntests} test files, '
            f'{sum(1 for f in files.values() if f.get("tests"))} of {len(known)} files are imported by one')
